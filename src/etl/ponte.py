"""B01: inventário de Ensino e ponte auditável entre id_docente e siape.

Execute com ``python -m src.etl.ponte``. Os produtos ficam em data/processed/.
Nomes servem apenas para conferir vínculos, nunca para escolher um siape.
"""
from __future__ import annotations

import json

import pandas as pd

from src.common.raw_io import PERIOD_YEARS, RAW, ROOT, SEMESTERS, TEACHERS_2019_FILE, read_classes, read_raw, to_number, normalize_name
from src.population.eligible import build_eligible

PROCESSED = ROOT / "data" / "processed"
BRIDGE_COLUMNS = ["id_docente", "siape", "n_turmas_evidencia", "status_vinculo"]
RESOLVED = {"turmas", "cadastro_2019", "ambos"}


def _pairs(evaluation: pd.DataFrame, classes: pd.DataFrame) -> pd.DataFrame:
    """Conta turmas distintas por par; conserva todos os docentes de uma turma compartilhada."""
    ev = evaluation[evaluation["ano"].isin(map(str, PERIOD_YEARS))][
        ["id_docente", "id_turma", "ano", "periodo"]
    ].dropna().drop_duplicates()
    turmas = classes[["id_turma", "siape", "ano", "periodo"]].dropna().drop_duplicates()
    joined = ev.merge(turmas, on=["id_turma", "ano", "periodo"], how="inner", validate="many_to_many")
    return (joined.groupby(["id_docente", "siape"], as_index=False)["id_turma"]
            .nunique().rename(columns={"id_turma": "n_turmas"}))


def _cadastro_map(cadastro_2019: pd.DataFrame | None) -> tuple[dict[str, str], set[str]]:
    if cadastro_2019 is None:
        return {}, set()
    rows = cadastro_2019[["id_servidor", "siape"]].dropna().drop_duplicates()
    ambiguous = set(rows.loc[rows.duplicated("id_servidor", keep=False), "id_servidor"])
    unique = rows[~rows["id_servidor"].isin(ambiguous)]
    return dict(zip(unique["id_servidor"], unique["siape"])), ambiguous


def build_bridge(
    evaluation: pd.DataFrame, classes: pd.DataFrame, cadastro_2019: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Devolve ponte e todos os candidatos para auditoria.

    Cadastro e turmas em desacordo deixam o vínculo sem resolução; empate de
    co-docência só é resolvido se o cadastro aponta um dos candidatos empatados.
    """
    ids = sorted(evaluation.loc[evaluation["ano"].isin(map(str, PERIOD_YEARS)), "id_docente"].dropna().unique())
    pairs = _pairs(evaluation, classes)
    by_id = {key: group for key, group in pairs.groupby("id_docente")}
    cadastro, ambiguous_cadastro = _cadastro_map(cadastro_2019)
    rows = []
    for docente_id in ids:
        candidates = by_id.get(docente_id)
        counts = {} if candidates is None else dict(zip(candidates["siape"], candidates["n_turmas"]))
        maximum = max(counts.values(), default=0)
        winners = sorted(siape for siape, count in counts.items() if count == maximum)
        from_cadastro = cadastro.get(docente_id)
        if docente_id in ambiguous_cadastro:
            siape, status = None, "nao_resolvido"
        elif from_cadastro is not None and not winners:
            siape, status = from_cadastro, "cadastro_2019"
        elif from_cadastro is not None and len(winners) == 1 and winners[0] == from_cadastro:
            siape, status = from_cadastro, "ambos"
        elif from_cadastro is not None and len(winners) > 1 and from_cadastro in winners:
            siape, status = from_cadastro, "cadastro_2019"
        elif from_cadastro is not None:
            siape, status = None, "nao_resolvido"
        elif len(winners) == 1:
            siape, status = winners[0], "turmas"
        elif winners:
            siape, status = None, "empate"
        else:
            siape, status = None, "nao_resolvido"
        rows.append((docente_id, siape, int(counts.get(siape, maximum)), status))
    bridge = pd.DataFrame(rows, columns=BRIDGE_COLUMNS)
    assert bridge["id_docente"].is_unique
    assert bridge.loc[bridge["status_vinculo"].isin(RESOLVED), "siape"].notna().all()
    assert bridge.loc[~bridge["status_vinculo"].isin(RESOLVED), "siape"].isna().all()
    return bridge, pairs


def _summary(df: pd.DataFrame, key: list[str], numeric: list[str]) -> dict:
    extremes = {}
    for column in numeric:
        if column in df:
            numbers = to_number(df[column]).dropna()
            extremes[column] = {"min": float(numbers.min()), "p95": float(numbers.quantile(.95)),
                                "max": float(numbers.max())} if not numbers.empty else None
    summary = {"linhas": len(df), "colunas": list(df.columns),
            "nulos": {column: int(value) for column, value in df.isna().sum().items()},
            "duplicatas_linha": int(df.duplicated().sum()),
            "duplicatas_chave": int(df.duplicated(key).sum()), "extremos": extremes}
    if "ano" in df:
        summary["anos"] = {str(year): int(n) for year, n in df["ano"].value_counts(dropna=False).items()}
    if "data_inicio" in df:
        years = df["data_inicio"].str[:4]
        summary["anos_inicio"] = {str(year): int(n) for year, n in years.value_counts(dropna=False).items()}
    return summary


def _read_sources() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    inventory = {"recorte": list(PERIOD_YEARS), "arquivos": {}}
    evaluation = read_raw("avaliacao/avaliacaodocencia.csv")
    inventory["arquivos"]["avaliacao/avaliacaodocencia.csv"] = _summary(
        evaluation, ["id_docente", "id_turma", "ano", "periodo"],
        ["qtd_discentes", "postura_profissional_media", "atuacao_profissional_media"])
    frames = []
    for semester in SEMESTERS:
        year, term = semester.split(".")
        rel = f"turmas/turmas-{year}.{term}.csv"
        frame = read_classes(semester)
        inventory["arquivos"][rel] = _summary(frame, ["id_turma", "siape"],
                                                ["capacidade_aluno", "total_solicitacoes"])
        frames.append(frame)
    classes = pd.concat(frames, ignore_index=True)
    for semester in SEMESTERS:
        year, term = semester.split(".")
        rel = f"matriculas/matricula-componente-{year}{term}.csv"
        frame = read_raw(rel)
        inventory["arquivos"][rel] = _summary(frame, ["id_turma", "discente"],
                                                ["nota", "media_final", "numero_total_faltas"])
        inventory["arquivos"][rel]["semestre"] = semester
        inventory["arquivos"][rel]["descricoes"] = frame["descricao"].value_counts(dropna=False).to_dict()
    projects = read_raw("projetos_ensino/projetoensino.csv")
    inventory["arquivos"]["projetos_ensino/projetoensino.csv"] = _summary(
        projects, ["titulo", "data_inicio", "siape"], [])
    return evaluation, classes, inventory


def _name_check(bridge: pd.DataFrame, evaluation: pd.DataFrame, teachers: pd.DataFrame) -> dict:
    names = evaluation[["id_docente", "nome_docente"]].drop_duplicates("id_docente")
    current = teachers[["siape", "nome"]].drop_duplicates("siape")
    compared = bridge[bridge["siape"].notna()].merge(names, on="id_docente", how="left").merge(
        current, on="siape", how="left", validate="many_to_one")
    known = compared[compared["nome"].notna()].copy()
    mismatch = known[normalize_name(known["nome_docente"]) != normalize_name(known["nome"])]
    return {"conferidos_cadastro_atual": len(known), "nomes_divergentes": len(mismatch),
            "sem_nome_no_cadastro_atual": int(compared["nome"].isna().sum()),
            "divergencias": mismatch[["id_docente", "siape", "nome_docente", "nome"]].to_dict("records")}


def run() -> dict:
    evaluation, classes, inventory = _read_sources()
    path_2019 = RAW / TEACHERS_2019_FILE
    cadastro_2019 = read_raw(TEACHERS_2019_FILE) if path_2019.exists() else None
    bridge, pairs = build_bridge(evaluation, classes, cadastro_2019)
    teachers = read_raw("docentes/docentes.csv", usecols=["siape", "nome"])
    inventory["cadastro_2019_disponivel"] = cadastro_2019 is not None
    inventory["ponte"] = {
        "ids_avaliacao_periodo": len(bridge), "pares_candidatos": len(pairs),
        "status": {key: int(value) for key, value in bridge["status_vinculo"].value_counts().items()},
        "nomes": _name_check(bridge, evaluation, teachers),
    }
    eligible_path = PROCESSED / "elegiveis.parquet"
    eligible = pd.read_parquet(eligible_path) if eligible_path.exists() else build_eligible()[0]
    resolved = set(bridge["siape"].dropna())
    linked = eligible["siape"].astype(str).isin(resolved)
    inventory["ponte"]["elegiveis"] = {
        "fonte": "elegiveis.parquet" if eligible_path.exists() else "ETL local provisório; conferir após D02",
        "total": len(eligible), "ligados": int(linked.sum()),
        "sem_vinculo": int((~linked).sum()),
        "siapes_sem_vinculo": eligible.loc[~linked, "siape"].astype(str).tolist(),
    }
    PROCESSED.mkdir(parents=True, exist_ok=True)
    bridge.to_parquet(PROCESSED / "ponte_docente_siape.parquet", index=False)
    pairs.to_parquet(PROCESSED / "ponte_candidatos.parquet", index=False)
    with (PROCESSED / "inventario_bia_b01.json").open("w", encoding="utf-8") as fh:
        json.dump(inventory, fh, ensure_ascii=False, indent=2)
    return inventory["ponte"]


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
