"""Carga transacional do contrato Parquet para PostgreSQL.

Uso: python -m src.database.load --source mock|real [--input-dir DIR]
DATABASE_URL pode substituir a URL local padrão.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

import numpy as np
import pandas as pd

from src.common.raw_io import ROOT
from src.contract.mock import CONTRACT
from src.population.eligible import build_eligible

DEFAULT_URL = "postgresql://ranking:ranking_local@localhost:5432/ranking_docentes"
PROCESSED = ROOT / "data" / "processed"
ANNUAL = ("ensino_ano", "pesquisa_ano", "extensao_ano", "notas_ano")
ORDER = ("centro", "docente", "perfis", *ANNUAL, "scores")
ELIGIBLE_COLUMNS = ("siape", "nome", "id_centro", "centro", "admissao", "flag_tempo_de_casa")


def read_contract(source: str, input_dir: Path | None = None) -> dict[str, pd.DataFrame]:
    folder = input_dir or (PROCESSED / "mock" if source == "mock" else PROCESSED)
    names = ("elegiveis", *CONTRACT)
    missing = [name for name in names if not (folder / f"{name}.parquet").exists()]
    if missing == ["elegiveis"] and source == "mock" and input_dir is None:
        eligible = build_eligible()[0]
        missing = []
    elif missing:
        raise ValueError(f"Arquivos ausentes em {folder}: {', '.join(missing)}")
    else:
        eligible = pd.read_parquet(folder / "elegiveis.parquet")
    tables = {"docente": eligible}
    tables.update({name: pd.read_parquet(folder / f"{name}.parquet") for name in CONTRACT})
    return prepare(tables)


def prepare(tables: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Valida chaves e cobertura antes de alterar o banco."""
    result = {"docente": tables["docente"].loc[:, ELIGIBLE_COLUMNS].copy()}
    if result["docente"]["siape"].isna().any():
        raise ValueError("docente: siape ausente ou duplicado")
    result["docente"]["siape"] = result["docente"]["siape"].astype(str)
    ids = set(result["docente"]["siape"])
    if result["docente"]["siape"].duplicated().any():
        raise ValueError("docente: siape ausente ou duplicado")
    if result["docente"]["nome"].isna().any():
        raise ValueError("docente: nome ausente")
    for name in CONTRACT:
        df = tables[name].loc[:, CONTRACT[name]].copy()
        if "siape" in df:
            if df["siape"].isna().any():
                raise ValueError(f"{name}: siape ausente")
            df["siape"] = df["siape"].astype(str)
            if not set(df["siape"]) <= ids:
                raise ValueError(f"{name}: siape fora de elegiveis")
        key = ["siape", "ano"] if name in ANNUAL else ["siape"] if name == "scores" else ["perfil"]
        if df[key].isna().any().any() or df.duplicated(key).any():
            raise ValueError(f"{name}: chave ausente ou duplicada {key}")
        if name in ANNUAL and (len(df) != 3 * len(ids) or
                               set(df["ano"]) != {2017, 2018, 2019} or
                               df.groupby("siape")["ano"].nunique().ne(3).any()):
            raise ValueError(f"{name}: esperado um registro por docente em 2017–2019")
        if name == "scores" and (len(df) != len(ids) or set(df["siape"]) != ids):
            raise ValueError("scores: esperado um registro por docente")
        result[name] = df
    profile_ids = set(result["perfis"]["perfil"])
    if not set(result["scores"]["perfil"].dropna()) <= profile_ids:
        raise ValueError("scores: perfil sem referência em perfis")
    centers = result["docente"][["centro", "id_centro"]].dropna(subset=["centro"])
    if centers.dropna(subset=["id_centro"]).groupby("centro")["id_centro"].nunique().gt(1).any():
        raise ValueError("centro: sigla associada a mais de um id_centro")
    centers = centers.rename(columns={"centro": "sigla"}).drop_duplicates("sigla")
    result["centro"] = centers
    return result


def _value(value):
    if value is None or pd.isna(value):
        return None
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, pd.Timestamp):
        return value.date()
    return value


def _insert(cursor, name: str, df: pd.DataFrame) -> None:
    from psycopg import sql

    columns = list(df.columns)
    statement = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier(name),
        sql.SQL(", ").join(map(sql.Identifier, columns)),
        sql.SQL(", ").join(sql.Placeholder() for _ in columns),
    )
    rows = [tuple(_value(value) for value in row) for row in df.itertuples(index=False, name=None)]
    cursor.executemany(statement, rows)


def load(tables: dict[str, pd.DataFrame], source: str, url: str | None = None) -> dict[str, int]:
    import psycopg

    if source not in {"mock", "real"}:
        raise ValueError("source deve ser mock ou real")
    schema = (ROOT / "config" / "schema.sql").read_text(encoding="utf-8")
    with psycopg.connect(url or os.environ.get("DATABASE_URL", DEFAULT_URL)) as connection:
        with connection.cursor() as cursor:
            cursor.execute(schema)
            cursor.execute("TRUNCATE scores, notas_ano, ensino_ano, pesquisa_ano, extensao_ano, perfis, docente, centro RESTART IDENTITY CASCADE")
            for name in ORDER:
                _insert(cursor, name, tables[name])
            cursor.execute(
                "INSERT INTO carga_metadata (id, origem, carregado_em) VALUES (1, %s, now()) "
                "ON CONFLICT (id) DO UPDATE SET origem = EXCLUDED.origem, carregado_em = now()",
                (source,),
            )
            counts = {}
            for name in ORDER:
                cursor.execute(f"SELECT count(*) FROM {name}")
                counts[name] = cursor.fetchone()[0]
                if counts[name] != len(tables[name]):
                    raise ValueError(f"{name}: contagem divergente")
            cursor.execute("SELECT siape, score FROM scores ORDER BY siape")
            database_scores = pd.DataFrame(cursor.fetchall(), columns=["siape", "score"])
            parquet_scores = tables["scores"][["siape", "score"]].sort_values("siape").reset_index(drop=True)
            pd.testing.assert_series_equal(
                database_scores["score"].astype(float), parquet_scores["score"].astype(float),
                check_names=False, rtol=0, atol=1e-9,
            )
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", choices=("mock", "real"), required=True)
    parser.add_argument("--input-dir", type=Path)
    args = parser.parse_args()
    counts = load(read_contract(args.source, args.input_dir), args.source)
    print(f"Origem: {args.source}; contagens e scores conferidos contra Parquets")
    for name, count in counts.items():
        print(f"{name}: {count}")


if __name__ == "__main__":
    main()
