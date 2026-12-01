import copy

import pytest

from src.common.config import ConfigError, dimension_totals, indicator_weights, load_config, validate


def test_default_config_is_valid():
    config = load_config()
    assert sum(config["final_score"].values()) == 100
    assert set(config["dimensions"]) == {"teaching", "research", "extension"}


def test_global_weights_match_plan():
    config = load_config()
    assert indicator_weights(config) == {
        "avaliacao": 25, "aprovacao": 10, "trancamento": 5, "reprovacao": 5, "projetos_ensino": 5,
        "producao": 15, "projetos_pesquisa": 10, "bolsistas_ic": 10, "acoes_extensao": 15,
    }


def test_dimension_totals_are_derived():
    assert dimension_totals(load_config()) == {"teaching": 50, "research": 35, "extension": 15}


def test_global_weights_not_summing_100_fail():
    config = copy.deepcopy(load_config())
    config["dimensions"]["teaching"]["avaliacao"] += 5
    with pytest.raises(ConfigError, match="pesos globais"):
        validate(config)


def test_indicator_in_two_dimensions_fails():
    config = copy.deepcopy(load_config())
    config["dimensions"]["research"]["avaliacao"] = 0
    with pytest.raises(ConfigError, match="mais de uma dimensão"):
        validate(config)


def test_non_positive_weight_fails():
    config = copy.deepcopy(load_config())
    config["dimensions"]["teaching"]["avaliacao"] = 0
    config["dimensions"]["teaching"]["aprovacao"] = 35
    with pytest.raises(ConfigError, match="positivos"):
        validate(config)


def test_final_score_weights_not_summing_100_fail():
    config = copy.deepcopy(load_config())
    config["final_score"]["highlight"] = 40
    with pytest.raises(ConfigError, match="final_score"):
        validate(config)


def test_unknown_inverted_indicator_fails():
    config = copy.deepcopy(load_config())
    config["inverted_indicators"].append("inexistente")
    with pytest.raises(ConfigError, match="invertidos"):
        validate(config)
