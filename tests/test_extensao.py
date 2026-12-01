import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from docentes import PERIOD_YEARS, load_elegiveis  # noqa: E402
from extensao import CONTRACT_COLS, build_extensao_ano  # noqa: E402
from raw_io import RAW  # noqa: E402

pytestmark = pytest.mark.skipif(
    not (RAW / "docentes" / "docentes.csv").exists(), reason="dados brutos ausentes"
)


@pytest.fixture(scope="module")
def extensao():
    return build_extensao_ano(load_elegiveis())


def test_columns_follow_contract(extensao):
    assert list(extensao.columns) == CONTRACT_COLS


def test_one_row_per_siape_and_year(extensao):
    assert not extensao.duplicated(["siape", "ano"]).any()
    assert len(extensao) == extensao["siape"].nunique() * len(PERIOD_YEARS)


def test_ambiguous_names_are_null_with_motivo(extensao):
    amb = extensao[extensao["motivo_ausencia_extensao"].notna()]
    assert amb["acoes_extensao"].isna().all()


def test_non_ambiguous_are_filled(extensao):
    ok = extensao[extensao["motivo_ausencia_extensao"].isna()]
    assert ok["acoes_extensao"].notna().all()
    assert (ok["acoes_extensao"] >= 0).all()
