"""Leitura padronizada dos CSVs brutos do dados.ufrn.br (portal atual e cópias antigas do Wayback)."""
import csv
import unicodedata
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"

PERIOD_YEARS = (2017, 2018, 2019)
SEMESTERS = [f"{y}.{s}" for y in PERIOD_YEARS for s in (1, 2)]

# No portal todos os semestres seguem o padrão matricula-componente-AAAAS.csv
ENROLLMENT_FILES = {semester: f"matricula-componente-{semester.replace('.', '')}.csv" for semester in SEMESTERS}

# Cadastro atual (portal, só quem ainda está na UFRN) e cópia de 02/2019 (Wayback, mede o viés)
TEACHERS_FILE = "docentes/docentes.csv"
TEACHERS_2019_FILE = "docentes_2019/docentes.csv"

VALID_COMPONENT_TYPES = {"DISCIPLINA", "MÓDULO", "ATIVIDADE", "BLOCO"}


def read_raw(relative_path, usecols=None, strip=True):
    """Lê um CSV bruto como texto, sem colunas fantasmas e sem espaços sobrando."""
    df = pd.read_csv(
        RAW / relative_path,
        sep=";",
        dtype=str,
        encoding="utf-8-sig",
        usecols=usecols,
    )
    df = df.loc[:, ~df.columns.str.startswith("Unnamed")]
    if strip:
        df = df.apply(lambda col: col.str.strip())
        df = df.replace("", pd.NA)
    return df


def read_raw_tolerant(relative_path):
    """Lê CSVs com linhas malformadas: descarta as que têm nº de campos errado e as devolve à parte."""
    with open(RAW / relative_path, encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh, delimiter=";")
        header = next(reader)
        good, bad = [], []
        for line_no, row in enumerate(reader, start=2):
            if len(row) == len(header):
                good.append(row)
            else:
                bad.append((line_no, len(row)))
    df = pd.DataFrame(good, columns=header, dtype=str)
    df = df.loc[:, [c for c in df.columns if c]]
    df = df.apply(lambda col: col.str.strip()).replace("", pd.NA)
    return df, pd.DataFrame(bad, columns=["linha", "n_campos"])


def read_components():
    """Componentes curriculares: textos longos deslocam colunas, então só ficam linhas com id e tipo válidos."""
    cols = ["id_componente", "tipo_componente", "codigo", "nivel", "nome", "unidade_responsavel"]
    df = read_raw("componentes/componentes-curriculares-presenciais.csv", usecols=cols)
    valid = df["id_componente"].str.fullmatch(r"\d+", na=False) & df["tipo_componente"].isin(VALID_COMPONENT_TYPES)
    return df[valid].copy(), int((~valid).sum())


def read_classes(semester):
    year, term = semester.split(".")
    return read_raw(f"turmas/turmas-{year}.{term}.csv").assign(semestre=semester)


def read_enrollments(semester, usecols=None):
    return read_raw(f"matriculas/{ENROLLMENT_FILES[semester]}", usecols=usecols).assign(semestre=semester)


def to_number(series):
    """Converte texto com vírgula decimal em número; o que não for número vira NaN."""
    return pd.to_numeric(series.str.replace(",", ".", regex=False), errors="coerce")


def normalize_name(series):
    """Nome em maiúsculas, sem acento e sem espaços repetidos, para junção por nome."""
    def _norm(text):
        if not isinstance(text, str):
            return text
        text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
        return " ".join(text.upper().split())

    return series.map(_norm)
