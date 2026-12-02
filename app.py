"""Telas do ranking (Ranking, Professor e Metodologia). Uso: streamlit run app.py"""
from __future__ import annotations

from pathlib import Path

import streamlit as st

from src.common.config import load_config
from src.interface import render
from src.interface import view_model as vm
from src.interface.controller import SCREENS, apply_event, build_html
from src.interface.interface_data import CONTRACT_TABLES, load, source

STATIC = Path(__file__).parent / "src" / "interface" / "static"

st.set_page_config(page_title="Ranking de docentes da UFRN", page_icon=str(STATIC / "favicon.png"), layout="wide",
                   initial_sidebar_state="collapsed")


@st.cache_resource
def view_component(css: str, js: str):
    # O HTML vem do Python a cada execução; o JS só desenha e devolve os cliques
    return st.components.v2.component("ranking_ui", css=css, js=js, isolate_styles=False)


@st.cache_data(ttl=60, show_spinner=False)
def load_dataset() -> vm.Dataset | None:
    tables = {name: load(name) for name in CONTRACT_TABLES}
    return vm.build_dataset(tables, {name: source(name) for name in CONTRACT_TABLES})


def initial_state() -> render.UiState:
    state = render.UiState()
    params = st.query_params
    if params.get("tela") in SCREENS:
        state.screen = params["tela"]
    state.selected = params.get("docente")
    return state


def main() -> None:
    config = load_config()
    view = view_component((STATIC / "ui.css").read_text(encoding="utf-8"), (STATIC / "ui.js").read_text(encoding="utf-8"))
    if "ui" not in st.session_state:
        st.session_state.ui = initial_state()
    state: render.UiState = st.session_state.ui

    # Esqueleto só na primeira carga da sessão, enquanto as tabelas são lidas
    loading = None
    if "loaded" not in st.session_state:
        loading = st.empty()
        with loading:
            view(key="loading", data={"html": render.page(state, render.loading_screen(), {}),
                                      "theme": state.theme, "page": "loading"})
    dataset = load_dataset()
    if loading is not None:
        loading.empty()
        st.session_state.loaded = True

    html = build_html(state, dataset, config)
    result = view(key="view", data={"html": html, "theme": state.theme, "page": f"{state.screen}:{state.selected}"},
                  on_event_change=lambda: None)

    # O nonce evita aplicar o mesmo clique de novo se o gatilho sobreviver ao st.rerun
    event = result.event
    if event and event.get("nonce") != st.session_state.get("last_nonce"):
        st.session_state.last_nonce = event.get("nonce")
        apply_event(state, event, dataset)
        st.query_params.update({"tela": state.screen, **({"docente": state.selected} if state.selected else {})})
        st.rerun()


# Página única: o header do design faz a navegação, e a pasta pages/ deixa de ser lida
st.navigation([st.Page(main, title="Ranking de docentes da UFRN", default=True)], position="hidden").run()
