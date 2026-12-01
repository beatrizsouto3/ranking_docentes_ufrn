import pandas as pd
import pytest

from src.common.config import load_config
from src.common.raw_io import PERIOD_YEARS
from src.contract import mock

N_TEACHERS = 400
PER_TEACHER_YEAR = ["ensino_ano", "pesquisa_ano", "extensao_ano", "notas_ano"]


@pytest.fixture(scope="module")
def outputs():
    eligible = pd.DataFrame({"siape": [str(1000000 + i) for i in range(N_TEACHERS)]})
    return mock.build_mocks(eligible, load_config())


@pytest.mark.parametrize("name", mock.CONTRACT)
def test_columns_follow_contract(outputs, name):
    assert list(outputs[name].columns) == mock.CONTRACT[name]


@pytest.mark.parametrize("name", PER_TEACHER_YEAR)
def test_one_row_per_teacher_and_year(outputs, name):
    df = outputs[name]
    assert not df.duplicated(["siape", "ano"]).any()
    assert len(df) == N_TEACHERS * len(PERIOD_YEARS)
    assert df["siape"].map(type).eq(str).all()


def test_scores_have_one_row_per_teacher(outputs):
    scores = outputs["scores"]
    assert scores["siape"].is_unique and len(scores) == N_TEACHERS


def test_missing_research_production_is_null_not_zero(outputs):
    research = outputs["pesquisa_ano"]
    assert research.loc[research["producao_ausente"], "producao"].isna().all()
    assert research.loc[~research["producao_ausente"], "producao"].notna().all()
    assert (research["producao"] == 0).any()  # zero real convive com nulo


def test_research_projects_are_structurally_missing_in_2019(outputs):
    research = outputs["pesquisa_ano"]
    in_2019 = research["ano"] == mock.YEAR_WITHOUT_PROJECTS
    assert research.loc[in_2019, "projetos_pesquisa"].isna().all()
    assert research.loc[~in_2019, "projetos_pesquisa"].notna().all()
    assert research.loc[in_2019, "motivo_ausencia_pesquisa"].str.contains(mock.REASON_NO_PROJECTS_2019).all()


def test_structural_absence_does_not_reduce_filled_weight(outputs):
    grades = outputs["notas_ano"]
    assert grades.loc[grades["ano"] == mock.YEAR_WITHOUT_PROJECTS, "peso_preenchido"].max() == 100


def test_ambiguous_extension_link_is_null_with_reason(outputs):
    extension = outputs["extensao_ano"]
    ambiguous = extension["motivo_ausencia_extensao"] == mock.REASON_AMBIGUOUS_NAME
    assert ambiguous.any()
    assert extension.loc[ambiguous, "acoes_extensao"].isna().all()
    assert extension.loc[~ambiguous, "acoes_extensao"].notna().all()


@pytest.mark.parametrize("name, columns, reason_column", [
    ("ensino_ano", ["avaliacao", "aprovacao"], "motivo_ausencia_ensino"),
    ("pesquisa_ano", ["producao", "projetos_pesquisa"], "motivo_ausencia_pesquisa"),
])
def test_every_null_indicator_has_a_reason(outputs, name, columns, reason_column):
    df = outputs[name]
    assert df.loc[df[columns].isna().any(axis=1), reason_column].notna().all()


def test_rates_are_within_bounds(outputs):
    teaching = outputs["ensino_ano"]
    for column in ["aprovacao", "trancamento", "reprovacao"]:
        assert teaching[column].dropna().between(0, 1).all()


@pytest.mark.parametrize("name", ["ensino_ano", "pesquisa_ano", "extensao_ano"])
def test_indicators_are_mostly_filled(outputs, name):
    indicators = outputs[name].drop(columns=["siape", "ano"]).filter(regex="^(?!motivo)")
    # Nulos existem de propósito, mas só projetos (2019 inteiro) pode passar de 1/4 vazio
    assert (indicators.isna().mean() < 0.35).all()


def test_grades_and_components_are_between_0_and_100(outputs):
    grades = outputs["notas_ano"][["nota_e", "nota_p", "nota_x", "nota_a", "peso_preenchido"]]
    components = outputs["scores"][["destaque", "evolucao", "consistencia", "score"]]
    for df in (grades, components):
        assert ((df.dropna() >= 0) & (df.dropna() <= 100)).all().all()


def test_incomplete_teachers_have_reason_and_no_position(outputs):
    scores = outputs["scores"]
    incomplete = scores["incompleto"]
    assert incomplete.any() and not incomplete.all()
    assert scores.loc[incomplete, "motivo_incompleto"].notna().all()
    assert scores.loc[incomplete, "posicao"].isna().all()
    assert scores.loc[~incomplete, "motivo_incompleto"].isna().all()


def test_positions_follow_score(outputs):
    ranked = outputs["scores"].dropna(subset=["posicao"]).sort_values("posicao")
    assert ranked["posicao"].tolist() == list(range(1, len(ranked) + 1))
    assert ranked["score"].is_monotonic_decreasing


def test_profiles_are_consistent_with_scores(outputs):
    profiles, scores = outputs["perfis"], outputs["scores"]
    assert set(scores["perfil"].dropna()) <= set(profiles["perfil"])
    assert profiles["rotulo"].is_unique
    assert profiles["n_docentes"].sum() == scores["perfil"].notna().sum()
    centroids = profiles[["centroide_e", "centroide_p", "centroide_x"]].sum(axis=1)
    assert centroids.round(3).eq(1).all()  # centroides de proporções somam 1
