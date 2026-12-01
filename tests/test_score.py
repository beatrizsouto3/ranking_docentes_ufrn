import numpy as np
import pandas as pd
import pytest

from src.common.config import load_config
from src.common.raw_io import PERIOD_YEARS
from src.contract import mock
from src.score import final_score, grades, pipeline, profiles

CONFIG = load_config()
INDICATORS = [name for weights in CONFIG["dimensions"].values() for name in weights]


def _normalized(**values):
    return pd.DataFrame([{name: values.get(name, np.nan) for name in INDICATORS}])


def _no_structural(df):
    return pd.DataFrame(False, index=df.index, columns=INDICATORS)


# Exemplos 1 e 2 de docs/metodologia_score.md (seção 1)
def test_percentile_uses_average_rank_for_ties():
    values = pd.Series([9.0, 9.5, 9.5, 10.0, np.nan])
    result = grades.percentile(values, pd.Series(["g"] * 5))
    assert result.tolist()[:4] == [0, 50, 50, 100]
    assert np.isnan(result.iloc[4])


def test_p95_scale_keeps_zero_as_zero_and_caps_at_100():
    values = pd.Series([0.0, 0.0, 1.0, 2.0, 5.0])  # P95 = 4,4
    result = grades.p95_scale(values, pd.Series(["g"] * 5))
    assert result.round(2).tolist() == [0, 0, 22.73, 45.45, 100]


def test_p95_scale_all_zero_group_stays_zero():
    result = grades.p95_scale(pd.Series([0.0, 0.0, np.nan]), pd.Series(["g"] * 3))
    assert result.tolist()[:2] == [0, 0] and np.isnan(result.iloc[2])


def test_small_center_is_compared_with_whole_ufrn():
    # Centro A tem 20 docentes (usa o próprio centro); B tem 2 e cai na UFRN inteira
    df = pd.DataFrame({
        "id_centro": ["A"] * 20 + ["B"] * 2,
        "ano": 2017,
        "avaliacao": list(np.linspace(5, 9, 20)) + [10.0, 9.9],
    })
    use_center = grades.uses_center(df, "avaliacao")
    assert use_center[:20].all() and not use_center[20:].any()
    by_ufrn = grades.percentile(df["avaliacao"], df["ano"])
    assert by_ufrn.iloc[20] == 100  # melhor da UFRN, não só o melhor de um grupo de 2


def test_inverted_indicators_after_normalization():
    df = pd.DataFrame({"id_centro": [None] * 3, "ano": 2017, **{name: np.nan for name in INDICATORS}})
    df["trancamento"] = [0.0, 0.05, 0.10]
    normalized = grades.normalize_indicators(df, CONFIG)
    assert normalized["trancamento"].tolist() == [100, 50, 0]


# Exemplos 3 a 5 (seção 2)
def test_year_grade_complete_example():
    normalized = _normalized(avaliacao=80, aprovacao=60, trancamento=90, reprovacao=70, projetos_ensino=0,
                             producao=40, projetos_pesquisa=50, bolsistas_ic=20, acoes_extensao=30)
    row = grades.dimension_grades(normalized, _no_structural(normalized), CONFIG).iloc[0]
    assert row["nota_e"] == pytest.approx(68)
    assert row["nota_p"] == pytest.approx(1300 / 35)
    assert row["nota_x"] == pytest.approx(30)
    assert row["nota_a"] == pytest.approx(51.5)
    assert row["peso_preenchido"] == 100 and not row["incompleto_ano"]


def test_2019_projects_weight_goes_to_production_and_fellows():
    normalized = _normalized(avaliacao=80, aprovacao=60, trancamento=90, reprovacao=70, projetos_ensino=0,
                             producao=40, bolsistas_ic=20, acoes_extensao=30)
    structural = _no_structural(normalized)
    structural["projetos_pesquisa"] = True
    row = grades.dimension_grades(normalized, structural, CONFIG).iloc[0]
    assert row["nota_p"] == pytest.approx(0.21 / 0.35 * 40 + 0.14 / 0.35 * 20)  # pesos efetivos 21% e 14%
    assert row["nota_a"] == pytest.approx(49.7)
    assert row["peso_preenchido"] == 100 and not row["incompleto_ano"]


def test_individual_absence_lowers_filled_weight_and_marks_incomplete():
    normalized = _normalized(aprovacao=60, trancamento=90, reprovacao=70, projetos_ensino=0,
                             projetos_pesquisa=50, bolsistas_ic=20, acoes_extensao=30)
    row = grades.dimension_grades(normalized, _no_structural(normalized), CONFIG).iloc[0]
    assert row["peso_preenchido"] == 60
    assert row["nota_e"] == pytest.approx((10 * 60 + 5 * 90 + 5 * 70) / 25)
    assert row["incompleto_ano"] and "peso preenchido 60 < 75" in row["motivo_ano"]


def test_missing_dimension_leaves_annual_grade_null():
    normalized = _normalized(avaliacao=80, aprovacao=60, trancamento=90, reprovacao=70, projetos_ensino=0,
                             producao=40, projetos_pesquisa=50, bolsistas_ic=20)
    row = grades.dimension_grades(normalized, _no_structural(normalized), CONFIG).iloc[0]
    assert row["peso_preenchido"] == 85
    assert np.isnan(row["nota_a"]) and row["motivo_ano"] == "sem nota de Extensão"


def test_structural_absence_is_detected_from_data():
    df = pd.DataFrame({"ano": [2018, 2018, 2019, 2019], "projetos_pesquisa": [1, np.nan, np.nan, np.nan]})
    assert grades.structural_absences(df, ["projetos_pesquisa"])["projetos_pesquisa"].tolist() == [
        False, False, True, True]


# Exemplo 6 (seção 4)
def test_evolution_and_consistency_example():
    assert final_score.slope([2017, 2018, 2019], [50, 56, 59]) == pytest.approx(4.5)
    assert final_score.consistency([50, 56, 59]) == pytest.approx(100 * (1 - np.sqrt(14) / 50))
    assert final_score.consistency([0, 100, 0]) == pytest.approx(100 * (1 - np.sqrt(20000 / 9) / 50))


def test_dense_position_shares_ties():
    positions = final_score.dense_position(pd.Series([80.0, 90.0, 80.0, 70.0]))
    assert positions.tolist() == [2, 1, 2, 3]


def test_profile_labels():
    overall = pd.Series({"nota_e": 0.5, "nota_p": 0.3, "nota_x": 0.2})
    centroids = pd.DataFrame([[0.74, 0.26, 0.0], [0.5, 0.3, 0.2], [0.3, 0.43, 0.27]], columns=profiles.SHARE_COLUMNS)
    assert profiles.label_profiles(centroids, overall).tolist() == ["Ensino", "Distribuído", "Pesquisa e Extensão"]
    # Rótulo repetido ganha as dimensões bem abaixo da média
    centroids.loc[1] = [0.62, 0.18, 0.2]
    assert profiles.label_profiles(centroids, overall).tolist() == [
        "Ensino, pouca Extensão", "Ensino, pouca Pesquisa", "Pesquisa e Extensão"]


@pytest.fixture(scope="module")
def outputs():
    eligible = pd.DataFrame({"siape": [str(1000000 + i) for i in range(400)]})
    eligible["id_centro"] = np.where(np.arange(400) < 300, "C1", None)
    mocks = mock.build_mocks(eligible, CONFIG)
    return pipeline.run(eligible, mocks["ensino_ano"], mocks["pesquisa_ano"], mocks["extensao_ano"], CONFIG)


def test_outputs_follow_contract(outputs):
    tables, _ = outputs
    for name in ("notas_ano", "perfis", "scores"):
        assert list(tables[name].columns) == mock.CONTRACT[name]
    assert len(tables["notas_ano"]) == 400 * len(PERIOD_YEARS)
    assert tables["scores"]["siape"].is_unique and len(tables["scores"]) == 400


def test_only_complete_teachers_are_ranked(outputs):
    tables, _ = outputs
    scores, notes = tables["scores"], tables["notas_ano"]
    complete_years = notes[~notes["incompleto_ano"]].groupby("siape").size()
    ranked = set(complete_years[complete_years == 3].index)
    assert set(scores.loc[~scores["incompleto"], "siape"]) == ranked
    incomplete = scores[scores["incompleto"]]
    assert incomplete["posicao"].isna().all() and incomplete["score"].isna().all()
    assert incomplete["motivo_incompleto"].notna().all()


def test_scores_are_within_bounds_and_positions_follow_score(outputs):
    scores = outputs[0]["scores"]
    ranked = scores[~scores["incompleto"]]
    for column in ("destaque", "evolucao", "consistencia", "score"):
        assert ranked[column].between(0, 100).all()
    assert ranked["posicao"].min() == 1
    assert ranked.sort_values("posicao")["score"].is_monotonic_decreasing


def test_chosen_k_has_groups_of_at_least_ten(outputs):
    tables, k_metrics = outputs
    perfis = tables["perfis"]
    assert k_metrics["escolhido"].sum() == 1
    assert perfis["k"].iloc[0] == len(perfis) and perfis["n_docentes"].min() >= profiles.MIN_GROUP
    shares = perfis[["centroide_e", "centroide_p", "centroide_x"]].sum(axis=1)
    assert np.allclose(shares, 1, atol=1e-3)
