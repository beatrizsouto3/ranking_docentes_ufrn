"""Análise de sensibilidade e validação do score (D07).

Gera em `data/processed/curadoria/`:
  - `correlacao_indicadores.csv`      — correlação de Pearson e de Spearman entre os nove
                                        indicadores (valores brutos por siape × ano).
  - `sensibilidade_pesos.csv`         — estabilidade do ranking e do top 10 sob os pesos finais
                                        (Destaque/Evolução/Consistência) 50/30/20, 40/40/20 e 60/20/20.
  - `sensibilidade_redistribuicao.csv` — efeito de 2019 com vs sem a redistribuição do peso de
                                        projetos de pesquisa sobre Evolução, Consistência, perfis e top 10.

Uso: python -m src.score.sensitivity
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.common.config import load_config
from src.common.raw_io import PERIOD_YEARS, ROOT
from src.population.eligible import OUTPUT as ELIGIBLE_PATH
from src.score.final_score import build_scores, contract_scores, ranked_siapes
from src.score.grades import contract_grades, merge_indicators, year_grades
from src.score.profiles import build_profiles

PROCESSED = ROOT / "data" / "processed"
OUTPUT_DIR = PROCESSED / "curadoria"

INDICATORS = ["avaliacao", "aprovacao", "trancamento", "reprovacao", "projetos_ensino",
              "producao", "projetos_pesquisa", "bolsistas_ic", "acoes_extensao"]

# Pesos finais (Destaque, Evolução, Consistência) testados — plano 01/12.
FINAL_WEIGHTS = {
    "50/30/20": {"highlight": 50, "evolution": 30, "consistency": 20},
    "40/40/20": {"highlight": 40, "evolution": 40, "consistency": 20},
    "60/20/20": {"highlight": 60, "evolution": 20, "consistency": 20},
}


def load_inputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    eligible = pd.read_parquet(ELIGIBLE_PATH)
    teaching = pd.read_parquet(PROCESSED / "ensino_ano.parquet")
    research = pd.read_parquet(PROCESSED / "pesquisa_ano.parquet")
    extension = pd.read_parquet(PROCESSED / "extensao_ano.parquet")
    return eligible, teaching, research, extension


def _config_with(final_weights: dict) -> dict:
    config = load_config()
    config["final_score"] = dict(final_weights)
    return config


def run_full(eligible, teaching, research, extension, config, redistribute_structural=True):
    """Executa notas → perfis → score e devolve as três tabelas do contrato + diagnóstico do k."""
    indicators = merge_indicators(eligible, teaching, research, extension, PERIOD_YEARS)
    grades = year_grades(indicators, config, redistribute_structural=redistribute_structural)
    ranked = ranked_siapes(grades, PERIOD_YEARS)
    profiles, assignment, k_metrics = build_profiles(grades, ranked)
    scores = build_scores(grades, assignment, ranked, config, PERIOD_YEARS)
    return contract_scores(scores), profiles, contract_grades(grades), k_metrics


def _top10(scores: pd.DataFrame) -> list[str]:
    ranked = scores[~scores["incompleto"]].sort_values(["score", "siape"], ascending=[False, True])
    return ranked.head(10)["siape"].tolist()


def _rank_overlap(a: list[str], b: list[str]) -> int:
    return len(set(a) & set(b))


def correlacoes(eligible, teaching, research, extension) -> pd.DataFrame:
    """Correlação de Pearson e de Spearman entre os nove indicadores (brutos, por siape × ano)."""
    base = eligible[["siape"]].astype({"siape": str}).merge(
        pd.DataFrame({"ano": np.array(PERIOD_YEARS, dtype="int64")}), how="cross"
    )
    for df in (teaching, research, extension):
        base = base.merge(df[["siape", "ano", *[c for c in INDICATORS if c in df.columns]]],
                          on=["siape", "ano"], how="left")
    values = base[INDICATORS].astype("float64")
    pearson = values.corr(method="pearson")
    spearman = values.corr(method="spearman")
    out = pd.concat({"pearson": pearson, "spearman": spearman}, names=["metodo"])
    return out.round(4).reset_index()


def sensibilidade_pesos(eligible, teaching, research, extension) -> pd.DataFrame:
    """Compara o ranking entre os três conjuntos de pesos finais: top 10, Spearman do ranking e score."""
    variants = {}
    for label, weights in FINAL_WEIGHTS.items():
        scores, _, _, _ = run_full(eligible, teaching, research, extension, _config_with(weights))
        variants[label] = scores

    base = variants["50/30/20"]
    rows = []
    for label, scores in variants.items():
        if label == "50/30/20":
            continue
        base_top, other_top = _top10(base), _top10(scores)
        ranked = base[~base["incompleto"]].set_index("siape")["score"]
        other = scores[~scores["incompleto"]].set_index("siape")["score"]
        common = ranked.index.intersection(other.index)
        rho = ranked.loc[common].corr(other.loc[common], method="spearman")
        mudancas = int((scores.set_index("siape")["perfil"].sort_index()
                        != base.set_index("siape")["perfil"].sort_index()).sum())
        rows.append({
            "pesos": label,
            "top10_em_comum": _rank_overlap(base_top, other_top),
            "spearman_ranking": round(float(rho), 4),
            "score_medio": round(float(other.mean()), 2),
            "mudancas_de_perfil": mudancas,
        })

    # Também registra o próprio baseline (top 10 de referência)
    baseline = pd.DataFrame([{
        "pesos": "50/30/20 (base)",
        "top10_em_comum": 10,
        "spearman_ranking": 1.0,
        "score_medio": round(float(base[~base["incompleto"]]["score"].mean()), 2),
        "mudancas_de_perfil": 0,
    }])
    return pd.concat([baseline, pd.DataFrame(rows)], ignore_index=True)


def sensibilidade_redistribuicao(eligible, teaching, research, extension) -> pd.DataFrame:
    """Efeito de 2019 com vs sem a redistribuição do peso de projetos sobre o score e seus componentes."""
    config = load_config()
    scores_com, _, notas_com, _ = run_full(eligible, teaching, research, extension, config,
                                           redistribute_structural=True)
    scores_sem, _, notas_sem, _ = run_full(eligible, teaching, research, extension, config,
                                           redistribute_structural=False)

    ranked = scores_com[~scores_com["incompleto"]].set_index("siape")
    ranked_sem = scores_sem[~scores_sem["incompleto"]].set_index("siape")
    common = ranked.index.intersection(ranked_sem.index)

    mudaram_perfil = int((scores_sem.set_index("siape")["perfil"].sort_index()
                          != scores_com.set_index("siape")["perfil"].sort_index()).sum())
    top_com, top_sem = _top10(scores_com), _top10(scores_sem)

    nota_p_2019_com = notas_com[notas_com["ano"] == 2019]["nota_p"]
    nota_p_2019_sem = notas_sem[notas_sem["ano"] == 2019]["nota_p"]

    rows = [{
        "metrica": "docentes_com_perfil_diferente",
        "valor": mudaram_perfil,
        "detalhe": "entre os 1555 elegíveis",
    }, {
        "metrica": "top10_em_comum",
        "valor": _rank_overlap(top_com, top_sem),
        "detalhe": "com vs sem redistribuição",
    }, {
        "metrica": "spearman_evolucao",
        "valor": round(float(ranked["evolucao"].loc[common].corr(ranked_sem["evolucao"].loc[common], method="spearman")), 4),
        "detalhe": "Evolução com vs sem redistribuição",
    }, {
        "metrica": "spearman_consistencia",
        "valor": round(float(ranked["consistencia"].loc[common].corr(ranked_sem["consistencia"].loc[common], method="spearman")), 4),
        "detalhe": "Consistência com vs sem redistribuição",
    }, {
        "metrica": "nota_p_2019_media_com",
        "valor": round(float(nota_p_2019_com.mean()), 2),
        "detalhe": "média de P em 2019 com redistribuição",
    }, {
        "metrica": "nota_p_2019_media_sem",
        "valor": round(float(nota_p_2019_sem.mean()), 2),
        "detalhe": "média de P em 2019 sem redistribuição",
    }]
    return pd.DataFrame(rows)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    eligible, teaching, research, extension = load_inputs()

    corr = correlacoes(eligible, teaching, research, extension)
    corr.to_csv(OUTPUT_DIR / "correlacao_indicadores.csv", index=False)
    print("correlações (Pearson + Spearman) escritas em", OUTPUT_DIR / "correlacao_indicadores.csv")

    pesos = sensibilidade_pesos(eligible, teaching, research, extension)
    pesos.to_csv(OUTPUT_DIR / "sensibilidade_pesos.csv", index=False)
    print(pesos.to_string(index=False))

    redist = sensibilidade_redistribuicao(eligible, teaching, research, extension)
    redist.to_csv(OUTPUT_DIR / "sensibilidade_redistribuicao.csv", index=False)
    print("\n" + redist.to_string(index=False))


if __name__ == "__main__":
    main()
