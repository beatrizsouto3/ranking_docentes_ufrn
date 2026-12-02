"""Estado das telas: aplica os eventos do componente e escolhe qual tela renderizar."""
from __future__ import annotations

from src.interface import render
from src.interface import view_model as vm

SCREENS = {key for key, _ in render.SCREENS}
LIST_FILTERS = {"query", "center", "profile", "tab"}


def apply_event(state: render.UiState, event: dict, ds: vm.Dataset | None) -> None:
    """Muda o estado conforme o clique ou a digitação; filtros voltam a lista para a primeira página."""
    action, value = event.get("action"), event.get("value")
    if action == "nav" and value in SCREENS:
        state.screen = value
    elif action == "theme":
        state.theme = "escuro" if state.theme == "claro" else "claro"
    elif action == "open":
        state.screen, state.selected, state.detail_query = "professor", str(value), ""
    elif action == "tab" and value == state.tab and vm.normalize(state.query):
        state.tab = "all"  # na busca, clicar de novo na aba marcada volta a mostrar todos
    elif action in LIST_FILTERS:
        setattr(state, action, str(value or "") if action == "query" else str(value))
    elif action == "more":
        state.limit += vm.PAGE_SIZE
    elif action == "clear":
        state.query, state.center, state.profile = "", vm.ALL, vm.ALL
    elif action == "detail_query":
        state.detail_query = str(value or "")
    elif action == "toggle_table":
        state.show_table = not state.show_table
    elif action == "step" and ds is not None and state.selected:
        ranked, incomplete = vm.filter_people(ds.people, state.query, state.center, state.profile)
        state.selected = vm.neighbor(ds.people, ranked, incomplete, state.selected, int(value))
        state.detail_query = ""
    if action in LIST_FILTERS or action == "clear":
        state.limit = vm.PAGE_SIZE
    if action in {"query", "clear"}:
        state.tab = "all"  # busca nova mostra todos; as abas filtram depois


def build_html(state: render.UiState, ds: vm.Dataset | None, config: dict) -> str:
    """HTML da tela atual; sem docente escolhido, o Professor abre o primeiro do ranking filtrado."""
    sources = ds.sources if ds is not None else {}
    if state.screen == "metodo":
        return render.page(state, render.method_screen(ds, config), sources)
    if ds is None:
        return render.page(state, render.empty_screen(), sources)
    ranked, incomplete = vm.filter_people(ds.people, state.query, state.center, state.profile)
    if state.screen == "professor":
        if state.selected not in ds.people.index:
            state.selected = (ranked.index[0] if len(ranked) else ds.people.index[0])
        return render.page(state, render.professor_screen(ds, state, config), sources)
    return render.page(state, render.ranking_screen(ds, state, ranked, incomplete), sources)
