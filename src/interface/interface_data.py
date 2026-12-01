"""Lê as tabelas do contrato de data/processed/ (real) ou, se faltarem, de data/processed/mock/."""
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
    "notas_ano": "Notas anuais",
    "perfis": "Perfis",
    "scores": "Scores",
}


def load(name: str) -> pd.DataFrame | None:
    for base in (PROCESSED, MOCK):
        path = base / f"{name}.parquet"
        if path.exists():
            return pd.read_parquet(path)
    return None


def source(name: str) -> str:
    if (PROCESSED / f"{name}.parquet").exists():
        return "real"
    if (MOCK / f"{name}.parquet").exists():
        return "mock"
    return "ausente"
