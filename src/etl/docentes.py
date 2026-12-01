"""População elegível e mapas de identificadores (siape, id_docente, nome) usados por Pesquisa e Extensão."""
from __future__ import annotations

import pandas as pd

# PERIOD_YEARS é reexportado: Pesquisa, Extensão e testes importam daqui
from src.common.raw_io import PERIOD_YEARS, ROOT, TEACHERS_2019_FILE, normalize_name, read_raw
from src.population.eligible import OUTPUT as ELEGIVEIS_PATH
from src.population.eligible import build_eligible

PROCESSED = ROOT / "data" / "processed"
PONTE_PATH = PROCESSED / "ponte_docente_siape.parquet"


def load_elegiveis() -> pd.DataFrame:
    """Lê elegiveis.parquet ou, se faltar, gera com as mesmas regras; siape sempre como texto."""
    if ELEGIVEIS_PATH.exists():
        df = pd.read_parquet(ELEGIVEIS_PATH)
        if {"siape", "id_centro"} <= set(df.columns):
            return _normalizar_siape(df)
    return _normalizar_siape(build_eligible()[0])


def _normalizar_siape(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["siape"] = df["siape"].astype(str)
    return df


def load_ponte() -> pd.DataFrame | None:
    if PONTE_PATH.exists():
        return pd.read_parquet(PONTE_PATH)
    return None


def siape_to_centro(docentes: pd.DataFrame) -> dict:
    return dict(zip(docentes["siape"], docentes["id_centro"]))


def nome_to_siape(docentes: pd.DataFrame) -> dict:
    """Nome normalizado -> siape, só para nomes únicos (homônimos ficam de fora)."""
    norm = normalize_name(docentes["nome"])
    counts = norm.value_counts()
    keep = set(counts[counts == 1].index)
    out: dict[str, str] = {}
    for n, s in zip(norm.tolist(), docentes["siape"].tolist()):
        if n in keep:
            out[n] = s
    return out


def nomes_ambiguos(docentes: pd.DataFrame) -> set:
    norm = normalize_name(docentes["nome"])
    counts = norm.value_counts()
    ambiguous = set(counts[counts > 1].index)
    return {s for n, s in zip(norm.tolist(), docentes["siape"].tolist()) if n in ambiguous}


def build_id_to_siape(ponte: pd.DataFrame | None) -> tuple[dict, str]:
    """id_docente -> siape pela ponte; sem ela, pelo cadastro de 2019 (id_docente = id_servidor).
    Devolve também a origem usada; quem entrou depois de 02/2019 fica sem vínculo no fallback."""
    if ponte is not None and not ponte.empty and {"id_docente", "siape"} <= set(ponte.columns):
        valid = ponte[ponte["siape"].notna()].copy()
        if "status_vinculo" in valid:
            valid = valid[valid["status_vinculo"].isin({"turmas", "cadastro_2019", "ambos"})]
        if valid["id_docente"].duplicated().any():
            raise ValueError("ponte_docente_siape contém id_docente duplicado")
        return dict(zip(valid["id_docente"].astype(str), valid["siape"].astype(str))), "ponte_docente_siape"
    raw = read_raw(TEACHERS_2019_FILE, usecols=["id_servidor", "siape"])
    return dict(zip(raw["id_servidor"], raw["siape"])), "cadastro_2019_id_servidor"
