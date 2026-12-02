import pandas as pd
import pytest

from src.common.config import load_config
from src.interface import controller, render
from src.interface import view_model as vm


@pytest.fixture
def dataset():
    eligible = pd.DataFrame({
        "siape": ["1", "2", "3", "4"],
        "nome": ["ANA DA SILVA", "JOÃO SOUZA", "MÁRCIA LIMA", "PEDRO ALVES"],
        "centro": ["CCS", "CT", "CCS", "CT"],
    })
    scores = pd.DataFrame({
        "siape": ["1", "2", "3", "4"],
        "perfil": ["P1", "P2", "P1", None],
        "destaque": [90.0, 70.0, 50.0, None], "evolucao": [80.0, 60.0, 40.0, None],
        "consistencia": [95.0, 85.0, 75.0, None], "score": [88.0, 70.0, 52.0, None],
        "posicao": pd.array([1, 2, 3, None], dtype="Int64"),
        "incompleto": [False, False, False, True],
        "motivo_incompleto": [None, None, None, "2018: peso preenchido 55 < 75"],
    })
    perfis = pd.DataFrame({"perfil": ["P1", "P2"], "rotulo": ["Ensino", "Pesquisa"],
                           "centroide_e": [0.8, 0.4], "centroide_p": [0.1, 0.5], "centroide_x": [0.1, 0.1]})
    grades = pd.DataFrame({
        "siape": ["4"] * 3 + ["1"] * 3, "ano": [2017, 2018, 2019] * 2,
        "nota_e": [50.0, 40.0, 45.0, 80.0, 82.0, 84.0], "nota_p": [10.0, 5.0, 8.0, 10.0, 12.0, 11.0],
        "nota_x": [0.0, 0.0, 0.0, 10.0, 6.0, 5.0], "nota_a": [30.0, 22.0, 28.0, 45.0, 46.0, 48.0],
        "peso_preenchido": [100.0, 55.0, 100.0, 100.0, 100.0, 100.0],
        "incompleto_ano": [False, True, False, False, False, False],
    })
    tables = {"elegiveis": eligible, "scores": scores, "perfis": perfis, "notas_ano": grades}
    return vm.build_dataset(tables, {"elegiveis": "real", "scores": "mock"})


def test_display_name_keeps_particles_lowercase():
    assert vm.display_name("MARIA DA SILVA E SOUZA") == "Maria da Silva e Souza"


def test_formatting_uses_brazilian_separators():
    assert vm.fmt_decimal(93.75) == "93,8"
    assert vm.fmt_int(1368) == "1.368"
    assert vm.fmt_percent(0.764) == "76%"
    assert vm.fmt_decimal(None) == "—"


def test_search_ignores_accents_and_case(dataset):
    ranked, incomplete = vm.filter_people(dataset.people, query="marcia")
    assert list(ranked.index) == ["3"] and incomplete.empty


def test_filters_split_scored_and_incomplete(dataset):
    ranked, incomplete = vm.filter_people(dataset.people, center="CT")
    assert list(ranked.index) == ["2"]
    assert list(incomplete.index) == ["4"]


def test_summary_counts_follow_filters(dataset):
    ranked, incomplete = vm.filter_people(dataset.people, profile="P1")
    assert vm.summary(ranked, incomplete, dataset.profiles) == [
        ("2", "docentes com score"), ("70,0", "score mediano"),
        ("0", "incompletos (sem score)"), ("P1 · Ensino", "perfil mais comum"),
    ]


def test_neighbor_wraps_around_filtered_list(dataset):
    ranked, incomplete = vm.filter_people(dataset.people)
    assert vm.neighbor(dataset.people, ranked, incomplete, "3", 1) == "1"
    assert vm.neighbor(dataset.people, ranked, incomplete, "1", -1) == "3"


def test_incomplete_text_names_low_years(dataset):
    grades = vm.teacher_grades(dataset, "4")
    assert vm.incomplete_text(grades, 75, None) == "Em 2018, só 55% dos indicadores tinham dado; o mínimo é 75%."


def test_profile_color_follows_label(dataset):
    assert dataset.profiles["key"].to_dict() == {"P1": "e", "P2": "p"}
    assert pd.isna(dataset.people.loc["4", "key"])


def test_filter_event_resets_pagination(dataset):
    state = render.UiState(limit=75)
    controller.apply_event(state, {"action": "center", "value": "CT"}, dataset)
    assert state.center == "CT" and state.limit == vm.PAGE_SIZE


def test_open_event_goes_to_professor(dataset):
    state = render.UiState()
    controller.apply_event(state, {"action": "open", "value": "2"}, dataset)
    assert (state.screen, state.selected) == ("professor", "2")


@pytest.mark.parametrize("screen,selected", [("ranking", None), ("professor", "1"), ("professor", "4"), ("metodo", None)])
def test_every_screen_renders(dataset, screen, selected):
    state = render.UiState(screen=screen, selected=selected)
    html = controller.build_html(state, dataset, load_config())
    assert html.startswith('<div class="rk">') and "Origem dos dados" in html


def test_names_are_escaped(dataset):
    dataset.people.loc["1", "nome"] = "<script>x</script>"
    html = controller.build_html(render.UiState(), dataset, load_config())
    assert "<script>x" not in html


def test_missing_tables_show_empty_state():
    html = controller.build_html(render.UiState(), None, load_config())
    assert "Nenhuma tabela de dados encontrada." in html


def test_center_filter_uses_custom_dropdown(dataset):
    html = controller.build_html(render.UiState(center="CT"), dataset, load_config())
    assert "<select" not in html
    assert 'data-action="center" data-value="CCS"' in html
    assert '<span class="ellipsis">CT</span>' in html


def test_method_screen_has_authors_section(dataset):
    html = controller.build_html(render.UiState(screen="metodo"), dataset, load_config())
    assert 'id="autores"' in html and 'data-value="autores"' in html
    assert html.count('class="rk-author"') == len(render.AUTHORS)


def test_author_photo_is_embedded_when_file_exists(tmp_path, monkeypatch):
    from PIL import Image
    Image.new("RGB", (2000, 3000), "white").save(tmp_path / "foto.png")
    monkeypatch.setattr(render, "AUTHORS_DIR", tmp_path)
    render.author_photo.cache_clear()
    assert render.author_photo("foto.png").startswith("data:image/jpeg;base64,")
    assert render.author_photo("ausente.jpg") is None
    render.author_photo.cache_clear()


def test_authors_follow_order_and_have_photos():
    assert [name for name, _, _ in render.AUTHORS] == ["Ana Beatriz", "Alan Deyvison", "Davi Santos"]
    render.author_photo.cache_clear()
    assert all(render.author_photo(photo) for _, _, photo in render.AUTHORS)


def test_search_lists_incomplete_teachers_in_main_table(dataset):
    html = controller.build_html(render.UiState(query="pedro"), dataset, load_config())
    assert 'data-action="open" data-value="4"' in html
    assert "Sem score · 2018: peso preenchido 55 &lt; 75" in html
    assert "Nenhum docente com esses filtros." not in html


def test_without_search_main_table_hides_incomplete(dataset):
    html = controller.build_html(render.UiState(), dataset, load_config())
    assert 'data-action="open" data-value="4"' not in html


def test_method_screen_explains_scores_with_config_weights(dataset):
    html = controller.build_html(render.UiState(screen="metodo"), dataset, load_config())
    assert 'id="scores"' in html and 'data-value="scores"' in html
    assert "0,50 × D + 0,30 × V + 0,20 × C" in html
    assert html.count('class="rk-score-table-row') == 6


def test_method_screen_explains_missing_scores(dataset):
    html = controller.build_html(render.UiState(screen="metodo"), dataset, load_config())
    assert "Por que alguns docentes não têm score" in html
    assert "Hoje são 1, e eles aparecem" in html


def test_search_tabs_filter_scored_and_unscored(dataset):
    config = load_config()
    state = render.UiState()
    controller.apply_event(state, {"action": "query", "value": "a"}, dataset)
    assert state.tab == "all"
    html = controller.build_html(state, dataset, config)
    assert 'data-value="all"' not in html and "rk-list-tab is-active" not in html
    assert 'data-action="open" data-value="4"' in html
    controller.apply_event(state, {"action": "tab", "value": "score"}, dataset)
    html = controller.build_html(state, dataset, config)
    assert 'data-action="open" data-value="4"' not in html and 'data-action="open" data-value="1"' in html
    controller.apply_event(state, {"action": "tab", "value": "inc"}, dataset)
    html = controller.build_html(state, dataset, config)
    assert 'data-action="open" data-value="4"' in html and 'data-action="open" data-value="1"' not in html
    controller.apply_event(state, {"action": "tab", "value": "inc"}, dataset)
    assert state.tab == "all"


def test_without_search_score_tab_is_active(dataset):
    html = controller.build_html(render.UiState(), dataset, load_config())
    assert 'data-value="all"' not in html
    assert 'class="rk-list-tab is-active" data-action="tab" data-value="score"' in html


def test_method_screen_explains_period(dataset):
    html = controller.build_html(render.UiState(screen="metodo"), dataset, load_config())
    assert 'id="periodo"' in html and 'data-value="periodo"' in html
    assert "2017–2019 · escolhida" in html


def test_professor_charts_have_hover_tips(dataset):
    html = controller.build_html(render.UiState(screen="professor", selected="1"), dataset, load_config())
    assert html.count('class="rk-chart-hit"') == 3  # uma faixa por ano
    assert 'data-tip="2017\nEnsino E: 80,0' in html
    assert "90,0 × 50% = +45,0 pontos" in html  # composição do score
    assert html.count('class="rk-cmp-item" data-tip=') == 3


def test_incomplete_year_is_flagged_in_chart_tip(dataset):
    html = controller.build_html(render.UiState(screen="professor", selected="4"), dataset, load_config())
    assert "Ano incompleto · peso preenchido 55" in html


def test_method_weight_bars_have_hover_tips(dataset):
    html = controller.build_html(render.UiState(screen="metodo"), dataset, load_config())
    assert 'data-tip="Avaliação dos alunos\nEnsino · ' in html
    assert "da nota anual em 2019" in html


def test_tip_text_is_escaped():
    assert render.tip('a "b"', "<c>") == 'data-tip="a &quot;b&quot;\n&lt;c&gt;"'
