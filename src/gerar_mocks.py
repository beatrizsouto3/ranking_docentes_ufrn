"""Gera mocks para a interface Streamlit (A06/A07).

Os mocks oficiais são do Davi (D03). Enquanto `scores` e `ensino_ano` reais não
chegam, este script gera versões sintéticas — com exatamente o mesmo esquema do
contrato — para destravar as telas. Ficam em `data/processed/mock/` e a
interface deixa claro que são dados de teste.

Uso: `.venv\\Scripts\\python src/gerar_mocks.py`
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from docentes import PERIOD_YEARS, load_elegiveis

MOCK = Path(__file__).resolve().parents[1] / "data" / "processed" / "mock"

PERFIS = ["Ensino", "Pesquisa", "Equilibrado", "Extensao"]
VERSAO_METODO = "mock-v0"


def gerar_scores(docentes: pd.DataFrame, seed: int = 42) -> pd.DataFrame:
    """Scores sintéticos no esquema do contrato (1 linha por siape)."""
    rng = np.random.default_rng(seed)
    n = len(docentes)

    df = pd.DataFrame({
        "siape": docentes["siape"].tolist(),
        "periodo_inicio": PERIOD_YEARS[0],
        "periodo_fim": PERIOD_YEARS[-1],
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
    df["motivo_incompleto"] = np.where(incompleto, "Indicador ausente (mock)", None)
    df["versao_metodo"] = VERSAO_METODO

    return df[
        ["siape", "periodo_inicio", "periodo_fim", "perfil", "destaque", "evolucao",
         "consistencia", "score", "incompleto", "motivo_incompleto", "versao_metodo"]
    ]


def gerar_ensino(docentes: pd.DataFrame, seed: int = 43) -> pd.DataFrame:
    """Ensino sintético no esquema do contrato (1 linha por siape × ano)."""
    rng = np.random.default_rng(seed)
    rows: list[dict] = []
    for _, d in docentes.iterrows():
        for ano in PERIOD_YEARS:
            rows.append({
                "siape": d["siape"],
                "ano": int(ano),
                "avaliacao": round(float(rng.uniform(7, 10)), 2),
                "aprovacao": round(float(rng.uniform(0.6, 1.0)), 4),
                "trancamento": round(float(rng.uniform(0.0, 0.2)), 4),
                "reprovacao": round(float(rng.uniform(0.0, 0.2)), 4),
                "projetos_ensino": int(rng.integers(0, 3)),
                "n_turmas_validas": int(rng.integers(2, 9)),
                "n_respondentes": int(rng.integers(10, 120)),
                "motivo_ausencia_ensino": None,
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
