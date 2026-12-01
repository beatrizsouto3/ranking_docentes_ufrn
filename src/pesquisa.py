"""ETL de Pesquisa — trilha do Alan (T15 e T16).

T15 — Produção científica (substitui o Lattes):
    lê `indicadores-pesquisa-2014/15/16`, liga ao docente por `siape`, aplica os
    pontos da seção 2.2 do tasks.md e normaliza pelo P95 do centro.

T16 — Projetos de pesquisa coordenados e bolsistas de IC distintos.

Contrato de saída (tasks.md, seção 1):
    `pesquisa_ano.parquet` = `id_servidor`, `ano`, `producao`, `projetos_pesquisa`,
    `bolsistas_ic`, `producao_ausente` (bool).
"""
from __future__ import annotations

import pandas as pd

from . import raw_io
from .docentes import PERIOD_YEARS, siape_to_id_servidor

# Pontos de cada item de produção (tasks.md, seção 2.2). Orientações e bancas
# ficam de fora desta versão (já medidas pelos bolsistas de IC).
PRODUCTION_POINTS: dict[str, int] = {
    "revista_a1": 100,
    "revista_a2": 85,
    "revista_b1": 70,
    "revista_b2": 55,
    "revista_b3": 40,
    "revista_b4": 25,
    "revista_b5": 15,
    "revista_c": 5,
    "revista_sem_qualis": 15,
    "livro_publicado": 60,
    "livro_organizado_ou_editado": 30,
    "capitulo_de_livro_publicado": 30,
    "publicacao_em_evento_trabalho_completo": 20,
    "publicacao_em_evento_trabalho_resumo_expandido": 10,
    "publicacao_em_evento_trabalho_resumo": 5,
    "patente_concedida": 60,
    "pedido_exame_patente": 20,
    "programa_computador_registrado": 25,
    "produto_tecnologico": 15,
    "processos_ou_tecnicas": 15,
    "cultivar_protegida": 15,
    "desenho_industrial_registrado": 15,
    "producao_artistica_cultural": 20,
    "partitura_musical": 20,
    "traducao_de_livro": 10,
}


def _raw_production(docentes: pd.DataFrame) -> pd.DataFrame:
    """Soma `quantidade × pontos` por (id_servidor, ano), só para quem está na base.

    Retorna colunas: `id_servidor`, `ano`, `raw` (produção bruta).
    """
    siape_to_id = siape_to_id_servidor(docentes)
    frames: list[pd.DataFrame] = []

    for ano in PERIOD_YEARS:
        ind = raw_io.read_raw(
            f"indicadores_pesquisa/indicadores-pesquisa-{ano}.csv"
        )
        raw = pd.Series(0.0, index=ind.index)
        for col, pts in PRODUCTION_POINTS.items():
            raw = raw + raw_io.to_number(ind[col]).fillna(0) * pts

        ind = ind.assign(raw=raw)
        ind["id_servidor"] = ind["siape"].map(siape_to_id)
        ind["ano"] = ano
        frames.append(ind[["id_servidor", "ano", "raw"]])

    prod = pd.concat(frames, ignore_index=True)
    prod = prod[prod["id_servidor"].notna()].copy()
    return prod


def _normalize_by_centro(prod: pd.DataFrame, docentes: pd.DataFrame) -> pd.DataFrame:
    """Normaliza a produção pelo P95 do centro e limita a 100.

    Regras (tasks.md T15): P95 = 0 → usa o máximo; máximo = 0 → o subindicador
    "sai" (produção fica nula, nunca zero). A coluna `presente` marca quem está
    na base de indicadores (para separar "sai" de "ausente" mais adiante).
    """
    centro_of = dict(zip(docentes["id_servidor"], docentes["id_centro"]))
    prod = prod.copy()
    prod["id_centro"] = prod["id_servidor"].map(centro_of)

    stats = (
        prod.groupby(["id_centro", "ano"], dropna=False)["raw"]
        .agg(p95=lambda s: s.quantile(0.95), maximo="max")
        .reset_index()
    )
    prod = prod.merge(stats, on=["id_centro", "ano"], how="left")

    denom = prod["p95"].where(prod["p95"] > 0, prod["maximo"])
    prod["producao"] = (prod["raw"] / denom.where(denom > 0) * 100.0).clip(upper=100.0)
    prod["presente"] = True

    return prod[["id_servidor", "ano", "producao", "presente"]]


def _count_projetos(docentes: pd.DataFrame) -> pd.DataFrame:
    """Conta projetos de pesquisa coordenados por (id_servidor, ano).

    Um projeto conta no ano Y quando está ativo nele (`data_inicio` ≤ Y ≤
    `data_fim`), e não só no ano de início — assim um projeto de 2013–2016
    entra em 2014, 2015 e 2016. Contam-se projetos distintos por coordenador.
    """
    idserv = set(docentes["id_servidor"])
    proj, _bad = raw_io.read_raw_tolerant("projetos_pesquisa/projetos-de-pesquisa.csv")
    proj = proj[proj["id_coordenador"].isin(idserv)].copy()

    proj["ano_inicio"] = proj["data_inicio"].str[:4].astype("int64")
    proj["ano_fim"] = proj["data_fim"].str[:4].astype("int64")

    frames: list[pd.DataFrame] = []
    for ano in PERIOD_YEARS:
        active = proj[(proj["ano_inicio"] <= ano) & (proj["ano_fim"] >= ano)]
        cnt = (
            active.groupby("id_coordenador")["id_projeto_pesquisa"]
            .nunique()
            .rename("projetos_pesquisa")
            .reset_index()
            .rename(columns={"id_coordenador": "id_servidor"})
        )
        cnt["ano"] = ano
        frames.append(cnt)

    return pd.concat(frames, ignore_index=True)[
        ["id_servidor", "ano", "projetos_pesquisa"]
    ]


def _count_bolsistas(docentes: pd.DataFrame) -> pd.DataFrame:
    """Conta discentes distintos orientados por (id_servidor, ano)."""
    idserv = set(docentes["id_servidor"])
    bol = raw_io.read_raw("bolsistas_ic/bolsistas-iniciacao-cientificia.csv")
    bol = bol[bol["ano"].isin([str(y) for y in PERIOD_YEARS])]
    bol = bol[bol["id_orientador"].isin(idserv)]

    cnt = (
        bol.groupby(["id_orientador", "ano"])["id_discente"]
        .nunique()
        .rename("bolsistas_ic")
        .reset_index()
        .rename(columns={"id_orientador": "id_servidor"})
    )
    cnt["ano"] = cnt["ano"].astype("int64")
    return cnt


def build_pesquisa_ano(docentes: pd.DataFrame) -> pd.DataFrame:
    """Monta `pesquisa_ano` no formato do contrato (1 linha por id_servidor × ano)."""
    anos = list(PERIOD_YEARS)
    # grade id_servidor × ano
    grid = docentes[["id_servidor"]].drop_duplicates().merge(
        pd.DataFrame({"ano": anos}), how="cross"
    )

    producao = _normalize_by_centro(_raw_production(docentes), docentes)
    projetos = _count_projetos(docentes)
    bolsistas = _count_bolsistas(docentes)

    out = grid.merge(producao, on=["id_servidor", "ano"], how="left")
    out = out.merge(projetos, on=["id_servidor", "ano"], how="left")
    out = out.merge(bolsistas, on=["id_servidor", "ano"], how="left")

    # ausente = não está na base de indicadores daquele ano (≠ "sai", que é
    # presente mas com o centro sem produção — produção nula nos dois casos).
    out["producao_ausente"] = ~(out["presente"].fillna(False).astype(bool))
    out = out.drop(columns=["presente"])
    out["projetos_pesquisa"] = out["projetos_pesquisa"].fillna(0).astype("int64")
    out["bolsistas_ic"] = out["bolsistas_ic"].fillna(0).astype("int64")
    out["ano"] = out["ano"].astype("int64")

    return out[
        ["id_servidor", "ano", "producao", "projetos_pesquisa", "bolsistas_ic", "producao_ausente"]
    ].sort_values(["id_servidor", "ano"]).reset_index(drop=True)
