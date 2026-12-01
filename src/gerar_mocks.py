"""Gera dados de teste (mocks) para a interface Streamlit (T19/T20).

Os mocks oficiais são do Davi (T03). Este script gera só os mocks de `scores` e
`ensino_ano` — as duas tabelas que o Alan não produz — para destravar as telas
enquanto os ETLs reais (T06/T12) não chegam. Ficam em `data/processed/mock/`.

Uso: `.venv\\Scripts\\python -m src.gerar_mocks`
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .docentes import PERIOD_YEARS, load_elegiveis
from .interface_data import MOCK

PERFIS = ["Ensino", "Pesquisa", "Equilibrado", "Extensao"]


def gerar_scores(docentes: pd.DataFrame, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    n = len(docentes)

    df = pd.DataFrame({
        "id_servidor": docentes["id_servidor"],
        "perfil": rng.choice(PERFIS, size=n),
        "destaque": rng.uniform(40, 100, size=n).round(2),
        "evolucao": rng.uniform(40, 100, size=n).round(2),
        "consistencia": rng.uniform(40, 100, size=n).round(2),
    })
    df["score"] = (
        0.50 * df["destaque"] + 0.30 * df["evolucao"] + 0.20 * df["consistencia"]
    ).round(2)

    incompleto = rng.random(n) < 0.10
    df["incompleto"] = incompleto
    df["motivo_incompleto"] = np.where(incompleto, "Indicador ausente (mock)", pd.NA)

    return df[
        ["id_servidor", "perfil", "destaque", "evolucao", "consistencia",
         "score", "incompleto", "motivo_incompleto"]
    ]


def gerar_ensino(docentes: pd.DataFrame, seed: int = 43) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows: list[dict] = []
    for _, d in docentes.iterrows():
        for ano in PERIOD_YEARS:
            rows.append({
                "id_servidor": d["id_servidor"],
                "ano": int(ano),
                "avaliacao": round(float(rng.uniform(7, 10)), 2),
                "aprovacao": round(float(rng.uniform(60, 100)), 2),
                "trancamento": round(float(rng.uniform(0, 15)), 2),
                "reprovacao": round(float(rng.uniform(0, 20)), 2),
                "projetos_ensino": int(rng.integers(0, 3)),
                "n_turmas_validas": int(rng.integers(2, 8)),
                "n_respondentes": int(rng.integers(10, 120)),
            })
    return pd.DataFrame(rows)


def run() -> None:
    MOCK.mkdir(parents=True, exist_ok=True)
    docentes = load_elegiveis()
    scores = gerar_scores(docentes)
    ensino = gerar_ensino(docentes)
    scores.to_parquet(MOCK / "scores.parquet", index=False)
    ensino.to_parquet(MOCK / "ensino_ano.parquet", index=False)
    print(f"Mocks gravados em {MOCK}: scores ({len(scores)}), ensino_ano ({len(ensino)})")


if __name__ == "__main__":
    run()
