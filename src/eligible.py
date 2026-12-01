"""Gera a lista de docentes elegíveis (data/processed/elegiveis.parquet).

Elegível = professor do magistério superior, admitido até 01/01/2014 e com ao menos
uma turma de graduação em 2014–2016. A lotação é mapeada para o centro.
"""
import pandas as pd

from raw_io import ROOT, SEMESTERS, read_classes, read_raw

OUTPUT = ROOT / "data" / "processed" / "elegiveis.parquet"

PERIOD_START = pd.Timestamp("2014-01-01")
CATEGORY = "PROFESSOR DO MAGISTERIO SUPERIOR"
CENTER_TYPES = ["CENTRO", "UNIDADE ACADEMICA ESPECIALIZADA"]
UNDERGRAD_LEVEL = "GRADUAÇÃO"

# Departamentos sem caminho na base de unidades; centro conferido pelo nome
MANUAL_CENTER = {"DEPARTAMENTO DE MEDICINA INTEGRADA": "CCS", "DEPARTAMENTO DE CIRURGIA": "CCS"}


def build_center_lookup():
    """Devolve uma função id_unidade -> (id_centro, sigla), subindo pela hierarquia de unidades."""
    academic_units = read_raw("unidades/unidadesacademica.csv")
    units = read_raw("unidades/unidades.csv")

    center_ids = set(academic_units.loc[academic_units["tipo_academica"].isin(CENTER_TYPES), "id_unidade"])
    acronym = academic_units.set_index("id_unidade")["sigla"]

    ancestors = {}
    for path in units["hierarquia"].dropna():
        ids = [x for x in path.strip(".").split(".") if x]
        for i, unit in enumerate(ids):
            ancestors.setdefault(unit, ids[: i + 1])

    def center_of(unit_id):
        hits = [u for u in ancestors.get(unit_id, []) if u in center_ids]
        return (hits[-1], acronym.get(hits[-1])) if hits else (pd.NA, pd.NA)

    id_by_acronym = {sigla: unit_id for unit_id, sigla in acronym.items() if unit_id in center_ids}
    return center_of, id_by_acronym


def undergrad_class_counts():
    """Número de turmas de graduação distintas por docente (id_servidor) em 2014–2016."""
    classes = pd.concat([read_classes(s) for s in SEMESTERS], ignore_index=True)
    undergrad = classes[classes["nivel_ensino"] == UNDERGRAD_LEVEL].dropna(subset=["id_docente_interno"])
    return undergrad.groupby("id_docente_interno")["id_turma"].nunique()


def build_eligible():
    teachers = read_raw("docentes/docentes.csv")
    teachers["admissao"] = pd.to_datetime(teachers["admissao"], errors="coerce")
    teachers = teachers[teachers["categoria"] == CATEGORY].copy()

    center_of, id_by_acronym = build_center_lookup()
    centers = teachers["id_unidade_lotacao"].map(center_of)
    teachers["id_centro"] = centers.map(lambda c: c[0])
    teachers["centro"] = centers.map(lambda c: c[1])

    # Centro de quem não tem caminho na hierarquia, pelo nome da lotação
    manual = teachers["lotacao"].map(MANUAL_CENTER)
    missing = teachers["centro"].isna() & manual.notna()
    teachers.loc[missing, "centro"] = manual[missing]
    teachers.loc[missing, "id_centro"] = manual[missing].map(id_by_acronym)

    teachers["turmas_grad"] = teachers["id_servidor"].map(undergrad_class_counts()).fillna(0)
    eligible = teachers[(teachers["admissao"] <= PERIOD_START) & (teachers["turmas_grad"] > 0)].copy()

    # Quem entrou durante a janela não está na população; a coluna existe por causa do contrato de dados
    eligible["flag_tempo_de_casa"] = False
    columns = ["id_servidor", "siape", "nome", "id_centro", "centro", "admissao", "flag_tempo_de_casa"]
    return eligible[columns].reset_index(drop=True)


def main():
    eligible = build_eligible()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    eligible.to_parquet(OUTPUT, index=False)
    print(f"{len(eligible)} elegíveis salvos em {OUTPUT}")
    print(f"Com centro: {eligible['centro'].notna().mean():.1%}")


if __name__ == "__main__":
    main()
