"""Entrega e auditoria dos Parquets da trilha do Alan (A05).

Garante o contrato (1 linha por `siape × ano`), escreve os Parquets e produz o
relatório de qualidade com linhas lidas/descartadas, nulos versus zeros,
cobertura, duplicatas, outliers e cardinalidade — evidência de curadoria que o
tasks.md exige além dos Parquets.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.etl.docentes import PERIOD_YEARS
from src.common.raw_io import ROOT

PROCESSED = ROOT / "data" / "processed"


def test_cardinalidade(df: pd.DataFrame, name: str, n_docentes: int) -> None:
    """Garante 1 linha por (siape, ano) e que nenhuma junção multiplicou linhas.

    Levanta AssertionError em qualquer violação do contrato.
    """
    expected = n_docentes * len(PERIOD_YEARS)

    dup = df.duplicated(subset=["siape", "ano"]).sum()
    assert dup == 0, f"{name}: {dup} pares (siape, ano) duplicados"

    assert set(df["ano"].unique()) == set(PERIOD_YEARS), (
        f"{name}: anos inesperados {sorted(df['ano'].unique())}"
    )
    assert len(df) == expected, (
        f"{name}: {len(df)} linhas, esperado {expected} "
        f"({n_docentes} docentes x {len(PERIOD_YEARS)} anos)"
    )


def write_parquet(df: pd.DataFrame, name: str) -> Path:
    """Escreve `data/processed/<name>.parquet` e retorna o caminho."""
    PROCESSED.mkdir(parents=True, exist_ok=True)
    path = PROCESSED / f"{name}.parquet"
    df.to_parquet(path, index=False)
    return path


def resumo_cobertura(df: pd.DataFrame, value_col: str) -> dict:
    """Resumo simples de cobertura (fração de linhas não nulas e > 0)."""
    total = len(df)
    non_null = int(df[value_col].notna().sum())
    above_zero = int((df[value_col].fillna(0) > 0).sum())
    return {"total": total, "nao_nulo": non_null, "acima_de_zero": above_zero}


def outliers(series: pd.Series) -> dict:
    """Estatísticas básicas para detectar extremos (min, p95, p99, max)."""
    s = pd.to_numeric(series, errors="coerce").dropna()
    if s.empty:
        return {"n": 0, "min": None, "p95": None, "p99": None, "max": None}
    return {
        "n": int(s.size),
        "min": float(s.min()),
        "p95": float(s.quantile(0.95)),
        "p99": float(s.quantile(0.99)),
        "max": float(s.max()),
    }


def _origem_arquivos(inventario: dict | None) -> dict:
    """Mapa arquivo -> origem (portal/wayback) a partir do inventário (A01)."""
    if not inventario:
        return {}
    out = {}
    for grupo in ("produção", "projetos", "bolsistas", "extensao"):
        for f in inventario.get(grupo, []):
            if isinstance(f, dict) and "arquivo" in f:
                out[f["arquivo"]] = f.get("origem")
    return out


def _linhas_descartadas(inventario: dict | None) -> dict:
    """Linhas malformadas/descartadas por arquivo (linhas lidas vs descartadas)."""
    if not inventario:
        return {}
    out = {}
    for grupo in ("produção", "projetos", "bolsistas", "extensao"):
        for f in inventario.get(grupo, []):
            if isinstance(f, dict) and "linhas_malformadas" in f:
                out[f["arquivo"]] = int(f["linhas_malformadas"])
    return out


def _duplicatas(inventario: dict | None) -> dict:
    """Duplicatas de chave por arquivo (siape na produção, id_atividade na extensão)."""
    if not inventario:
        return {}
    out = {}
    for f in inventario.get("produção", []):
        if isinstance(f, dict) and "siape_duplicados" in f:
            out[f["arquivo"]] = {"siape_duplicados": int(f["siape_duplicados"])}
    for f in inventario.get("extensao", []):
        if isinstance(f, dict) and "id_atividade_duplicados" in f:
            out.setdefault(f["arquivo"], {})["id_atividade_duplicados"] = int(
                f["id_atividade_duplicados"]
            )
    return out


def relatorio_qualidade(
    pesquisa: pd.DataFrame, extensao: pd.DataFrame, n_docentes: int, origem_id: str,
    vinculo: dict | None = None, inventario: dict | None = None,
    diag_pesquisa: dict | None = None,
) -> dict:
    """Monta o dicionário do relatório de qualidade (A05)."""
    rel = {
        "n_docentes": n_docentes,
        "anos": list(PERIOD_YEARS),
        "origem_id_docente": origem_id,
        "pesquisa_linhas": len(pesquisa),
        "extensao_linhas": len(extensao),
        "pesquisa_producao_ausente": int(pesquisa["producao_ausente"].sum()),
        "pesquisa_projetos_ausente": int(pesquisa["projetos_pesquisa_ausente"].sum()),
        "pesquisa_com_motivo": int(pesquisa["motivo_ausencia_pesquisa"].notna().sum()),
        "extensao_nome_ambiguo": int(
            (extensao["motivo_ausencia_extensao"] == "nome ambiguo no cadastro (falha de vinculo)").sum()
        ),
        "cobertura": {
            "producao": resumo_cobertura(pesquisa, "producao"),
            "projetos_pesquisa": resumo_cobertura(pesquisa, "projetos_pesquisa"),
            "bolsistas_ic": resumo_cobertura(pesquisa, "bolsistas_ic"),
            "acoes_extensao": resumo_cobertura(extensao, "acoes_extensao"),
        },
        "outliers": {
            "producao": outliers(pesquisa["producao"]),
            "projetos_pesquisa": outliers(pesquisa["projetos_pesquisa"]),
            "bolsistas_ic": outliers(pesquisa["bolsistas_ic"]),
            "acoes_extensao": outliers(extensao["acoes_extensao"]),
        },
        "origem_arquivos": _origem_arquivos(inventario),
        "linhas_descartadas": _linhas_descartadas(inventario),
        "duplicatas": _duplicatas(inventario),
    }
    if diag_pesquisa is not None:
        rel["producao_valores_extremos"] = {
            "cortados_no_teto_100": int(diag_pesquisa.get("producao_capped", 0)),
            "centro_ano_com_denominador_zero": int(diag_pesquisa.get("producao_denom_zero", 0)),
            "normalizados_pelo_p95_ufrn": int(diag_pesquisa.get("producao_referencia_ufrn", 0)),
        }
    if vinculo is not None:
        rel["perdas_vinculo"] = vinculo
    return rel


def salvar_relatorio(rel: dict) -> Path:
    """Grava o relatório de qualidade como JSON em data/processed/."""
    import json

    PROCESSED.mkdir(parents=True, exist_ok=True)
    path = PROCESSED / "relatorio_alan.json"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(rel, fh, ensure_ascii=False, indent=2)
    return path
