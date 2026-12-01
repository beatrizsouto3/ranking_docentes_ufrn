"""População de docentes e mapas de identificadores — trilha do Alan (A02–A04).

O contrato (tasks.md, seção 1) usa `siape` como chave. Este módulo carrega a
população elegível com `siape` e oferece os mapas de identificadores usados nos
ETLs de Pesquisa e Extensão:

- `siape -> centro` para a normalização da produção pelo P95 do centro (A02);
- `id_docente -> siape` via ponte validada (Bia, B01) com fallback para
  `id_servidor -> siape` do cadastro de 02/2019, usada em projetos e bolsistas (A03);
- `nome normalizado -> siape` (apenas nomes únicos) para extensão (A04).

A fonte oficial da população é `data/processed/elegiveis.parquet` (D02, Davi).
Se o arquivo não existir, a população é gerada na hora por `src.population.eligible`,
com as mesmas regras.
"""
from __future__ import annotations

import pandas as pd

# PERIOD_YEARS fica disponível aqui porque os ETLs e testes de Pesquisa/Extensão o importam deste módulo
from src.common.raw_io import PERIOD_YEARS, ROOT, TEACHERS_2019_FILE, normalize_name, read_raw
from src.population.eligible import OUTPUT as ELEGIVEIS_PATH
from src.population.eligible import build_eligible

PROCESSED = ROOT / "data" / "processed"
PONTE_PATH = PROCESSED / "ponte_docente_siape.parquet"


def load_elegiveis() -> pd.DataFrame:
    """População elegível com `siape`, `nome`, `id_centro` e `centro`.

    Usa `elegiveis.parquet` (D02) quando existir e tiver as colunas `siape` e
    `id_centro`; caso contrário gera com `build_eligible()` (mesmas regras).
    `siape` é normalizado para string para casar com as bases lidas por raw_io.
    """
    if ELEGIVEIS_PATH.exists():
        df = pd.read_parquet(ELEGIVEIS_PATH)
        if {"siape", "id_centro"} <= set(df.columns):
            return _normalizar_siape(df)
    return _normalizar_siape(build_eligible()[0])


def _normalizar_siape(df: pd.DataFrame) -> pd.DataFrame:
    """Garante `siape` como string (chave do contrato)."""
    df = df.copy()
    df["siape"] = df["siape"].astype(str)
    return df


def load_ponte() -> pd.DataFrame | None:
    """Ponte `id_docente -> siape` (Bia, B01), se já entregue."""
    if PONTE_PATH.exists():
        return pd.read_parquet(PONTE_PATH)
    return None


def siape_to_centro(docentes: pd.DataFrame) -> dict:
    """Mapa `siape -> id_centro` (pode ser nulo)."""
    return dict(zip(docentes["siape"], docentes["id_centro"]))


def nome_to_siape(docentes: pd.DataFrame) -> dict:
    """Mapa `nome normalizado -> siape`, apenas para nomes únicos no cadastro.

    Nomes ambíguos (2+ docentes com o mesmo nome normalizado) ficam de fora,
    respeitando a regra "só nomes únicos" da junção de extensão (A04).
    """
    norm = normalize_name(docentes["nome"])
    counts = norm.value_counts()
    keep = set(counts[counts == 1].index)
    out: dict[str, str] = {}
    for n, s in zip(norm.tolist(), docentes["siape"].tolist()):
        if n in keep:
            out[n] = s
    return out


def nomes_ambiguos(docentes: pd.DataFrame) -> set:
    """Conjunto de `siape` cujo nome normalizado aparece 2+ vezes no cadastro."""
    norm = normalize_name(docentes["nome"])
    counts = norm.value_counts()
    ambiguous = set(counts[counts > 1].index)
    return {s for n, s in zip(norm.tolist(), docentes["siape"].tolist()) if n in ambiguous}


def build_id_to_siape(ponte: pd.DataFrame | None) -> tuple[dict, str]:
    """Mapa `id_docente -> siape`.

    Prefere a ponte validada (B01). Sem ela, usa `id_servidor -> siape` do cadastro
    de 02/2019: o cadastro atual não tem `id_servidor`, e `id_docente` = `id_servidor`
    (tasks.md, V4). Quem entrou depois de 02/2019 fica sem vínculo nesse fallback.
    Devolve também a origem usada, para o relatório de curadoria (A05).
    """
    if ponte is not None and not ponte.empty and {"id_docente", "siape"} <= set(ponte.columns):
        return dict(zip(ponte["id_docente"], ponte["siape"])), "ponte_docente_siape"
    raw = read_raw(TEACHERS_2019_FILE, usecols=["id_servidor", "siape"])
    return dict(zip(raw["id_servidor"], raw["siape"])), "cadastro_2019_id_servidor"
