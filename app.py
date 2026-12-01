"""Interface Streamlit — Ranking (A06).

Tabela com filtros por centro e perfil, aviso "retrato 2017–2019", marcação de
docentes incompletos e destaque de que o dado pode ser sintético (mock). Evita
apresentar o score como competência do docente.

Uso: `.venv\\Scripts\\streamlit run app.py`
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from interface_data import CONTRACT_TABLES, load, source  # noqa: E402

st.set_page_config(page_title="Ranking de docentes da UFRN", page_icon="🎓", layout="wide")

st.title("Ranking de docentes da UFRN")
st.caption(
    "**Retrato 2017–2019.** O ranking mede a atuação registrada nos sistemas "
    "da UFRN nesse período — não a competência do professor."
)

elegiveis = load("elegiveis")
scores = load("scores")

if elegiveis is None or scores is None:
    st.info(
        "Ainda não há dados suficientes. Rode o pipeline de ETL "
        "(`python src/pipeline_alan.py`) e os mocks (`python src/gerar_mocks.py`) "
        "antes de abrir a interface."
    )
    st.stop()

df = elegiveis.merge(scores, on="siape", how="inner")

# --- Filtros ---
col_centro, col_perfil, col_meta = st.columns([2, 2, 1])
with col_centro:
    centros = ["Todos"] + sorted(df["centro"].dropna().astype(str).unique().tolist())
    centro_sel = st.selectbox("Centro", centros)
with col_perfil:
    perfis = ["Todos"] + sorted(df["perfil"].dropna().astype(str).unique().tolist())
    perfil_sel = st.selectbox("Perfil", perfis)

filtrado = df.copy()
if centro_sel != "Todos":
    filtrado = filtrado[filtrado["centro"] == centro_sel]
if perfil_sel != "Todos":
    filtrado = filtrado[filtrado["perfil"] == perfil_sel]

filtrado = filtrado.sort_values("score", ascending=False, na_position="last")

with col_meta:
    st.metric("Docentes listados", len(filtrado))

# --- Origem dos dados ---
origem = {nome: source(arquivo) for arquivo, nome in CONTRACT_TABLES.items()}
usando_mock = any(v == "mock" for v in origem.values())
if usando_mock:
    st.warning(
        "Alguns dados ainda são **sintéticos (mocks)** e serão trocados pelos reais "
        "na etapa de fechamento (F01)."
    )

# --- Tabela ---
visao = filtrado.rename(columns={
    "nome": "Docente",
    "centro": "Centro",
    "perfil": "Perfil",
    "score": "Score",
    "destaque": "Destaque",
    "evolucao": "Evolução",
    "consistencia": "Consistência",
})
visao["Incompleto"] = visao["incompleto"].map({True: "⚠️ sim", False: "—"}).fillna("—")

colunas = ["Docente", "Centro", "Perfil", "Score", "Destaque", "Evolução",
           "Consistência", "Incompleto"]
st.dataframe(
    visao[colunas],
    hide_index=True,
    width="stretch",
    column_config={"Score": st.column_config.NumberColumn(format="%.1f")},
)

# --- Detalhe do incompleto ---
incompletos = filtrado[filtrado["incompleto"].fillna(False)]
if len(incompletos):
    with st.expander(f"Docentes incompletos ({len(incompletos)})"):
        st.dataframe(
            incompletos[["nome", "centro", "motivo_incompleto"]].rename(
                columns={"nome": "Docente", "centro": "Centro",
                         "motivo_incompleto": "Motivo"}
            ),
            hide_index=True,
            width="stretch",
        )

st.caption("Origem dos dados: " + ", ".join(f"{n} ({v})" for n, v in origem.items()))
