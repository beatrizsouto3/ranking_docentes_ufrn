"""Carrega e valida os pesos do ranking a partir de config/pesos_v1.yaml."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = ROOT / "config" / "pesos_v1.yaml"

TOLERANCE = 1e-9


class ConfigError(ValueError):
    """Pesos inválidos no arquivo de configuração."""


def _check_sum(name, weights):
    total = sum(weights.values())
    if abs(total - 100) > TOLERANCE:
        raise ConfigError(f"Os pesos de '{name}' somam {total}, mas deveriam somar 100")


def validate(config):
    """Garante que cada grupo de pesos soma 100 e que a estrutura está completa."""
    for key in ("final_score", "dimensions", "inverted_indicators", "min_filled_weight", "production_points"):
        if key not in config:
            raise ConfigError(f"Seção ausente na configuração: '{key}'")

    _check_sum("final_score", config["final_score"])
    for dimension, weights in config["dimensions"].items():
        _check_sum(f"dimensions.{dimension}", weights)

    indicators = {name for weights in config["dimensions"].values() for name in weights}
    unknown = set(config["inverted_indicators"]) - indicators
    if unknown:
        raise ConfigError(f"Indicadores invertidos que não existem em nenhuma dimensão: {sorted(unknown)}")

    if not 0 < config["min_filled_weight"] <= 100:
        raise ConfigError("min_filled_weight deve estar entre 0 (exclusivo) e 100")
    if any(points < 0 for points in config["production_points"].values()):
        raise ConfigError("Os pontos da produção não podem ser negativos")
    return config


def load_config(path=DEFAULT_CONFIG):
    with open(path, encoding="utf-8") as fh:
        return validate(yaml.safe_load(fh))
