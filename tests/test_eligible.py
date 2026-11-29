import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from raw_io import RAW

pytestmark = pytest.mark.skipif(not (RAW / "docentes" / "docentes.csv").exists(), reason="dados brutos ausentes")


@pytest.fixture(scope="module")
def eligible():
    from eligible import build_eligible

    return build_eligible()


def test_eligible_count_matches_inventory(eligible):
    assert len(eligible) == 1596


def test_one_row_per_teacher(eligible):
    assert eligible["id_servidor"].is_unique


def test_center_coverage(eligible):
    assert eligible["centro"].notna().mean() > 0.98
    assert eligible["id_centro"].notna().mean() > 0.98


def test_everyone_admitted_before_period(eligible):
    assert (eligible["admissao"] <= "2014-01-01").all()
