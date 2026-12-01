import pandas as pd
import pytest

from src.common.raw_io import RAW
from src.etl.pesquisa import _link_breakdown
from src.score import validation


def test_link_breakdown_separates_outside_population_tie_and_missing():
    ids = pd.Series(["1", "2", "3", "4", "4", None])
    breakdown = _link_breakdown(
        ids,
        id_to_siape={"1": "A", "2": "B"},
        eligible={"A"},
        tied_ids={"3"},
        id_to_siape_2019={"4": "C"},
    )
    assert breakdown == {"total_ids": 4, "ligados": 1, "perdidos": 3, "fora_da_populacao": 2,
                         "empate_na_ponte": 1, "sem_vinculo": 0}


def test_incomplete_reasons_counts_each_teacher_once_per_reason():
    scores = pd.DataFrame({
        "siape": ["1", "2", "3"],
        "incompleto": [True, True, False],
        "motivo_incompleto": ["2017: peso preenchido 55 < 75; 2018: peso preenchido 55 < 75",
                              "2019: sem nota de Extensão", None],
    })
    reasons = validation.incomplete_reasons(scores).set_index("motivo")["docentes"]
    assert reasons.to_dict() == {"peso preenchido 55 < 75": 1, "sem nota de Extensão": 1}


@pytest.mark.skipif(not (RAW / "docentes" / "docentes.csv").exists(), reason="dados brutos ausentes")
def test_known_samples_match_raw_sources():
    tables = validation.load_contract()
    ponte = validation.load_ponte()
    samples = validation.pick_samples(tables["scores"], tables["pesquisa_ano"], tables["extensao_ano"])
    checked = validation.known_samples(tables, ponte, samples)
    assert len(checked) == len(samples) * 3 * 4
    assert checked["confere"].all(), checked[~checked["confere"]].to_string()


def test_scores_are_consistent_with_year_grades():
    checks = validation.score_consistency(validation.load_contract())
    assert (checks["fora_da_tolerancia"] == 0).all(), checks.to_string()
