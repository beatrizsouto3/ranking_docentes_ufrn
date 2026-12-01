import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from config import ConfigError, load_config, validate


def test_default_config_is_valid():
    config = load_config()
    assert sum(config["final_score"].values()) == 100
    assert set(config["dimensions"]) == {"teaching", "research", "extension"}


def test_dimension_weights_not_summing_100_fail():
    config = copy.deepcopy(load_config())
    config["dimensions"]["teaching"]["avaliacao"] += 5
    with pytest.raises(ConfigError, match="teaching"):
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
