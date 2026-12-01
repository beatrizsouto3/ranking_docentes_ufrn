"""Carrega e valida os pesos do ranking a partir de config/pesos_v1.yaml."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "config" / "pesos_v1.yaml"

TOLERANCE = 1e-9


class ConfigError(ValueError):
    """Pesos inválidos no arquivo de configuração."""


def _check_sum(name, weights):
    total = sum(weights.values())
    if abs(total - 100) > TOLERANCE:
        raise ConfigError(f"Os pesos de '{name}' somam {total}, mas deveriam somar 100")


def indicator_weights(config):
    """Peso global de cada indicador no total (os nove somam 100)."""
    return {name: weight for weights in config["dimensions"].values() for name, weight in weights.items()}


def dimension_totals(config):
    """Subtotal de cada dimensão, derivado dos pesos globais dos seus indicadores."""
    return {dimension: sum(weights.values()) for dimension, weights in config["dimensions"].items()}


def validate(config):
    """Garante que os pesos globais e os do score final somam 100 e que a estrutura está completa."""
    for key in ("final_score", "dimensions", "inverted_indicators", "min_filled_weight", "production_points"):
        if key not in config:
            raise ConfigError(f"Seção ausente na configuração: '{key}'")

    _check_sum("final_score", config["final_score"])

    names = [name for weights in config["dimensions"].values() for name in weights]
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise ConfigError(f"Indicadores em mais de uma dimensão: {repeated}")
    if any(weight <= 0 for weight in indicator_weights(config).values()):
        raise ConfigError("Os pesos dos indicadores devem ser positivos")
    _check_sum("dimensions (pesos globais dos indicadores)", indicator_weights(config))

    indicators = set(names)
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
