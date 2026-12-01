"""ETL de Extensão — trilha do Alan (T17).

Deduplica por `id_atividade` (as duplicatas são uma linha por local de
realização), liga o coordenador ao docente pelo nome normalizado — aceito
somente quando o nome é único no cadastro — e gera o relatório dos ambíguos.

Contrato de saída (tasks.md, seção 1):
    `extensao_ano.parquet` = `id_servidor`, `ano`, `acoes_extensao`.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import raw_io
from .docentes import PERIOD_YEARS, nome_to_id_servidor

PROCESSED = raw_io.ROOT / "data" / "processed"
AMBIGUOS_PATH = PROCESSED / "extensao_nomes_ambiguos.csv"


def _relatorio_ambigudos(extensao: pd.DataFrame, docentes: pd.DataFrame) -> pd.DataFrame:
    """Relatório de coordenadores que não ligaram a um docente único.

    `motivo` é AMBIGUO quando o nome normalizado existe 2+ vezes no cadastro, e
    NAO_ENCONTRADO quando não existe nenhuma vez.
    """
    norm_docentes = raw_io.normalize_name(docentes["nome"])
    name_counts = norm_docentes.value_counts()

    unlinked = extensao[extensao["id_servidor"].isna()]
    report = (
        unlinked.groupby("coordenador_norm")
        .agg(n_atividades=("id_atividade", "nunique"), coordenador=("coordenador", "first"))
        .reset_index()
    )
    report["motivo"] = report["coordenador_norm"].map(
        lambda n: "AMBIGUO" if name_counts.get(n, 0) > 1 else "NAO_ENCONTRADO"
    )
    report = report.sort_values("n_atividades", ascending=False)
    return report[["coordenador", "coordenador_norm", "motivo", "n_atividades"]]


def build_extensao_ano(docentes: pd.DataFrame) -> pd.DataFrame:
    """Monta `extensao_ano` no formato do contrato (1 linha por id_servidor × ano)."""
    nome_map = nome_to_id_servidor(docentes)

    ext = raw_io.read_raw("extensao/atividades-de-extensao.csv")
    ext = ext[ext["ano_projeto"].isin([str(y) for y in PERIOD_YEARS])]
    ext = ext.drop_duplicates(subset="id_atividade").copy()

    ext["coordenador_norm"] = raw_io.normalize_name(ext["coordenador"])
    ext["id_servidor"] = ext["coordenador_norm"].map(nome_map)

    linked = ext[ext["id_servidor"].notna()]
    cnt = (
        linked.groupby(["id_servidor", "ano_projeto"])["id_atividade"]
        .nunique()
        .rename("acoes_extensao")
        .reset_index()
        .rename(columns={"ano_projeto": "ano"})
    )
    cnt["ano"] = cnt["ano"].astype("int64")

    # grade id_servidor × ano (zeros explícitos para quem não coordenou nada)
    grid = docentes[["id_servidor"]].drop_duplicates().merge(
        pd.DataFrame({"ano": list(PERIOD_YEARS)}), how="cross"
    )
    out = grid.merge(cnt, on=["id_servidor", "ano"], how="left")
    out["acoes_extensao"] = out["acoes_extensao"].fillna(0).astype("int64")
    out["ano"] = out["ano"].astype("int64")

    rel = _relatorio_ambigudos(ext, docentes)
    PROCESSED.mkdir(parents=True, exist_ok=True)
    rel.to_csv(AMBIGUOS_PATH, index=False, encoding="utf-8")

    return out[["id_servidor", "ano", "acoes_extensao"]].sort_values(
        ["id_servidor", "ano"]
    ).reset_index(drop=True)


def relatorio_ambigudos() -> pd.DataFrame | None:
    """Lê o relatório de ambíguos gerado, se existir."""
    if AMBIGUOS_PATH.exists():
        return pd.read_csv(AMBIGUOS_PATH, dtype=str)
    return None
