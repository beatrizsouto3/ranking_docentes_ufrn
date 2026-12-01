"""Interface Streamlit — Detalhe do professor (A07).

Mostra o perfil, os componentes do score (Destaque/Evolução/Consistência), os
indicadores anuais por dimensão (Ensino/Pesquisa/Extensão), os indicadores
ausentes e a regra de redistribuição de 2019. As notas E/P/X e o perfil são
calculados pelo Davi (D05); enquanto não chegam, os indicadores brutos que as
alimentam são exibidos.

Uso: `streamlit run app.py` e abrir a página "Professor" no menu lateral.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from interface_data import load, source  # noqa: E402

st.set_page_config(page_title="Detalhe do professor", page_icon="👤", layout="wide")

elegiveis = load("elegiveis")
scores = load("scores")
ensino = load("ensino_ano")
pesquisa = load("pesquisa_ano")
extensao = load("extensao_ano")

if elegiveis is None:
    st.info("Sem dados. Rode o pipeline de ETL e os mocks antes de abrir a interface.")
    st.stop()

df = elegiveis.copy()
if scores is not None:
    df = df.merge(scores, on="siape", how="left")

ordem = df.sort_values("nome").reset_index(drop=True)
siape_sel = st.selectbox(
    "Professor",
    ordem["siape"].tolist(),
    format_func=lambda s: ordem.loc[ordem["siape"] == s, "nome"].iloc[0],
)
prof = df[df["siape"] == siape_sel].iloc[0]

st.header(prof["nome"])
st.caption(f"Centro: {prof.get('centro', '—')}")

# --- Score e perfil ---
if scores is not None:
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Score", f"{prof['score']:.1f}" if pd.notna(prof.get("score")) else "—")
    c2.metric("Destaque", f"{prof['destaque']:.1f}" if pd.notna(prof.get("destaque")) else "—")
    c3.metric("Evolução", f"{prof['evolucao']:.1f}" if pd.notna(prof.get("evolucao")) else "—")
    c4.metric("Consistência", f"{prof['consistencia']:.1f}" if pd.notna(prof.get("consistencia")) else "—")
    c5.metric("Perfil", str(prof.get("perfil", "—")))

    if prof.get("incompleto"):
        st.warning(f"**Incompleto:** {prof.get('motivo_incompleto', 'sem motivo informado')}")

st.markdown("### Indicadores por ano")
st.caption(
    "As notas E (Ensino), P (Pesquisa) e X (Extensão), o perfil e o score final são "
    "calculados pelo Davi (D04–D06). Abaixo estão os indicadores brutos que as "
    "alimentam."
)

frames = []
for nome, df_ano in (("Ensino", ensino), ("Pesquisa", pesquisa), ("Extensão", extensao)):
    if df_ano is None:
        continue
    sub = df_ano[df_ano["siape"] == siape_sel].copy()
    if sub.empty:
        continue
    sub = sub.rename(columns={"ano": "Ano"})
    sub["Dimensão"] = nome
    frames.append(sub)

if frames:
    tabela = pd.concat(frames, ignore_index=True)
    tabela = tabela.sort_values(["Ano", "Dimensão"])
    st.dataframe(
        tabela.drop(columns=["siape"], errors="ignore"),
        hide_index=True,
        width="stretch",
    )
else:
    st.info("Nenhum indicador por ano disponível para este professor ainda.")

# --- Indicadores ausentes ---
st.markdown("### Indicadores ausentes")
if pesquisa is not None:
    sub = pesquisa[pesquisa["siape"] == siape_sel]
    motivos = sub["motivo_ausencia_pesquisa"].dropna().unique().tolist()
else:
    motivos = []
if not motivos:
    st.write("— nenhum indicador de Pesquisa ausente registrado —")
else:
    for m in motivos:
        st.write(f"- {m}")

st.caption("Fontes: " + ", ".join(
    f"{n} ({source(n)})"
    for n in ("elegiveis", "scores", "ensino_ano", "pesquisa_ano", "extensao_ano")
))
