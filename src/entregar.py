"""Entrega dos Parquets da trilha do Alan (T18) com testes de cardinalidade."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import raw_io
from .docentes import PERIOD_YEARS

PROCESSED = raw_io.ROOT / "data" / "processed"


def test_cardinalidade(df: pd.DataFrame, name: str, n_docentes: int) -> None:
    """Garante 1 linha por (id_servidor, ano) e que nenhuma junção multiplicou linhas.

    Levanta AssertionError em qualquer violação do contrato.
    """
    expected = n_docentes * len(PERIOD_YEARS)

    dup = df.duplicated(subset=["id_servidor", "ano"]).sum()
    assert dup == 0, f"{name}: {dup} pares (id_servidor, ano) duplicados"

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
    """Resumo simples de cobertura (fração de linhas com valor > 0 ou não nulo)."""
    total = len(df)
    non_null = int(df[value_col].notna().sum())
    above_zero = int((df[value_col].fillna(0) > 0).sum())
    return {"total": total, "nao_nulo": non_null, "acima_de_zero": above_zero}
