"""Gera extensao_ano ligando o coordenador pelo nome normalizado, só quando o nome é único.
Homônimos ficam nulos com motivo; quem não coordenou nada fica com zero."""
from __future__ import annotations

import pandas as pd

from src.etl.docentes import PERIOD_YEARS, nome_to_siape, nomes_ambiguos
from src.common.raw_io import ROOT, normalize_name, read_raw

PROCESSED = ROOT / "data" / "processed"
AMBIGUOS_PATH = PROCESSED / "extensao_nomes_ambiguos.csv"

CONTRACT_COLS = ["siape", "ano", "acoes_extensao", "motivo_ausencia_extensao"]

# Só ações executadas ou aprovadas; devolvidas, recusadas e canceladas ficam fora
STATUS_EXECUTADOS = {
    "CONCLUÍDA",
    "PENDENTE DE RELATÓRIO",
    "EM EXECUÇÃO",
    "APROVADO SEM RECURSOS",
    "APROVADO COM RECURSOS",
    "RECONSIDERAÇÃO APROVADA",
}

# Todos os tipos de atividade contam como ação de extensão coordenada (A04: "registrar quais
# tipos foram contados"). A decisão é não filtrar por tipo — a situação já separa o que foi
# executado/aprovado do que foi devolvido/cancelado. O detalhamento por tipo vai para o relatório.
TIPOS_CONTADOS = {"PROJETO", "EVENTO", "CURSO", "PRODUTO", "PROGRAMA", "PRESTAÇÃO DE SERVIÇOS"}

MOTIVO_NOME_AMBIGUO = "nome ambiguo no cadastro (falha de vinculo)"
TIPOS_PATH = PROCESSED / "extensao_tipos_situacoes.csv"


def _relatorio_tipos(ext: pd.DataFrame) -> pd.DataFrame:
    """Tipo de atividade × situação das ações contadas (evidência da decisão da A04)."""
    report = (
        ext.groupby(["tipo_atividade", "situacao"], dropna=False)
        .agg(n_atividades=("id_atividade", "nunique"))
        .reset_index()
        .sort_values(["tipo_atividade", "n_atividades"], ascending=[True, False])
    )
    return report


def _relatorio_ambigudos(extensao: pd.DataFrame, docentes: pd.DataFrame) -> pd.DataFrame:
    """Coordenadores sem vínculo: AMBIGUO (homônimo no cadastro) ou NAO_ENCONTRADO."""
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
    nome_map = nome_to_siape(docentes)
    ambiguos = nomes_ambiguos(docentes)

    ext = read_raw("extensao/atividades-extensao.csv")
    ext = ext[ext["ano_projeto"].isin([str(y) for y in PERIOD_YEARS])].copy()
    ext = ext.drop_duplicates(subset="id_atividade")  # uma linha por local de realização
    ext = ext[ext["situacao"].isin(STATUS_EXECUTADOS)]
    _relatorio_tipos(ext).to_csv(TIPOS_PATH, index=False, encoding="utf-8")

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

    grid = (
        docentes[["siape"]]
        .drop_duplicates()
        .merge(pd.DataFrame({"ano": list(PERIOD_YEARS)}), how="cross")
    )
    out = grid.merge(cnt, on=["siape", "ano"], how="left")

    out["acoes_extensao"] = out["acoes_extensao"].fillna(0)
    out["motivo_ausencia_extensao"] = None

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
    if AMBIGUOS_PATH.exists():
        return pd.read_csv(AMBIGUOS_PATH, dtype=str)
    return None
