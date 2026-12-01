"""ETL de Extensão — trilha do Alan (A04).

Deduplica por `id_atividade` (as duplicatas são uma linha por local de
realização), filtra o ano/situação (apenas ações efetivamente executadas ou
aprovadas), liga o coordenador ao docente pelo nome normalizado — aceito
somente quando o nome é único no cadastro — e gera o relatório dos nomes
ambíguos e não encontrados.

Contrato de saída (tasks.md, seção 1):
    extensao_ano.parquet = `siape`, `ano`, `acoes_extensao`,
    `motivo_ausencia_extensao`.

Zero observado (docente único que não coordenou nada) difere de falha de
vínculo (nome ambíguo, que não permite atribuir ações): no segundo caso a ação
fica nula e o motivo é registrado.
"""
from __future__ import annotations

import pandas as pd

from src.etl.docentes import PERIOD_YEARS, nome_to_siape, nomes_ambiguos
from src.common.raw_io import ROOT, normalize_name, read_raw

PROCESSED = ROOT / "data" / "processed"
AMBIGUOS_PATH = PROCESSED / "extensao_nomes_ambiguos.csv"

CONTRACT_COLS = ["siape", "ano", "acoes_extensao", "motivo_ausencia_extensao"]

# Situações que contam como ação efetivamente executada/aprovada. Propostas
# devolvidas, recusadas, canceladas ou removidas ficam de fora (A04: "conferir
# situação").
STATUS_EXECUTADOS = {
    "CONCLUÍDA",
    "PENDENTE DE RELATÓRIO",
    "EM EXECUÇÃO",
    "APROVADO SEM RECURSOS",
    "APROVADO COM RECURSOS",
    "RECONSIDERAÇÃO APROVADA",
}

MOTIVO_NOME_AMBIGUO = "nome ambiguo no cadastro (falha de vinculo)"


def _relatorio_ambigudos(extensao: pd.DataFrame, docentes: pd.DataFrame) -> pd.DataFrame:
    """Relatório de coordenadores que não ligaram a um docente único.

    `motivo` é AMBIGUO quando o nome normalizado existe 2+ vezes no cadastro, e
    NAO_ENCONTRADO quando não existe nenhuma vez.
    """
    name_counts = normalize_name(docentes["nome"]).value_counts()

    unlinked = extensao[extensao["siape"].isna()]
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
    """Monta `extensao_ano` no formato do contrato (1 linha por siape × ano)."""
    nome_map = nome_to_siape(docentes)
    ambiguos = nomes_ambiguos(docentes)

    ext = read_raw("extensao/atividades-extensao.csv")
    ext = ext[ext["ano_projeto"].isin([str(y) for y in PERIOD_YEARS])].copy()
    ext = ext.drop_duplicates(subset="id_atividade")
    ext = ext[ext["situacao"].isin(STATUS_EXECUTADOS)]

    ext["coordenador_norm"] = normalize_name(ext["coordenador"])
    ext["siape"] = ext["coordenador_norm"].map(nome_map)

    linked = ext[ext["siape"].notna()]
    cnt = (
        linked.groupby(["siape", "ano_projeto"])["id_atividade"]
        .nunique()
        .rename("acoes_extensao")
        .reset_index()
        .rename(columns={"ano_projeto": "ano"})
    )
    cnt["ano"] = cnt["ano"].astype("int64")

    # grade siape × ano
    grid = (
        docentes[["siape"]]
        .drop_duplicates()
        .merge(pd.DataFrame({"ano": list(PERIOD_YEARS)}), how="cross")
    )
    out = grid.merge(cnt, on=["siape", "ano"], how="left")

    # zero observado para quem não coordenou nada (nome único)
    out["acoes_extensao"] = out["acoes_extensao"].fillna(0)
    out["motivo_ausencia_extensao"] = None

    # nome ambíguo: não dá para atribuir ações → nulo + motivo
    mask_amb = out["siape"].isin(ambiguos)
    out.loc[mask_amb, "acoes_extensao"] = pd.NA
    out.loc[mask_amb, "motivo_ausencia_extensao"] = MOTIVO_NOME_AMBIGUO

    out["ano"] = out["ano"].astype("int64")
    out["acoes_extensao"] = out["acoes_extensao"].astype("Int64")

    rel = _relatorio_ambigudos(ext, docentes)
    PROCESSED.mkdir(parents=True, exist_ok=True)
    rel.to_csv(AMBIGUOS_PATH, index=False, encoding="utf-8")

    return out[CONTRACT_COLS].sort_values(["siape", "ano"]).reset_index(drop=True)


def relatorio_ambigudos() -> pd.DataFrame | None:
    """Lê o relatório de nomes ambíguos/não encontrados gerado, se existir."""
    if AMBIGUOS_PATH.exists():
        return pd.read_csv(AMBIGUOS_PATH, dtype=str)
    return None
