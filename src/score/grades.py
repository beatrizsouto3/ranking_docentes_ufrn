"""Notas anuais E/P/X/A por docente × ano (notas_ano), a partir dos três ETLs.

Regras em docs/metodologia_score.md (seções 1 e 2).
"""
import numpy as np
import pandas as pd

from src.common.config import dimension_totals

METHOD_VERSION = "score-v1"

# Centro com menos valores que isso no ano é comparado com a UFRN inteira
MIN_GROUP_SIZE = 20

RATE_INDICATORS = ["avaliacao", "aprovacao", "trancamento", "reprovacao"]
COUNT_INDICATORS = ["projetos_ensino", "projetos_pesquisa", "bolsistas_ic", "acoes_extensao"]
PRENORMALIZED_INDICATORS = ["producao"]  # já vem 0–100 (P95 do centro/ano) do ETL de Pesquisa

DIMENSION_COLUMNS = {"teaching": "nota_e", "research": "nota_p", "extension": "nota_x"}
DIMENSION_LABELS = {"nota_e": "Ensino", "nota_p": "Pesquisa", "nota_x": "Extensão"}

GRADE_COLUMNS = ["siape", "ano", "nota_e", "nota_p", "nota_x", "nota_a", "peso_preenchido",
                 "incompleto_ano", "versao_metodo"]


def percentile(values, groups):
    """Percentil com empates pela posição média: 100 × (rank médio − 1)/(n − 1); nulo fica nulo e n < 2 dá nulo."""
    grouped = values.groupby(groups)
    rank = grouped.rank(method="average")
    n = grouped.transform("count")
    return (100 * (rank - 1) / (n - 1)).where(n >= 2)


def p95_scale(values, groups):
    """min(100, 100 × valor / P95 do grupo); P95 = 0 usa o máximo; grupo todo zero fica zero (zero observado)."""
    grouped = values.groupby(groups)
    reference = grouped.transform(lambda x: x.quantile(0.95))
    reference = reference.where(reference > 0, grouped.transform("max"))
    scaled = (100 * values / reference.where(reference > 0)).clip(upper=100)
    return scaled.where(reference > 0, values * 0)


def uses_center(indicators, column):
    """Compara no centro × ano se o centro tem ≥ 20 valores no ano; senão (ou sem centro), na UFRN × ano."""
    count_in_center = indicators.groupby(["id_centro", "ano"])[column].transform("count")
    return indicators["id_centro"].notna() & (count_in_center >= MIN_GROUP_SIZE)


def _normalize(values, indicators, method, use_center):
    by_center = method(values, [indicators["id_centro"], indicators["ano"]])
    by_ufrn = method(values, indicators["ano"])
    return by_center.where(use_center, by_ufrn)


def normalize_indicators(indicators, config):
    """Cada indicador em 0–100 com direção positiva (trancamento e reprovação invertidos depois)."""
    normalized = pd.DataFrame(index=indicators.index)
    for name in RATE_INDICATORS + COUNT_INDICATORS:
        values = indicators[name].astype("float64")
        method = percentile if name in RATE_INDICATORS else p95_scale
        normalized[name] = _normalize(values, indicators, method, uses_center(indicators, name))
    for name in PRENORMALIZED_INDICATORS:
        normalized[name] = indicators[name].astype("float64").clip(0, 100)
    for name in config["inverted_indicators"]:
        normalized[name] = 100 - normalized[name]
    return normalized


def structural_absences(indicators, names):
    """Ausência estrutural = indicador nulo para todos os docentes no ano (ex.: projetos de pesquisa em 2019)."""
    return indicators[names].isna().groupby(indicators["ano"]).transform("all")


def year_grades(indicators, config, redistribute_structural=True):
    """Normaliza os indicadores e calcula as notas anuais de cada docente."""
    names = [name for weights in config["dimensions"].values() for name in weights]
    grades = dimension_grades(normalize_indicators(indicators, config), structural_absences(indicators, names),
                              config, redistribute_structural=redistribute_structural)
    return pd.concat([indicators[["siape", "ano"]], grades], axis=1)


def dimension_grades(normalized, structural, config, redistribute_structural=True):
    """Notas por dimensão (pesos globais redistribuídos entre os presentes), nota anual A e incompletude.

    `redistribute_structural=False` desliga a redistribuição da ausência estrutural (hoje, só
    projetos de pesquisa em 2019): o peso dela continua no denominador e o indicador entra como 0,
    em vez de ser repassado aos presentes (21%/14%). Serve à análise de sensibilidade (D07) —
    ausência individual continua redistribuída nos dois modos.
    """
    grades = pd.DataFrame(index=normalized.index)
    filled_weight = pd.Series(0.0, index=normalized.index)
    for dimension, weights in config["dimensions"].items():
        weight = pd.Series(weights, dtype="float64")
        values = normalized[list(weights)]
        present = values.notna()
        structural_mask = structural[list(weights)]
        denominator = present.mul(weight).sum(axis=1)
        if not redistribute_structural:
            denominator = denominator + (structural_mask & ~present).mul(weight).sum(axis=1)
        grade = values.fillna(0).mul(weight).sum(axis=1) / denominator.where(denominator > 0)
        grades[DIMENSION_COLUMNS[dimension]] = grade
        # Ausência estrutural tem o peso redistribuído por regra, então não conta como falta
        filled_weight += (present | structural_mask).mul(weight).sum(axis=1)

    totals = pd.Series({DIMENSION_COLUMNS[d]: total / 100 for d, total in dimension_totals(config).items()})
    dims = grades[list(totals.index)]
    grades["nota_a"] = dims.mul(totals).sum(axis=1).where(dims.notna().all(axis=1))
    grades["peso_preenchido"] = filled_weight
    grades["motivo_ano"] = _year_reasons(dims, filled_weight, config["min_filled_weight"])
    grades["incompleto_ano"] = grades["motivo_ano"].notna()
    grades["versao_metodo"] = METHOD_VERSION
    return grades


def _year_reasons(dims, filled_weight, min_filled_weight):
    reasons = pd.Series([[] for _ in range(len(dims))], index=dims.index)
    for column, label in DIMENSION_LABELS.items():
        missing = dims[column].isna()
        reasons[missing] = reasons[missing].apply(lambda r, label=label: r + [f"sem nota de {label}"])
    low = filled_weight < min_filled_weight
    reasons[low] = [r + [f"peso preenchido {w:g} < {min_filled_weight}"] for r, w in zip(reasons[low], filled_weight[low])]
    joined = reasons.apply(lambda r: ", ".join(r))
    return joined.where(joined != "", None).astype(object)


def contract_grades(grades):
    """Colunas do contrato, com as notas arredondadas só na saída."""
    out = grades[GRADE_COLUMNS].copy()
    rounded = ["nota_e", "nota_p", "nota_x", "nota_a", "peso_preenchido"]
    out[rounded] = out[rounded].astype("float64").round(2)
    out["ano"] = out["ano"].astype("int64")
    return out.reset_index(drop=True)


def merge_indicators(eligible, teaching, research, extension, years):
    """Uma linha por elegível × ano com os três ETLs; quem falta num ETL fica com indicadores nulos."""
    base = eligible[["siape", "id_centro"]].astype({"siape": str}).merge(
        pd.DataFrame({"ano": np.array(years, dtype="int64")}), how="cross"
    )
    for df in (teaching, research, extension):
        df = df.astype({"siape": str, "ano": "int64"})
        if df.duplicated(["siape", "ano"]).any():
            raise ValueError("ETL com mais de uma linha por (siape, ano)")
        base = base.merge(df, on=["siape", "ano"], how="left", validate="one_to_one")
    return base
