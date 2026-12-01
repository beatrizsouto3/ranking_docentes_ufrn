"""Inventário de Pesquisa e Extensão — trilha do Alan (A01).

Mede esquema, anos reais, nulos, duplicatas, extremos e chaves das fontes de
Pesquisa/Extensão, e confirma as premissas do contrato:

- produção `indicadores-pesquisa-2017/18/19` liga por `siape` (sem ponte);
- projetos têm coordenador confiável só em 2017–2018 (2019 fica nulo);
- bolsistas usam `id_orientador` no espaço `id_docente` (precisam da ponte);
- extensão liga o coordenador por nome normalizado (só nomes únicos).

Uso: `.venv\\Scripts\\python src/inventario.py`  (imprime e grava evidência).
"""
from __future__ import annotations

import json

import pandas as pd

from config import load_config
from docentes import PERIOD_YEARS
from raw_io import ROOT, read_raw, read_raw_tolerant, to_number

PROCESSED = ROOT / "data" / "processed"

MANIFEST_PATH = ROOT / "data" / "raw" / "registro_coleta.csv"


def _manifest() -> pd.DataFrame:
    """Lê o manifesto de coleta (registro_coleta.csv) como texto."""
    if not MANIFEST_PATH.exists():
        return pd.DataFrame()
    return pd.read_csv(MANIFEST_PATH, dtype=str, encoding="utf-8-sig")


def origem_de(arquivo: str) -> dict:
    """Origem de um arquivo (portal atual x cópia antiga do Wayback) e data do download.

    A coluna `url_wayback` do manifesto guarda a URL da captura: quando aponta
    para `web.archive.org` é uma cópia antiga; quando aponta para `dados.ufrn.br`
    é o portal atual. A última linha de cada arquivo é o download mais recente
    (o arquivo efetivamente em uso).
    """
    df = _manifest()
    name = arquivo.split("/")[-1]
    if df.empty or "arquivo" not in df.columns:
        return {"origem": None, "data_download": None}
    rows = df[df["arquivo"] == name]
    if rows.empty:
        return {"origem": None, "data_download": None}
    row = rows.iloc[-1]
    url = str(row.get("url_wayback", "") or "")
    if "web.archive.org" in url:
        origem = "wayback"
    elif "dados.ufrn.br" in url:
        origem = "portal"
    else:
        origem = None
    return {"origem": origem, "data_download": row.get("data_download", None)}


def _frame(rel: str, n_linhas: int, n_cols: int, colunas: list[str], **extra) -> dict:
    origem = origem_de(rel)
    return {"arquivo": rel, "n_linhas": n_linhas, "n_colunas": n_cols,
            "colunas": colunas, "origem": origem["origem"],
            "data_download": origem["data_download"], **extra}


def _produção() -> list[dict]:
    out = []
    points = load_config()["production_points"]
    for ano in PERIOD_YEARS:
        rel = f"indicadores_pesquisa/indicadores-pesquisa-{ano}.csv"
        df = read_raw(rel)
        dup = df["siape"].duplicated().sum()
        nulls = int(df["siape"].isna().sum())
        # Pontuação bruta (soma quantidade × pontos) para detectar valores
        # extremos antes de qualquer normalização/limite a 100 (A01/A02).
        raw = pd.Series(0.0, index=df.index)
        for col in [c for c in points if c in df.columns]:
            raw = raw + to_number(df[col]).fillna(0) * points[col]
        out.append(_frame(
            rel, len(df), df.shape[1], list(df.columns),
            ano_unico=sorted(df["ano"].dropna().unique()),
            siape_unicos=int(df["siape"].nunique()), siape_duplicados=int(dup),
            siape_nulos=nulls,
            extremos={
                "pontos_max": float(raw.max()) if len(raw) else None,
                "pontos_p95": float(raw.quantile(0.95)) if len(raw) else None,
            },
        ))
    return out


def _projetos() -> list[dict]:
    df, bad = read_raw_tolerant("projetos_pesquisa/projetos-de-pesquisa.csv")
    anos = sorted(df["ano"].dropna().unique())
    return [_frame(
        "projetos_pesquisa/projetos-de-pesquisa.csv", len(df), df.shape[1],
        list(df.columns), linhas_malformadas=int(len(bad)),
        anos=anos, id_coordenador_nulos=int(df["id_coordenador"].isna().sum()),
    )]


def _bolsistas() -> list[dict]:
    df = read_raw("bolsistas_ic/bolsistas-iniciacao-cientificia.csv")
    anos = sorted(df["ano"].dropna().unique())
    return [_frame(
        "bolsistas_ic/bolsistas-iniciacao-cientificia.csv", len(df), df.shape[1],
        list(df.columns), anos=anos,
        id_orientador_nulos=int(df["id_orientador"].isna().sum()),
    )]


def _extensao() -> list[dict]:
    df = read_raw("extensao/atividades-extensao.csv")
    dup = int(df["id_atividade"].duplicated().sum())
    anos = sorted(df["ano_projeto"].dropna().unique())
    return [_frame(
        "extensao/atividades-extensao.csv", len(df), df.shape[1], list(df.columns),
        anos=anos, id_atividade_unicos=int(df["id_atividade"].nunique()),
        id_atividade_duplicados=dup, coordenador_nulos=int(df["coordenador"].isna().sum()),
    )]


def _identificadores() -> dict:
    """Análise do espaço de identificadores (para validar a decisão da ponte)."""
    docentes = read_raw("docentes/docentes.csv")
    avaliacao = read_raw("avaliacao/avaliacaodocencia.csv")
    bolsistas = read_raw("bolsistas_ic/bolsistas-iniciacao-cientificia.csv")
    proj, _ = read_raw_tolerant("projetos_pesquisa/projetos-de-pesquisa.csv")

    siape = set(docentes["siape"].dropna())
    id_servidor = set(docentes["id_servidor"].dropna())
    id_docente = set(avaliacao["id_docente"].dropna())
    id_orientador = set(bolsistas["id_orientador"].dropna())
    id_coordenador = set(proj["id_coordenador"].dropna())

    def frac(a, b):
        return f"{len(a & b)}/{len(a)} ({len(a & b) / len(a):.0%})" if a else "0/0"

    return {
        "id_orientador_x_siape": frac(id_orientador, siape),
        "id_orientador_x_id_servidor": frac(id_orientador, id_servidor),
        "id_orientador_x_id_docente": frac(id_orientador, id_docente),
        "id_coordenador_x_siape": frac(id_coordenador, siape),
        "id_coordenador_x_id_servidor": frac(id_coordenador, id_servidor),
        "id_coordenador_x_id_docente": frac(id_coordenador, id_docente),
    }


def run() -> dict:
    """Executa o inventário e devolve o dicionário-resumo."""
    inv = {
        "recorte": list(PERIOD_YEARS),
        "produção": _produção(),
        "projetos": _projetos(),
        "bolsistas": _bolsistas(),
        "extensao": _extensao(),
        "identificadores": _identificadores(),
    }
    PROCESSED.mkdir(parents=True, exist_ok=True)
    with open(PROCESSED / "inventario_alan.json", "w", encoding="utf-8") as fh:
        json.dump(inv, fh, ensure_ascii=False, indent=2)
    return inv


def _imprimir(inv: dict) -> None:
    print("== A01 — Inventário de Pesquisa/Extensão ==")
    print(f"recorte: {inv['recorte']}\n")
    for grupo in ("produção", "projetos", "bolsistas", "extensao"):
        print(f"[ {grupo} ]")
        for f in inv[grupo]:
            print(f"  {f['arquivo']}: {f['n_linhas']} linhas, {f['n_colunas']} colunas")
            for k, v in f.items():
                if k not in ("arquivo", "n_linhas", "n_colunas", "colunas"):
                    print(f"    {k}: {v}")
    print("\n[ identificadores ]")
    for k, v in inv["identificadores"].items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    _imprimir(run())
