"""Confere os Parquets reais contra o PostgreSQL pela mesma leitura da interface.

Uso: python -m src.database.verify
DATABASE_URL pode substituir a URL local padrão.
"""
from __future__ import annotations

import os

import pandas as pd
from pandas.api.types import is_bool_dtype, is_numeric_dtype

from src.database.load import DEFAULT_URL, read_contract
from src.interface.interface_data import load as interface_load, source

KEYS = {
    "elegiveis": ["siape"],
    "ensino_ano": ["siape", "ano"],
    "pesquisa_ano": ["siape", "ano"],
    "extensao_ano": ["siape", "ano"],
    "notas_ano": ["siape", "ano"],
    "perfis": ["perfil"],
    "scores": ["siape"],
}


def compare(expected: pd.DataFrame, actual: pd.DataFrame, keys: list[str]) -> None:
    """Compara chaves, nulos e todos os valores, tolerando apenas diferenças de tipo do SQL."""
    if set(expected.columns) - set(actual.columns):
        raise AssertionError(f"Colunas ausentes no banco: {set(expected.columns) - set(actual.columns)}")
    if len(expected) != len(actual):
        raise AssertionError(f"Contagem divergente: Parquet={len(expected)}, banco={len(actual)}")
    if expected.duplicated(keys).any() or actual.duplicated(keys).any():
        raise AssertionError(f"Chaves duplicadas: {keys}")
    left = expected.sort_values(keys).reset_index(drop=True)
    right = actual.loc[:, left.columns].sort_values(keys).reset_index(drop=True)
    for name in left.columns:
        if name == "admissao":
            a, b = pd.to_datetime(left[name]), pd.to_datetime(right[name])
        elif is_bool_dtype(left[name]):
            a, b = left[name].astype("boolean"), right[name].astype("boolean")
        elif is_numeric_dtype(left[name]):
            a = pd.to_numeric(left[name]).astype("Float64")
            b = pd.to_numeric(right[name]).astype("Float64")
        else:
            a, b = left[name].astype("string"), right[name].astype("string")
        pd.testing.assert_series_equal(a, b, check_dtype=False, check_exact=False,
                                       rtol=0, atol=1e-9, obj=f"coluna {name}")


def verify() -> dict[str, int]:
    os.environ.setdefault("DATABASE_URL", DEFAULT_URL)
    if source("scores") != "real":
        raise AssertionError("O banco não está marcado como carga real")
    contract = read_contract("real")
    counts = {}
    for name, keys in KEYS.items():
        expected = contract["docente" if name == "elegiveis" else name]
        actual = interface_load(name)
        compare(expected, actual, keys)
        counts[name] = len(actual)

    teachers = interface_load("elegiveis")
    scores = interface_load("scores")
    joined = teachers.merge(scores, on="siape", how="inner", validate="one_to_one")
    if len(joined) != len(teachers):
        raise AssertionError("A interface perdeu docentes na junção com scores")
    return counts


if __name__ == "__main__":
    for name, count in verify().items():
        print(f"{name}: {count} linhas idênticas entre Parquet e leitura da interface no PostgreSQL")
