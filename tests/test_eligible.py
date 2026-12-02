import pandas as pd
import pytest

from src.common.raw_io import RAW

has_raw = (RAW / "docentes" / "docentes.csv").exists()


def _teachers(**columns):
    base = {"siape": ["1", "2", "3", "4"], "categoria": ["PROFESSOR DO MAGISTERIO SUPERIOR"] * 4,
            "admissao": pd.to_datetime(["2010-01-01"] * 4)}
    return pd.DataFrame({**base, **columns})


def test_admission_must_be_before_period():
    from src.population.eligible import select_eligible

    teachers = _teachers(admissao=pd.to_datetime(["2016-12-31", "2017-01-01", "2018-05-01", "2000-01-01"]))
    eligible, _ = select_eligible(teachers, pd.Series({"1": 3, "2": 3, "3": 3, "4": 3}))
    assert eligible["siape"].tolist() == ["1", "4"]


def test_funnel_counts_each_filter():
    from src.population.eligible import select_eligible

    teachers = _teachers(categoria=["PROFESSOR DO MAGISTERIO SUPERIOR"] * 3 + ["PROFESSOR DO MAGISTERIO SUPERIOR - SUBSTITUTO"],
                         admissao=pd.to_datetime(["2010-01-01", "2019-01-01", "2010-01-01", "2010-01-01"]))
    eligible, funnel = select_eligible(teachers, pd.Series({"1": 2, "2": 2}))
    assert eligible["siape"].tolist() == ["1"]
    assert funnel["restantes"].tolist() == [4, 3, 2, 1]
    assert funnel["removidos"].tolist() == [0, 1, 1, 1]


def test_ebtt_is_eligible_and_substitute_is_not():
    from src.population.eligible import select_eligible

    teachers = _teachers(categoria=["PROFESSOR DE ENSINO BASICO TECNICO E TECNOLOGICO",
                                    "PROF ENS BAS TEC TECNOLOGICO-SUBSTITUTO",
                                    "PROFESSOR MAGISTERIO SUPERIOR - VISITANTE",
                                    "PROFESSOR DO MAGISTERIO SUPERIOR"])
    eligible, _ = select_eligible(teachers, pd.Series({"1": 1, "2": 1, "3": 1, "4": 1}))
    assert eligible["siape"].tolist() == ["1", "4"]


def test_missing_admission_is_not_eligible():
    from src.population.eligible import select_eligible

    teachers = _teachers(admissao=pd.to_datetime(["2010-01-01", None, "2010-01-01", "2010-01-01"]))
    eligible, _ = select_eligible(teachers, pd.Series({"1": 1, "2": 1, "3": 1, "4": 1}))
    assert "2" not in eligible["siape"].tolist()


@pytest.fixture(scope="module")
def eligible():
    from src.population.eligible import build_eligible

    return build_eligible()[0]


@pytest.mark.skipif(not has_raw, reason="dados brutos ausentes")
class TestRealData:
    def test_eligible_count_matches_inventory(self, eligible):
        assert len(eligible) == 1642

    def test_ebtt_teaching_undergrad_is_included(self, eligible):
        assert "1375337" in eligible["siape"].tolist()

    def test_contract_columns(self, eligible):
        assert eligible.columns.tolist() == ["siape", "nome", "id_centro", "centro", "admissao", "flag_tempo_de_casa"]

    def test_one_row_per_teacher(self, eligible):
        assert eligible["siape"].is_unique
        assert eligible["siape"].notna().all()

    def test_center_coverage(self, eligible):
        assert eligible["centro"].notna().mean() > 0.98
        assert eligible["id_centro"].notna().mean() > 0.98

    def test_everyone_admitted_before_period(self, eligible):
        assert (eligible["admissao"] < "2017-01-01").all()
