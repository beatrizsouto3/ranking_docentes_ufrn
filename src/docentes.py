"""População de docentes e mapas de identificadores — trilha do Alan (A02–A04).

O contrato (tasks.md, seção 1) usa `siape` como chave. Este módulo carrega a
população elegível com `siape` e oferece os mapas de identificadores usados nos
ETLs de Pesquisa e Extensão:

- `siape -> centro` para a normalização da produção pelo P95 do centro (A02);
- `id_docente -> siape` via ponte validada (Bia, B01) com fallback para
  `id_servidor -> siape` de docentes.csv, usada em projetos e bolsistas (A03);
- `nome normalizado -> siape` (apenas nomes únicos) para extensão (A04).

A fonte oficial da população é `data/processed/elegiveis.parquet` (D02, Davi).
Enquanto esse arquivo não chega (ou ainda está no recorte antigo), um fallback
reconstrói a população a partir de `docentes.csv`, filtrando o magistério
superior. O fallback é provisório: não aplica o filtro de admissão nem o de
turmas de graduação, que são responsabilidade do Davi (D02).
"""
from __future__ import annotations

import pandas as pd

from eligible import CATEGORY, MANUAL_CENTER, build_center_lookup
from raw_io import ROOT, normalize_name, read_raw

PROCESSED = ROOT / "data" / "processed"
ELEGIVEIS_PATH = PROCESSED / "elegiveis.parquet"
PONTE_PATH = PROCESSED / "ponte_docente_siape.parquet"

# Recorte de trabalho (tasks.md, linha 7). Davi reconcilia raw_io em D01; aqui
# fica uma cópia local para a trilha do Alan não depender do estado do D01.
PERIOD_YEARS = (2017, 2018, 2019)


def _build_elegiveis_fallback() -> pd.DataFrame:
    """Reconstrói a população a partir de docentes.csv (magistério superior).

    Não aplica o filtro de admissão/graduação (D02); só serve para destravar os
    ETLs enquanto o `elegiveis.parquet` definitivo não chega.
    """
    teachers = read_raw("docentes/docentes.csv")
    teachers = teachers[teachers["categoria"] == CATEGORY].copy()

    center_of, id_by_acronym = build_center_lookup()
    centers = teachers["id_unidade_lotacao"].map(center_of)
    teachers["id_centro"] = centers.map(lambda c: c[0])
    teachers["centro"] = centers.map(lambda c: c[1])

    # Centro de quem não tem caminho na hierarquia, pelo nome da lotação
    manual = teachers["lotacao"].map(MANUAL_CENTER)
    missing = teachers["centro"].isna() & manual.notna()
    teachers.loc[missing, "centro"] = manual[missing]
    teachers.loc[missing, "id_centro"] = manual[missing].map(id_by_acronym)

    cols = ["siape", "nome", "id_centro", "centro", "id_servidor", "admissao"]
    return teachers[cols].reset_index(drop=True)


def load_elegiveis() -> pd.DataFrame:
    """População elegível com `siape`, `nome`, `id_centro` e `centro`.

    Usa `elegiveis.parquet` (D02) quando existir e tiver as colunas `siape` e
    `id_centro`; caso contrário reconstrói de `docentes.csv` (provisório).
    `siape` é normalizado para string para casar com as bases lidas por raw_io.
    """
    if ELEGIVEIS_PATH.exists():
        df = pd.read_parquet(ELEGIVEIS_PATH)
        if {"siape", "id_centro"} <= set(df.columns):
            return _normalizar_siape(df)
    return _normalizar_siape(_build_elegiveis_fallback())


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

    Prefere a ponte validada (B01). Sem ela, cai em `id_servidor -> siape` de
    docentes.csv (provisório e sem validação). Devolve também a origem usada,
    para o relatório de curadoria (A05).
    """
    if ponte is not None and not ponte.empty and {"id_docente", "siape"} <= set(ponte.columns):
        return dict(zip(ponte["id_docente"], ponte["siape"])), "ponte_docente_siape"
    raw = read_raw("docentes/docentes.csv")
    return dict(zip(raw["id_servidor"], raw["siape"])), "docentes_id_servidor"
