"""Lista de docentes (elegíveis) usada pelas trilhas de Pesquisa e Extensão.

Contrato (tasks.md, seção 1): o Davi entrega `elegiveis.parquet` com
`id_servidor`, `siape`, `nome`, `id_centro`, `centro`, `admissao` e
`flag_tempo_de_casa`. Enquanto esse arquivo (T02) não existe, este módulo
reconstrói a lista a partir de `docentes.csv` + `unidades.csv`, usando o
mesmo mapeamento lotação → centro documentado na metodologia.

A fonte oficial de `centro` é o `elegiveis.parquet` do Davi; o fallback abaixo
é provisório e só cobre o essencial para destravar o ETL de Pesquisa/Extensão.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import raw_io

PROCESSED = raw_io.ROOT / "data" / "processed"
ELEGIVEIS_PATH = PROCESSED / "elegiveis.parquet"

PERIOD_YEARS = raw_io.PERIOD_YEARS  # (2014, 2015, 2016)

# Unidades acadêmicas de topo da UFRN (centros + escolas + institutos).
# Identificadas empiricamente em `unidades.csv` (classificação ACADÊMICA,
# diretamente sob a UFRN, id 605) — mesmo critério do inventário.
TOP_ACADEMIC_UNITS = {
    "439": "CENTRO DE CIENCIAS EXATAS E DA TERRA",
    "440": "CENTRO DE BIOCIENCIAS",
    "441": "CENTRO DE CIENCIAS DA SAUDE",
    "442": "CENTRO DE CIENCIAS HUMANAS, LETRAS E ARTES",
    "443": "CENTRO DE CIENCIAS SOCIAIS APLICADAS",
    "445": "CENTRO DE TECNOLOGIA",
    "1482": "CENTRO DE ENSINO SUPERIOR DO SERIDO",
    "351": "ESCOLA AGRICOLA DE JUNDIAI",
    "284": "ESCOLA DE MUSICA",
    "4885": "ESCOLA DE CIENCIAS E TECNOLOGIA",
    "4890": "FACULDADE DE CIENCIAS DA SAUDE DO TRAIRI - FACISA",
    "5965": "CENTRO DE EDUCACAO",
    "6069": "INSTITUTO METROPOLE DIGITAL",
    "6026": "INSTITUTO DO CEREBRO",
    "7278": "ESCOLA MULTICAMPI DE CIENCIAS MEDICAS",
}

# Lotação → centro, para os casos que a hierarquia não resolve (documentados na
# metodologia: "Medicina Integrada e Cirurgia mapeados à mão para o CCS").
MANUAL_LOTACAO_CENTRO = {
    "427": "441",   # DEPARTAMENTO DE MEDICINA INTEGRADA -> CCS
    "192": "441",   # DEPARTAMENTO DE CIRURGIA -> CCS
    "4651": "443",  # DEPARTAMENTO DE TURISMO -> CCSA
}

# Unidades do complexo hospitalar (EBSERH/HUOL) contam como CCS para os docentes
# do magistério superior que estão lotados lá.
_HOSPITAL_CENTRO = "441"


def _parse_hierarquia(text) -> list[str]:
    if not isinstance(text, str):
        return []
    return [x for x in text.strip(".").split(".") if x]


def _build_parent_map(unidades: pd.DataFrame) -> dict[str, str]:
    """id -> id do pai, montado a partir da coluna `hierarquia`."""
    parent: dict[str, str] = {}
    for _, row in unidades.iterrows():
        ids = _parse_hierarquia(row["hierarquia"])
        for i in range(1, len(ids)):
            parent.setdefault(ids[i], ids[i - 1])
    return parent


def map_lotacao_to_centro(unidades: pd.DataFrame) -> dict[str, str | None]:
    """Mapeia `id_unidade_lotacao` -> `id_centro` (top academic unit).

    Cobre a maioria pelo caminho da hierarquia; os casos que sobram usam os
    overrides manuais acima. O retorno é um dict com valor None quando não há
    centro identificado.
    """
    parent = _build_parent_map(unidades)
    top_ids = set(TOP_ACADEMIC_UNITS)

    def find(uid: str) -> str | None:
        seen: set[str] = set()
        cur = uid
        while cur is not None and cur not in seen:
            seen.add(cur)
            if cur in top_ids:
                return cur
            cur = parent.get(cur)
        return None

    unidades_idx = unidades.set_index("id_unidade")
    result: dict[str, str | None] = {}
    lotacao_ids = set(unidades["id_unidade"]) | set(parent) | set(MANUAL_LOTACAO_CENTRO)
    for uid in lotacao_ids:
        centro = MANUAL_LOTACAO_CENTRO.get(uid)
        if centro is None:
            centro = find(uid)
        if centro is None and uid in unidades_idx.index:
            nome = str(unidades_idx.loc[uid, "nome_unidade"])
            if any(k in nome.upper() for k in ("EBSERH", "HUOL")):
                centro = _HOSPITAL_CENTRO
        result[uid] = centro
    return result


def _build_elegiveis_fallback() -> pd.DataFrame:
    """Reconstrói a lista de docentes a partir dos dados brutos.

    Filtra o magistério superior (2.178) e mapeia a lotação para o centro. A
    elegibilidade definitiva (≥ 1 turma de graduação em 2014–2016, que reduz a
    1.596) é feita pelo Davi no T02; aqui ficam os 2.178 como ponto de partida.
    """
    docentes = raw_io.read_raw("docentes/docentes.csv")
    unidades = raw_io.read_raw("unidades/unidades.csv")

    magisterio = docentes[docentes["categoria"].str.contains(
        "MAGISTERIO SUPERIOR", na=False, regex=False
    )].copy()

    centro_map = map_lotacao_to_centro(unidades)
    magisterio["id_centro"] = magisterio["id_unidade_lotacao"].map(centro_map)

    unidades_nome = unidades.set_index("id_unidade")["nome_unidade"]
    magisterio["centro"] = magisterio["id_centro"].map(
        lambda cid: TOP_ACADEMIC_UNITS.get(cid) if cid in TOP_ACADEMIC_UNITS
        else (unidades_nome.get(cid) if cid is not None else None)
    )

    return magisterio[[
        "id_servidor", "siape", "nome", "id_centro", "centro", "admissao",
    ]].reset_index(drop=True)


def load_elegiveis() -> pd.DataFrame:
    """Retorna a lista de docentes (id_servidor, siape, nome, id_centro, centro).

    Usa `data/processed/elegiveis.parquet` (T02 do Davi) quando disponível;
    caso contrário reconstrói de `docentes.csv` + `unidades.csv`.
    """
    if ELEGIVEIS_PATH.exists():
        return pd.read_parquet(ELEGIVEIS_PATH)

    df = _build_elegiveis_fallback()
    ELEGIVEIS_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(ELEGIVEIS_PATH, index=False)
    return df


def siape_to_id_servidor(docentes: pd.DataFrame) -> dict[str, str]:
    """Mapa `siape` -> `id_servidor` para as junções por siape."""
    return dict(zip(docentes["siape"], docentes["id_servidor"]))


def nome_to_id_servidor(docentes: pd.DataFrame) -> dict[str, str]:
    """Mapa nome normalizado -> `id_servidor`, só para nomes únicos.

    Nomes ambíguos (dois docentes com o mesmo nome normalizado) ficam de fora,
    para respeitar a regra "só nomes únicos" da junção de extensão (T17).
    """
    norm = raw_io.normalize_name(docentes["nome"])
    uniq = norm.value_counts()
    keep = uniq[uniq == 1].index
    out: dict[str, str] = {}
    for n, iid in zip(norm, docentes["id_servidor"]):
        if n in keep:
            out[n] = iid
    return out
