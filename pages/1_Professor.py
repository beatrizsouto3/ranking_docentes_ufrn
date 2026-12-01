"""Tela de detalhe do professor: score, perfil, notas E/P/X e indicadores por ano."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from src.interface.interface_data import load, source

st.set_page_config(page_title="Detalhe do professor", page_icon="👤", layout="wide")

elegiveis = load("elegiveis")
scores = load("scores")
notas = load("notas_ano")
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

# --- Notas anuais E/P/X ---
st.markdown("### Notas por ano (E, P e X)")
if notas is None:
    st.info("`notas_ano` ainda não disponível (D05).")
else:
    sub = notas[notas["siape"] == siape_sel].copy()
    if sub.empty:
        st.info("Nenhuma nota por ano para este professor.")
    else:
        visao = sub.rename(columns={
            "ano": "Ano",
            "nota_e": "Ensino (E)",
            "nota_p": "Pesquisa (P)",
            "nota_x": "Extensão (X)",
            "nota_a": "Nota anual (A)",
            "peso_preenchido": "Peso preenchido",
            "incompleto_ano": "Incompleto",
        })
        visao = visao.sort_values("Ano")
        visao["Incompleto"] = visao["Incompleto"].map({True: "⚠️ sim", False: "—"}).fillna("—")
        st.dataframe(
            visao[["Ano", "Ensino (E)", "Pesquisa (P)", "Extensão (X)", "Nota anual (A)",
                   "Peso preenchido", "Incompleto"]],
            hide_index=True,
            width="stretch",
            column_config={
                "Ensino (E)": st.column_config.NumberColumn(format="%.1f"),
                "Pesquisa (P)": st.column_config.NumberColumn(format="%.1f"),
                "Extensão (X)": st.column_config.NumberColumn(format="%.1f"),
                "Nota anual (A)": st.column_config.NumberColumn(format="%.1f"),
                "Peso preenchido": st.column_config.NumberColumn(format="%.0f"),
            },
        )

# --- Indicadores brutos por ano ---
st.markdown("### Indicadores brutos por ano")
st.caption("Valores que alimentam as notas E/P/X, antes da normalização.")
frames = []
for nome, df_ano in (("Ensino", ensino), ("Pesquisa", pesquisa), ("Extensão", extensao)):
    if df_ano is None:
        continue
    part = df_ano[df_ano["siape"] == siape_sel].copy()
    if part.empty:
        continue
    part = part.rename(columns={"ano": "Ano"})
    part["Dimensão"] = nome
    frames.append(part)

if frames:
    tabela = pd.concat(frames, ignore_index=True).sort_values(["Ano", "Dimensão"])
    st.dataframe(
        tabela.drop(columns=["siape"], errors="ignore"),
        hide_index=True,
        width="stretch",
    )
else:
    st.info("Nenhum indicador por ano disponível para este professor ainda.")

# --- Indicadores ausentes ---
st.markdown("### Indicadores ausentes")
motivos: list[str] = []
for nome, df_ano, coluna in (
    ("Pesquisa", pesquisa, "motivo_ausencia_pesquisa"),
    ("Ensino", ensino, "motivo_ausencia_ensino"),
    ("Extensão", extensao, "motivo_ausencia_extensao"),
):
    if df_ano is None or coluna not in df_ano.columns:
        continue
    sub = df_ano[df_ano["siape"] == siape_sel]
    for m in sub[coluna].dropna().unique().tolist():
        motivos.append(f"{nome}: {m}")

if not motivos:
    st.write("— nenhum indicador ausente registrado —")
else:
    for m in motivos:
        st.write(f"- {m}")

st.caption("Fontes: " + ", ".join(
    f"{n} ({source(n)})"
    for n in ("elegiveis", "scores", "notas_ano", "ensino_ano", "pesquisa_ano", "extensao_ano")
))
