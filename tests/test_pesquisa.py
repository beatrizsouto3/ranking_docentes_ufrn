import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from docentes import PERIOD_YEARS, load_elegiveis  # noqa: E402
from pesquisa import CONTRACT_COLS, build_pesquisa_ano  # noqa: E402
from raw_io import RAW  # noqa: E402

pytestmark = pytest.mark.skipif(
    not (RAW / "docentes" / "docentes.csv").exists(), reason="dados brutos ausentes"
)


@pytest.fixture(scope="module")
def pesquisa():
    return build_pesquisa_ano(load_elegiveis())


def test_columns_follow_contract(pesquisa):
    assert list(pesquisa.columns) == CONTRACT_COLS


def test_one_row_per_siape_and_year(pesquisa):
    assert not pesquisa.duplicated(["siape", "ano"]).any()
    assert len(pesquisa) == pesquisa["siape"].nunique() * len(PERIOD_YEARS)


def test_2019_projetos_null_with_flag(pesquisa):
    p19 = pesquisa[pesquisa["ano"] == 2019]
    assert p19["projetos_pesquisa"].isna().all()
    assert p19["projetos_pesquisa_ausente"].all()


def test_2017_2018_projetos_not_null(pesquisa):
    p = pesquisa[pesquisa["ano"].isin([2017, 2018])]
    assert p["projetos_pesquisa"].notna().all()


def test_producao_ausente_implies_null(pesquisa):
    ausentes = pesquisa[pesquisa["producao_ausente"]]
    assert ausentes["producao"].isna().all()


def test_producao_within_bounds(pesquisa):
    assert pesquisa["producao"].dropna().between(0, 100).all()


def test_bolsistas_always_filled(pesquisa):
    assert pesquisa["bolsistas_ic"].notna().all()
    assert (pesquisa["bolsistas_ic"] >= 0).all()
