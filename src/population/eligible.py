"""Gera a lista de docentes elegíveis (data/processed/elegiveis.parquet).

Elegível = professor efetivo (magistério superior ou EBTT), admitido antes de 01/01/2017 e com
ao menos uma turma de graduação em 2017–2019. A chave é o `siape`; a lotação (a do cadastro usado)
é mapeada para o centro.
"""
import pandas as pd

from src.common.raw_io import ROOT, SEMESTERS, TEACHERS_FILE, read_classes, read_raw

OUTPUT = ROOT / "data" / "processed" / "elegiveis.parquet"

PERIOD_START = pd.Timestamp("2017-01-01")
# Efetivos; EBTT entra porque também dá aula na graduação (EAJ, Escola de Música, Escola de Saúde, IMD)
CATEGORIES = {
    "PROFESSOR DO MAGISTERIO SUPERIOR",
    "PROFESSOR TIT-LIVRE MAGIST SUPERIOR",
    "PROFESSOR DE ENSINO BASICO TECNICO E TECNOLOGICO",
}
CENTER_TYPES = ["CENTRO", "UNIDADE ACADEMICA ESPECIALIZADA"]
UNDERGRAD_LEVEL = "GRADUAÇÃO"
CONTRACT_COLUMNS = ["siape", "nome", "id_centro", "centro", "admissao", "flag_tempo_de_casa"]

# Departamentos sem caminho na base de unidades; centro conferido pelo nome
MANUAL_CENTER = {
    "DEPARTAMENTO DE MEDICINA INTEGRADA": "CCS",
    "DEPARTAMENTO DE CIRURGIA": "CCS",
    "DEPARTAMENTO DE PATOLOGIA": "CCS",
    "DEPARTAMENTO DE SAÚDE COLETIVA": "CCS",
    "DEPARTAMENTO DE ADMINISTRAÇÃO PUBLICA E GESTÃO SOCIAL": "CCSA",
}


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
    """Número de turmas de graduação distintas por docente (siape) em 2017–2019."""
    classes = pd.concat([read_classes(s) for s in SEMESTERS], ignore_index=True)
    undergrad = classes[classes["nivel_ensino"] == UNDERGRAD_LEVEL].dropna(subset=["siape"])
    return undergrad.groupby("siape")["id_turma"].nunique()


def load_teachers(relative_path=TEACHERS_FILE):
    """Cadastro de docentes com admissão como data; o formato muda entre o portal e o Wayback."""
    teachers = read_raw(relative_path)
    day = teachers["admissao"].str[:10].str.replace("/", "-", regex=False)
    teachers["admissao"] = pd.to_datetime(day, format="%Y-%m-%d", errors="coerce")
    return teachers


def assign_centers(teachers):
    center_of, id_by_acronym = build_center_lookup()
    centers = teachers["id_unidade_lotacao"].map(center_of)
    teachers = teachers.assign(id_centro=centers.map(lambda c: c[0]), centro=centers.map(lambda c: c[1]))

    # Centro de quem não tem caminho na hierarquia, pelo nome da lotação
    manual = teachers["lotacao"].map(MANUAL_CENTER)
    missing = teachers["centro"].isna() & manual.notna()
    teachers.loc[missing, "centro"] = manual[missing]
    teachers.loc[missing, "id_centro"] = manual[missing].map(id_by_acronym)
    return teachers


def select_eligible(teachers, class_counts):
    """Aplica os filtros em sequência e devolve (elegíveis, funil com quantos ficam e saem em cada etapa)."""
    teachers = teachers.assign(turmas_grad=teachers["siape"].map(class_counts).fillna(0).astype(int))
    steps = [
        ("docente_efetivo", "Professor efetivo (magistério superior ou EBTT)",
         teachers["categoria"].isin(CATEGORIES)),
        ("admitido_antes_2017", "Admitido antes de 01/01/2017", teachers["admissao"] < PERIOD_START),
        ("turma_graduacao", "Ao menos uma turma de graduação em 2017–2019", teachers["turmas_grad"] > 0),
    ]

    funnel = [{"etapa": "cadastro", "descricao": "Docentes no cadastro", "restantes": len(teachers), "removidos": 0}]
    kept = pd.Series(True, index=teachers.index)
    for step, description, condition in steps:
        before = int(kept.sum())
        kept &= condition.fillna(False)
        funnel.append({"etapa": step, "descricao": description, "restantes": int(kept.sum()),
                       "removidos": before - int(kept.sum())})
    return teachers[kept].copy(), pd.DataFrame(funnel)


def build_eligible(relative_path=TEACHERS_FILE, class_counts=None):
    """Elegíveis no formato do contrato e o funil de filtros."""
    class_counts = undergrad_class_counts() if class_counts is None else class_counts
    eligible, funnel = select_eligible(assign_centers(load_teachers(relative_path)), class_counts)
    # Quem entrou durante a janela não está na população; a coluna existe por causa do contrato de dados
    eligible["flag_tempo_de_casa"] = False
    return eligible[CONTRACT_COLUMNS].sort_values("siape").reset_index(drop=True), funnel


def main():
    eligible, funnel = build_eligible()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    eligible.to_parquet(OUTPUT, index=False)
    print(funnel.to_string(index=False))
    print(f"{len(eligible)} elegíveis salvos em {OUTPUT}")
    print(f"Com centro: {eligible['centro'].notna().mean():.1%}")


if __name__ == "__main__":
    main()
