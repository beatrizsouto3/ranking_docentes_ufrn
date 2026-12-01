"""Gera pesquisa_ano: produção normalizada pelo P95 do centro, projetos e bolsistas de IC.
Produção e projetos podem ser nulos (fora da base, 2019 sem projetos); bolsistas nunca são."""
from __future__ import annotations

import pandas as pd

from src.common.config import load_config
from src.etl.docentes import PERIOD_YEARS, build_id_to_siape, siape_to_centro
from src.common.raw_io import TEACHERS_2019_FILE, read_raw, read_raw_tolerant, to_number

# Só a cópia de 2017–2018 tem coordenador confiável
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

# Contadores da última execução de build_pesquisa_ano, lidos pelo relatório de qualidade
DIAGNOSTICO: dict = {
    "producao_capped": 0,
    "producao_denom_zero": 0,
    "producao_referencia_ufrn": 0,
}


def _production_points() -> dict:
    return load_config()["production_points"]


def _raw_production(docentes: pd.DataFrame) -> pd.DataFrame:
    """Soma quantidade × pontos por siape e ano; orientações e bancas ficam fora para não repetir bolsistas."""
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
    """Divide pelo P95 do centro/ano (UFRN se o centro é pequeno ou falta) e limita a 100.
    P95 = 0 usa o máximo; máximo = 0 deixa a produção nula com motivo."""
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
    """Projetos coordenados por siape e ano; o projeto conta em todo ano em que está ativo."""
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
    """Discentes de IC distintos por siape e ano; id_orientador é um id_docente e passa pela ponte."""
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


def _link_breakdown(ids: pd.Series, id_to_siape: dict, eligible: set, tied_ids: set, id_to_siape_2019: dict) -> dict:
    """Separa os ids não ligados em fora da população (siape conhecido, não elegível), empate na ponte e sem vínculo."""
    ids = pd.Series(ids.dropna().unique()).astype(str)
    siape = ids.map(id_to_siape)
    siape_any = siape.fillna(ids.map(id_to_siape_2019))
    linked = siape.isin(eligible)
    tied = ~linked & ids.isin(tied_ids)
    outside = ~linked & ~tied & siape_any.notna() & ~siape_any.isin(eligible)
    total = len(ids)
    return {
        "total_ids": total,
        "ligados": int(linked.sum()),
        "perdidos": total - int(linked.sum()),
        "fora_da_populacao": int(outside.sum()),
        "empate_na_ponte": int(tied.sum()),
        "sem_vinculo": int((~linked & ~tied & ~outside).sum()),
    }


def perdas_vinculo(docentes: pd.DataFrame, id_to_siape: dict, ponte: pd.DataFrame | None = None) -> dict:
    """Ids de coordenador (projetos ativos em 2017–2018) e de orientador (IC do período) que não ligam a um elegível."""
    eligible = set(docentes["siape"].astype(str))
    tied_ids = set()
    if ponte is not None and "status_vinculo" in ponte:
        tied_ids = set(ponte.loc[ponte["status_vinculo"] == "empate", "id_docente"].astype(str))
    raw_2019 = read_raw(TEACHERS_2019_FILE, usecols=["id_servidor", "siape"])
    id_to_siape_2019 = dict(zip(raw_2019["id_servidor"].astype(str), raw_2019["siape"].astype(str)))

    proj, _ = read_raw_tolerant("projetos_pesquisa/projetos-de-pesquisa.csv")
    start = pd.to_numeric(proj["data_inicio"].str[:4], errors="coerce")
    end = pd.to_numeric(proj["data_fim"].str[:4], errors="coerce")
    active = proj[(start <= max(PROJETOS_ANOS_ATIVOS)) & (end >= min(PROJETOS_ANOS_ATIVOS))]

    bol = read_raw("bolsistas_ic/bolsistas-iniciacao-cientificia.csv")
    bol = bol[bol["ano"].isin([str(y) for y in PERIOD_YEARS])]
    bol = bol[bol["categoria"].isin(BOLSISTAS_CATEGORIAS) & bol["status"].isin(BOLSISTAS_STATUS)]

    return {
        "projetos": _link_breakdown(active["id_coordenador"], id_to_siape, eligible, tied_ids, id_to_siape_2019),
        "bolsistas": _link_breakdown(bol["id_orientador"], id_to_siape, eligible, tied_ids, id_to_siape_2019),
    }


def _motivo_pesquisa(producao_ausente, motivo_prod, projetos_ausente) -> list:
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
    out.loc[out["projetos_pesquisa_ausente"], "projetos_pesquisa"] = pd.NA
    # Em 2017–2018 a falta de projeto é zero real, não nulo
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
