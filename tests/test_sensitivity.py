import numpy as np
import pandas as pd
import pytest

from src.common.config import load_config
from src.contract import mock
from src.score import grades, sensitivity

CONFIG = load_config()
INDICATORS = [name for weights in CONFIG["dimensions"].values() for name in weights]


def _normalized(**values):
    return pd.DataFrame([{name: values.get(name, np.nan) for name in INDICATORS}])


def test_redistribute_structural_false_keeps_projects_weight_in_denominator():
    # Com redistribuição: P = (15*40 + 10*20)/25 (pesos efetivos 21%/14%).
    # Sem redistribuição: P = (15*40 + 10*20)/35 (projetos entram como 0 e o peso deles não é repassado).
    normalized = _normalized(producao=40.0, bolsistas_ic=20.0)
    structural = pd.DataFrame(False, index=normalized.index, columns=INDICATORS)
    structural["projetos_pesquisa"] = True
    com = grades.dimension_grades(normalized, structural, CONFIG, redistribute_structural=True).iloc[0]
    sem = grades.dimension_grades(normalized, structural, CONFIG, redistribute_structural=False).iloc[0]
    assert com["nota_p"] == pytest.approx((15 * 40 + 10 * 20) / 25)
    assert sem["nota_p"] == pytest.approx((15 * 40 + 10 * 20) / 35)
    assert sem["nota_p"] < com["nota_p"]
    # Ausência estrutural não conta como falta nos dois modos (peso preenchido é o mesmo).
    assert com["peso_preenchido"] == sem["peso_preenchido"]


@pytest.fixture(scope="module")
def inputs():
    eligible = pd.DataFrame({"siape": [str(1000000 + i) for i in range(400)]})
    eligible["id_centro"] = np.where(np.arange(400) < 320, "C1", None)
    mocks = mock.build_mocks(eligible, CONFIG)
    return eligible, mocks["ensino_ano"], mocks["pesquisa_ano"], mocks["extensao_ano"]


def test_sensibilidade_pesos_smoke(inputs):
    df = sensitivity.sensibilidade_pesos(*inputs)
    assert list(df.columns) == ["pesos", "top10_em_comum", "spearman_ranking", "score_medio"]
    assert len(df) == len(sensitivity.FINAL_WEIGHTS)
    assert df["top10_em_comum"].between(0, 10).all()


def test_profile_changes_ignores_missing_profile_in_both_runs():
    a = pd.DataFrame({"siape": ["1", "2", "3"], "perfil": ["P1", None, "P2"]})
    b = pd.DataFrame({"siape": ["1", "2", "3"], "perfil": ["P1", None, "P1"]})
    assert sensitivity._profile_changes(a, b) == 1


def test_sensibilidade_redistribuicao_smoke(inputs):
    df = sensitivity.sensibilidade_redistribuicao(*inputs)
    assert set(df.columns) == {"metrica", "valor", "detalhe"}
    com = float(df[df["metrica"] == "nota_p_2019_media_com"]["valor"].iloc[0])
    sem = float(df[df["metrica"] == "nota_p_2019_media_sem"]["valor"].iloc[0])
    assert sem < com
