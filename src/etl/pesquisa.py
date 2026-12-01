"""ETL de Pesquisa — trilha do Alan (A02 produção e A03 projetos/bolsistas).

A02 — Produção científica:
    lê `indicadores-pesquisa-2017/18/19`, liga por `siape`, aplica os pontos da
    seção 2.2 (lidos da configuração) e normaliza pelo P95 do centro/ano.
    Centros com menos de 20 elegíveis e docentes sem centro usam o P95 da UFRN no ano.

A03 — Projetos e bolsistas:
    projetos = cópia com coordenador (2017–2018); 2019 fica nulo para todos com
    flag de fonte indisponível. Projetos contam em cada ano em que estão ativos.
    Bolsistas = discentes distintos por orientador/ano, ligados por `siape` via
    ponte (com fallback); entram IC e IT nos três status do arquivo.

Contrato de saída (tasks.md, seção 1):
    pesquisa_ano.parquet = `siape`, `ano`, `producao`, `projetos_pesquisa`,
    `bolsistas_ic`, `producao_ausente`, `projetos_pesquisa_ausente`,
    `motivo_ausencia_pesquisa`.

Zero observado, dado ausente e falha de vínculo são diferentes (tasks.md, l.15):
    - `bolsistas_ic` é sempre 0+ (zero observado quando não há discentes);
    - `producao` e `projetos_pesquisa` podem ser nulos (dado ausente), com flag;
    - `producao_ausente` marca quem não está na base daquele ano;
    - `projetos_pesquisa_ausente` marca a ausência estrutural de 2019.
"""
from __future__ import annotations

import pandas as pd

from src.common.config import load_config
from src.etl.docentes import PERIOD_YEARS, build_id_to_siape, siape_to_centro
from src.common.raw_io import read_raw, read_raw_tolerant, to_number

# A cópia de projetos com coordenador confiável cobre 2017–2018 (tasks.md, l.52).
PROJETOS_ANOS_ATIVOS = (2017, 2018)

# Abaixo disso o P95 do centro não tem sentido (STI, IH, EMUFRN têm 1–5 elegíveis)
MIN_CENTER_SIZE = 20

# Iniciação Tecnológica orienta pesquisa como a IC; os três status são vínculos válidos
BOLSISTAS_CATEGORIAS = {"Iniciação Científica (IC)", "Iniciação Tecnológica (IT)"}
BOLSISTAS_STATUS = {"FINALIZADO", "PENDENTE DE RELATORIO", "EM ANDAMENTO"}

CONTRACT_COLS = [
    "siape", "ano", "producao", "projetos_pesquisa", "bolsistas_ic",
    "producao_ausente", "projetos_pesquisa_ausente", "motivo_ausencia_pesquisa",
]

# Diagnóstico da última execução de `build_pesquisa_ano`, lido pelo pipeline
# (A05) para registrar valores extremos antes do limite a 100 e a regra de
# P95/máximo zero (A02). Zera a cada chamada.
DIAGNOSTICO: dict = {
    "producao_capped": 0,
    "producao_denom_zero": 0,
    "producao_referencia_ufrn": 0,
}


def _production_points() -> dict:
    """Pontos de cada item de produção (tasks.md, seção 2.2), vindos da config."""
    return load_config()["production_points"]


def _raw_production(docentes: pd.DataFrame) -> pd.DataFrame:
    """Soma `quantidade × pontos` por (siape, ano), só para quem está na população.

    Retorna `siape`, `ano`, `raw`. Orientações e bancas não entram (ficam de fora
    dos pontos, evitando sobreposição com bolsistas de IC).
    """
    points = _production_points()
    eligible = set(docentes["siape"].astype(str))
    frames = []
    for ano in PERIOD_YEARS:
        ind = read_raw(f"indicadores_pesquisa/indicadores-pesquisa-{ano}.csv")
        ind = ind[ind["siape"].astype(str).isin(eligible)]
        raw = pd.Series(0.0, index=ind.index)
        for col in [c for c in points if c in ind.columns]:
            raw = raw + to_number(ind[col]).fillna(0) * points[col]
        frames.append(ind[["siape", "ano"]].assign(raw=raw).assign(ano=ano))
    return pd.concat(frames, ignore_index=True)[["siape", "ano", "raw"]]


def _normalize_by_centro(prod: pd.DataFrame, docentes: pd.DataFrame) -> tuple[pd.DataFrame, int, int, int]:
    """Normaliza a produção pelo P95 do centro/ano e limita a 100.

    Regras (tasks.md, A02): centro com menos de `MIN_CENTER_SIZE` elegíveis e
    docente sem centro usam o P95 da UFRN no ano; P95 = 0 usa o máximo; máximo = 0
    retira o subindicador daquele grupo/ano (produção nula, nunca zero). Retorna
    `siape`, `ano`, `producao`, `presente`, `motivo_prod` e, à parte, os contadores
    de valores cortados no teto 100, de linhas com denominador zero e de linhas
    normalizadas pela UFRN.
    """
    prod = prod.reset_index(drop=True)
    prod["id_centro"] = prod["siape"].map(siape_to_centro(docentes))
    center_size = docentes["id_centro"].value_counts()
    by_ufrn = prod["id_centro"].map(center_size).fillna(0) < MIN_CENTER_SIZE

    def _stats(keys):
        return prod.groupby(keys)["raw"].agg(p95=lambda s: s.quantile(0.95), maximo="max").reset_index()

    center = prod.merge(_stats(["id_centro", "ano"]), on=["id_centro", "ano"], how="left")
    ufrn = prod.merge(_stats(["ano"]), on="ano", how="left")
    p95 = center["p95"].where(~by_ufrn, ufrn["p95"])
    maximo = center["maximo"].where(~by_ufrn, ufrn["maximo"])

    denom = p95.where(p95 > 0, maximo)
    unclipped = prod["raw"] / denom.where(denom > 0) * 100.0
    n_capped = int((unclipped > 100.0).sum())
    n_denom_zero = int((denom == 0).sum())

    prod["producao"] = unclipped.clip(upper=100.0)
    prod["motivo_prod"] = pd.NA
    prod.loc[denom == 0, "producao"] = pd.NA
    prod.loc[denom == 0, "motivo_prod"] = "producao: P95 e maximo zero no grupo/ano"
    prod["presente"] = True
    out = prod[["siape", "ano", "producao", "presente", "motivo_prod"]]
    return out, n_capped, n_denom_zero, int(by_ufrn.sum())


def _count_projetos(docentes: pd.DataFrame, id_to_siape: dict) -> pd.DataFrame:
    """Conta projetos de pesquisa coordenados por (siape, ano), só em 2017–2018.

    Um projeto conta no ano Y quando está ativo nele (`data_inicio` ≤ Y ≤
    `data_fim`), e não apenas no ano de início. O identificador `id_coordenador`
    é ligado a `siape` via ponte/fallback.
    """
    proj, _bad = read_raw_tolerant("projetos_pesquisa/projetos-de-pesquisa.csv")
    proj = proj.copy()
    proj["siape"] = proj["id_coordenador"].map(id_to_siape)
    proj = proj[proj["siape"].isin(set(docentes["siape"].astype(str)))]

    proj["ano_inicio"] = pd.to_numeric(proj["data_inicio"].str[:4], errors="coerce")
    proj["ano_fim"] = pd.to_numeric(proj["data_fim"].str[:4], errors="coerce")
    proj = proj.dropna(subset=["ano_inicio", "ano_fim"])

    frames = []
    for ano in PROJETOS_ANOS_ATIVOS:
        ativos = proj[(proj["ano_inicio"] <= ano) & (proj["ano_fim"] >= ano)]
        cnt = (
            ativos.groupby("siape")["id_projeto_pesquisa"]
            .nunique()
            .rename("projetos_pesquisa")
            .reset_index()
        )
        cnt["ano"] = ano
        frames.append(cnt)
    return pd.concat(frames, ignore_index=True)[["siape", "ano", "projetos_pesquisa"]]


def _count_bolsistas(docentes: pd.DataFrame, id_to_siape: dict) -> pd.DataFrame:
    """Conta discentes de IC distintos por (siape, ano).

    `id_orientador` vive no espaço `id_docente`; é ligado a `siape` via
    ponte/fallback. Orientadores sem vínculo são relatados à parte (A05), não
    geram linha para docentes elegíveis.
    """
    bol = read_raw("bolsistas_ic/bolsistas-iniciacao-cientificia.csv")
    bol = bol[bol["ano"].isin([str(y) for y in PERIOD_YEARS])].copy()
    bol = bol[bol["categoria"].isin(BOLSISTAS_CATEGORIAS) & bol["status"].isin(BOLSISTAS_STATUS)]
    bol["siape"] = bol["id_orientador"].map(id_to_siape)
    bol = bol[bol["siape"].isin(set(docentes["siape"].astype(str)))]

    cnt = (
        bol.groupby(["siape", "ano"])["id_discente"]
        .nunique()
        .rename("bolsistas_ic")
        .reset_index()
    )
    cnt["ano"] = cnt["ano"].astype("int64")
    return cnt[["siape", "ano", "bolsistas_ic"]]


def perdas_vinculo(docentes: pd.DataFrame, id_to_siape: dict) -> dict:
    """Perdas de vínculo de projetos e bolsistas (A03).

    Conta identificadores únicos (`id_coordenador`, `id_orientador`) que não
    ligam a nenhum `siape` elegível. Com a ponte ausente, o fallback de
    docentes.csv deixa de fora orientadores que só existem no espaço `id_docente`.
    """
    eligible = set(docentes["siape"].astype(str))

    proj, _ = read_raw_tolerant("projetos_pesquisa/projetos-de-pesquisa.csv")
    proj_ids = pd.Series(proj["id_coordenador"].dropna().unique())
    proj_lig = int(proj_ids.map(id_to_siape).isin(eligible).sum())
    proj_total = len(proj_ids)

    bol = read_raw("bolsistas_ic/bolsistas-iniciacao-cientificia.csv")
    bol = bol[bol["ano"].isin([str(y) for y in PERIOD_YEARS])]
    bol = bol[bol["categoria"].isin(BOLSISTAS_CATEGORIAS) & bol["status"].isin(BOLSISTAS_STATUS)]
    bol_ids = pd.Series(bol["id_orientador"].dropna().unique())
    bol_lig = int(bol_ids.map(id_to_siape).isin(eligible).sum())
    bol_total = len(bol_ids)

    return {
        "projetos": {"total_ids": proj_total, "ligados": proj_lig,
                     "perdidos": proj_total - proj_lig},
        "bolsistas": {"total_ids": bol_total, "ligados": bol_lig,
                      "perdidos": bol_total - bol_lig},
    }


def _motivo_pesquisa(producao_ausente, motivo_prod, projetos_ausente) -> list:
    """Junta os motivos de ausência de Pesquisa em uma string (ou None)."""
    out = []
    for aus, mprod, paus in zip(producao_ausente, motivo_prod, projetos_ausente):
        reasons = []
        if bool(aus):
            reasons.append("producao fora da base de indicadores de pesquisa")
        if isinstance(mprod, str) and mprod:
            reasons.append(mprod)
        if bool(paus):
            reasons.append("projetos de pesquisa sem coordenador confiavel em 2019")
        out.append("; ".join(reasons) if reasons else None)
    return out


def build_pesquisa_ano(docentes: pd.DataFrame, ponte: pd.DataFrame | None = None) -> pd.DataFrame:
    """Monta `pesquisa_ano` no formato do contrato (1 linha por siape × ano)."""
    id_to_siape, _origem = build_id_to_siape(ponte)

    grid = (
        docentes[["siape"]]
        .drop_duplicates()
        .merge(pd.DataFrame({"ano": list(PERIOD_YEARS)}), how="cross")
    )

    norm, n_capped, n_denom_zero, n_ufrn = _normalize_by_centro(_raw_production(docentes), docentes)
    DIAGNOSTICO["producao_capped"] = n_capped
    DIAGNOSTICO["producao_denom_zero"] = n_denom_zero
    DIAGNOSTICO["producao_referencia_ufrn"] = n_ufrn

    out = grid.merge(norm, on=["siape", "ano"], how="left")
    out["presente"] = out["presente"].fillna(False).astype(bool)
    out["producao_ausente"] = ~out["presente"]

    proj = _count_projetos(docentes, id_to_siape)
    out = out.merge(proj, on=["siape", "ano"], how="left")
    out["projetos_pesquisa_ausente"] = out["ano"].isin([2019])
    # 2019: projetos nulos para todos (fonte indisponível)
    out.loc[out["projetos_pesquisa_ausente"], "projetos_pesquisa"] = pd.NA
    # 2017/2018: zero observado quando não há projeto
    mask = ~out["projetos_pesquisa_ausente"]
    out.loc[mask, "projetos_pesquisa"] = out.loc[mask, "projetos_pesquisa"].fillna(0)

    bol = _count_bolsistas(docentes, id_to_siape)
    out = out.merge(bol, on=["siape", "ano"], how="left")
    out["bolsistas_ic"] = out["bolsistas_ic"].fillna(0).astype("int64")

    out["motivo_ausencia_pesquisa"] = _motivo_pesquisa(
        out["producao_ausente"], out["motivo_prod"], out["projetos_pesquisa_ausente"]
    )

    out["ano"] = out["ano"].astype("int64")
    out["projetos_pesquisa"] = out["projetos_pesquisa"].astype("Int64")
    out = out.drop(columns=["presente", "motivo_prod"])

    return out[CONTRACT_COLS].sort_values(["siape", "ano"]).reset_index(drop=True)
