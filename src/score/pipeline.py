"""Gera notas_ano, perfis e scores a partir dos três ETLs e dos elegíveis.

Uso: python -m src.score.pipeline [--input-dir DIR] [--output-dir DIR]
  --input-dir   onde estão ensino_ano, pesquisa_ano e extensao_ano (padrão: data/processed)
  --output-dir  onde gravar as saídas (padrão: o mesmo do --input-dir)
Os elegíveis vêm sempre de data/processed/elegiveis.parquet.
"""
import argparse
from pathlib import Path

import pandas as pd

from src.common.config import load_config
from src.common.raw_io import PERIOD_YEARS, ROOT
from src.population.eligible import OUTPUT as ELIGIBLE_PATH
from src.score.final_score import build_scores, contract_scores, ranked_siapes
from src.score.grades import contract_grades, merge_indicators, year_grades
from src.score.profiles import build_profiles

PROCESSED = ROOT / "data" / "processed"
INPUTS = ["ensino_ano", "pesquisa_ano", "extensao_ano"]


def run(eligible, teaching, research, extension, config, years=PERIOD_YEARS):
    """Executa a cadeia notas → perfis → score e devolve as três tabelas do contrato e o diagnóstico do k."""
    indicators = merge_indicators(eligible, teaching, research, extension, years)
    grades = year_grades(indicators, config)
    ranked = ranked_siapes(grades, years)
    profiles, assignment, k_metrics = build_profiles(grades, ranked)
    scores = build_scores(grades, assignment, ranked, config, years)
    return {
        "notas_ano": contract_grades(grades),
        "perfis": profiles,
        "scores": contract_scores(scores),
    }, k_metrics


def _read_inputs(input_dir):
    missing = [name for name in INPUTS if not (input_dir / f"{name}.parquet").exists()]
    if missing:
        raise SystemExit(f"Faltam em {input_dir}: {', '.join(missing)}. "
                         "Para testar com dados sintéticos: --input-dir data/processed/mock --output-dir <outra pasta>")
    return [pd.read_parquet(input_dir / f"{name}.parquet") for name in INPUTS]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input-dir", type=Path, default=PROCESSED)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    output_dir = args.output_dir or args.input_dir

    outputs, k_metrics = run(pd.read_parquet(ELIGIBLE_PATH), *_read_inputs(args.input_dir), load_config())
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, df in outputs.items():
        df.to_parquet(output_dir / f"{name}.parquet", index=False)
        print(f"{name}: {len(df)} linhas")
    (output_dir / "curadoria").mkdir(exist_ok=True)
    k_metrics.round(4).to_csv(output_dir / "curadoria" / "kmeans_escolha_k.csv", index=False)

    scores = outputs["scores"]
    print(k_metrics.round(4).to_string(index=False))
    print(outputs["perfis"].to_string(index=False))
    print(f"no ranking: {(~scores['incompleto']).sum()} de {len(scores)}; incompletos: {scores['incompleto'].sum()}")


if __name__ == "__main__":
    main()
