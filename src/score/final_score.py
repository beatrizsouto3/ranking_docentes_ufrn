"""Score final: 0,50 × Destaque no perfil + 0,30 × Evolução + 0,20 × Consistência.

Regras em docs/metodologia_score.md (seções 4 e 5).
"""
import numpy as np
import pandas as pd

from src.score.grades import METHOD_VERSION, percentile

SCORE_COLUMNS = ["siape", "periodo_inicio", "periodo_fim", "perfil", "media_a", "inclinacao_a", "destaque",
                 "evolucao", "consistencia", "score", "posicao", "incompleto", "motivo_incompleto",
                 "versao_metodo"]


def ranked_siapes(grades, years):
    """Entra no ranking quem tem os três anos completos (o que também garante anos consecutivos)."""
    complete = grades[~grades["incompleto_ano"]]
    n_years = complete.groupby("siape")["ano"].nunique()
    return set(n_years[n_years == len(years)].index)


def slope(years, values):
    """Inclinação da reta de mínimos quadrados (pontos por ano)."""
    x = np.asarray(years, dtype="float64")
    y = np.asarray(values, dtype="float64")
    return float(((x - x.mean()) * (y - y.mean())).sum() / ((x - x.mean()) ** 2).sum())


def consistency(values):
    """C = 100 × (1 − desvio-padrão populacional / 50), limitado a 0–100."""
    return float(np.clip(100 * (1 - np.std(values, ddof=0) / 50), 0, 100))


def dense_position(scores):
    """Ranking denso pelo score sem arredondamento: empates dividem a posição e a próxima segue sem pular."""
    return scores.rank(method="dense", ascending=False).astype("Int64")


def _incomplete_reasons(grades, ranked, assignment):
    """Motivo por docente fora do ranking: os anos incompletos e, se for o caso, a falta de perfil."""
    years = grades[grades["incompleto_ano"]].sort_values("ano")
    by_year = (years["ano"].astype(str) + ": " + years["motivo_ano"]).groupby(years["siape"]).agg("; ".join)
    reasons = {}
    for siape in grades["siape"].unique():
        if siape in ranked:
            continue
        parts = [by_year[siape]] if siape in by_year.index else []
        if siape not in assignment.index:
            parts.append("sem perfil (falta média de alguma dimensão no período)")
        reasons[siape] = "; ".join(parts)
    return pd.Series(reasons, dtype=object)


def build_scores(grades, assignment, ranked, config, years):
    """Uma linha por docente; D/V/C, score e posição só para quem entra no ranking."""
    in_ranking = grades[grades["siape"].isin(ranked)].sort_values(["siape", "ano"])
    by_teacher = in_ranking.groupby("siape")
    df = pd.DataFrame({
        "media_a": by_teacher["nota_a"].mean(),
        "inclinacao_a": by_teacher.apply(lambda g: slope(g["ano"], g["nota_a"]), include_groups=False),
        "consistencia": by_teacher["nota_a"].apply(consistency),
    })
    df = df.join(assignment)
    df["destaque"] = percentile(df["media_a"], df["perfil"])
    df["evolucao"] = percentile(df["inclinacao_a"], df["perfil"])
    weights = pd.Series(config["final_score"], dtype="float64") / 100
    df["score"] = (weights["highlight"] * df["destaque"] + weights["evolution"] * df["evolucao"]
                   + weights["consistency"] * df["consistencia"])
    df["posicao"] = dense_position(df["score"])

    all_teachers = pd.Index(grades["siape"].unique(), name="siape")
    out = df.reindex(all_teachers)
    out["perfil"] = assignment.reindex(all_teachers)
    out["motivo_incompleto"] = _incomplete_reasons(grades, ranked, assignment).reindex(all_teachers).astype(object)
    out["incompleto"] = ~out.index.isin(ranked)
    out["posicao"] = out["posicao"].astype("Int64")
    out["periodo_inicio"] = years[0]
    out["periodo_fim"] = years[-1]
    out["versao_metodo"] = METHOD_VERSION
    return out.reset_index()


def contract_scores(scores):
    """Colunas do contrato, arredondadas para exibir (a posição já saiu do score sem arredondamento)."""
    out = scores[SCORE_COLUMNS].copy()
    rounded = ["media_a", "inclinacao_a", "destaque", "evolucao", "consistencia", "score"]
    out[rounded] = out[rounded].astype("float64").round(2)
    out[["periodo_inicio", "periodo_fim"]] = out[["periodo_inicio", "periodo_fim"]].astype("int64")
    return out.sort_values(["posicao", "siape"], na_position="last").reset_index(drop=True)
