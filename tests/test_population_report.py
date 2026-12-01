import pandas as pd

from src.population.population_report import survivorship


def test_survivorship_separates_who_left_from_who_changed():
    current = pd.DataFrame({"siape": ["1", "2", "9"]})
    past = pd.DataFrame({"siape": ["1", "2", "3", "4", "5"], "centro": ["CT"] * 5})
    # 3 e 4 saíram; 5 continua no cadastro, mas deixou de ser elegível
    registry = pd.DataFrame({"siape": ["1", "2", "5", "9"]})

    left, summary = survivorship(current, past, registry, research={"1", "3"})

    assert left["siape"].tolist() == ["3", "4"]
    assert left["na_base_producao"].tolist() == [True, False]
    assert summary["sairam_da_ufrn"] == 2
    assert summary["pct_sairam"] == 40.0
    assert summary["elegiveis_nos_dois"] == 2
    assert summary["so_em_2019_ainda_na_ufrn"] == 1
    assert summary["so_no_atual"] == 1
