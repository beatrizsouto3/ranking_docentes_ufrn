"""Lê o PostgreSQL quando DATABASE_URL existe; senão usa Parquets locais."""
from __future__ import annotations

import os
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
    if name not in CONTRACT_TABLES:
        raise ValueError(f"Tabela desconhecida: {name}")
    if os.environ.get("DATABASE_URL"):
        import psycopg

        table = "docente" if name == "elegiveis" else name
        with psycopg.connect(os.environ["DATABASE_URL"]) as connection:
            with connection.cursor() as cursor:
                cursor.execute(f"SELECT * FROM {table}")
                return pd.DataFrame(cursor.fetchall(), columns=[col.name for col in cursor.description])
    for base in (PROCESSED, MOCK):
        path = base / f"{name}.parquet"
        if path.exists():
            return pd.read_parquet(path)
    return None


def source(name: str) -> str:
    if name not in CONTRACT_TABLES:
        raise ValueError(f"Tabela desconhecida: {name}")
    if os.environ.get("DATABASE_URL"):
        import psycopg

        with psycopg.connect(os.environ["DATABASE_URL"]) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT origem FROM carga_metadata WHERE id = 1")
                row = cursor.fetchone()
                return row[0] if row else "ausente"
    if (PROCESSED / f"{name}.parquet").exists():
        return "real"
    if (MOCK / f"{name}.parquet").exists():
        return "mock"
    return "ausente"
