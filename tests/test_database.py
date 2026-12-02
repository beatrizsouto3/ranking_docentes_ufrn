import pandas as pd
import pytest

from src.contract.mock import CONTRACT
from src.database.load import prepare
from src.database.verify import compare


def contract_tables():
    tables = {"docente": pd.DataFrame([{
        "siape": "123", "nome": "Docente", "id_centro": "1", "centro": "CCS",
        "admissao": pd.Timestamp("2010-01-01"), "flag_tempo_de_casa": False,
    }])}
    for name, columns in CONTRACT.items():
        n = 3 if name.endswith("_ano") else 1
        rows = [{column: None for column in columns} for _ in range(n)]
        if "siape" in columns:
            for row in rows:
                row["siape"] = "123"
        if "ano" in columns:
            for row, year in zip(rows, (2017, 2018, 2019)):
                row["ano"] = year
        if name == "perfis":
            rows[0]["perfil"] = "P1"
        if name == "scores":
            rows[0]["perfil"] = "P1"
        tables[name] = pd.DataFrame(rows)
    return tables


def test_contract_accepts_complete_years_and_scores():
    tables = prepare(contract_tables())
    assert len(tables["centro"]) == 1
    assert len(tables["ensino_ano"]) == 3
    assert len(tables["scores"]) == 1


def test_duplicate_annual_key_is_rejected_before_load():
    tables = contract_tables()
    tables["ensino_ano"].loc[1, "ano"] = 2017
    with pytest.raises(ValueError, match="chave ausente ou duplicada"):
        prepare(tables)


def test_compare_accepts_sql_nulls_and_detects_changed_values():
    parquet = pd.DataFrame({"siape": ["1", "2"], "ano": [2017, 2017],
                            "n_respondentes": pd.Series([9, pd.NA], dtype="Int64")})
    database = pd.DataFrame({"siape": ["2", "1"], "ano": [2017, 2017],
                             "n_respondentes": [None, 9]})
    compare(parquet, database, ["siape", "ano"])
    database.loc[database["siape"] == "1", "n_respondentes"] = 10
    with pytest.raises(AssertionError, match="n_respondentes"):
        compare(parquet, database, ["siape", "ano"])
