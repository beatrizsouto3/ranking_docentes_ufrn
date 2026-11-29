import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import mock

CONTRACT = {
    "ensino_ano": ["id_servidor", "ano", "avaliacao", "aprovacao", "trancamento", "reprovacao",
                   "projetos_ensino", "n_turmas_validas", "n_respondentes"],
    "pesquisa_ano": ["id_servidor", "ano", "producao", "projetos_pesquisa", "bolsistas_ic", "producao_ausente"],
    "extensao_ano": ["id_servidor", "ano", "acoes_extensao"],
}


@pytest.fixture(scope="module")
def outputs():
    eligible = pd.DataFrame({"id_servidor": [str(i) for i in range(200)]})
    rng = np.random.default_rng(mock.SEED)
    return {
        "ensino_ano": mock.mock_teaching(eligible, rng),
        "pesquisa_ano": mock.mock_research(eligible, rng),
        "extensao_ano": mock.mock_extension(eligible, rng),
    }


@pytest.mark.parametrize("name", CONTRACT)
def test_columns_follow_contract(outputs, name):
    assert list(outputs[name].columns) == CONTRACT[name]


@pytest.mark.parametrize("name", CONTRACT)
def test_one_row_per_teacher_and_year(outputs, name):
    assert not outputs[name].duplicated(["id_servidor", "ano"]).any()
    assert len(outputs[name]) == 200 * 3


def test_missing_research_production_is_null_not_zero(outputs):
    research = outputs["pesquisa_ano"]
    assert research.loc[research["producao_ausente"], "producao"].isna().all()
    assert research.loc[~research["producao_ausente"], "producao"].notna().all()


def test_rates_are_within_bounds(outputs):
    teaching = outputs["ensino_ano"]
    for column in ["aprovacao", "trancamento", "reprovacao"]:
        assert teaching[column].dropna().between(0, 1).all()


@pytest.mark.parametrize("name", CONTRACT)
def test_indicators_are_mostly_filled(outputs, name):
    indicators = outputs[name].drop(columns=["id_servidor", "ano"])
    # Nulos existem de propósito, mas nenhuma coluna pode vir (quase) toda vazia
    assert (indicators.isna().mean() < 0.5).all()
