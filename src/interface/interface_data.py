"""Carregamento de dados para a interface Streamlit (A06/A07).

Cada tabela do contrato é lida de `data/processed/` (dado real) e, se não
existir, de `data/processed/mock/` (dado de teste). Assim a interface funciona
antes de todos os ETLs reais chegarem, como o contrato prevê.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.common.raw_io import ROOT

PROCESSED = ROOT / "data" / "processed"
MOCK = PROCESSED / "mock"

CONTRACT_TABLES = {
    "elegiveis": "Elegíveis",
    "ensino_ano": "Ensino",
    "pesquisa_ano": "Pesquisa",
    "extensao_ano": "Extensão",
    "scores": "Scores",
}


def load(name: str) -> pd.DataFrame | None:
    """Lê `data/processed/<name>.parquet` (ou o mock), retornando None se não há."""
    for base in (PROCESSED, MOCK):
        path = base / f"{name}.parquet"
        if path.exists():
            return pd.read_parquet(path)
    return None


def source(name: str) -> str:
    """Diz de onde a tabela veio: 'real', 'mock' ou 'ausente'."""
    if (PROCESSED / f"{name}.parquet").exists():
        return "real"
    if (MOCK / f"{name}.parquet").exists():
        return "mock"
    return "ausente"
