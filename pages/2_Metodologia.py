"""Interface Streamlit — Metodologia e limitações (T20)."""
import streamlit as st

st.set_page_config(page_title="Metodologia", page_icon="📐", layout="wide")

st.title("Metodologia e limitações")

st.markdown("""
## O que o ranking mede

O ranking combina, por professor e por ano, três dimensões — **Ensino**,
**Pesquisa** e **Extensão** — em uma nota (0–100) por dimensão, agrupa os
professores em **perfis** (K-Means) e calcula um score final a partir de três
componentes:

| Componente | Peso |
|---|---:|
| Destaque no perfil | 50% |
| Evolução | 30% |
| Consistência | 20% |

## Recorte

**2014, 2015 e 2016** — o maior intervalo de três anos civis completos em que
todas as bases existem ao mesmo tempo. O ranking é um **retrato da UFRN em
2014–2016**.

## Indicadores por dimensão

- **Ensino:** avaliação dos alunos, aprovação, trancamento (inverso),
  reprovação (inverso) e projetos de ensino.
- **Pesquisa:** produção científica (substitui o Lattes), projetos de pesquisa
  coordenados e bolsistas de IC distintos.
- **Extensão:** ações de extensão coordenadas.

A **produção científica** é a soma de `quantidade × pontos` por tipo de item
(periódico Qualis vale mais que resumo em evento), normalizada pelo **P95 do
centro** do professor e limitada a 100.

## Limitações

- O ranking mede **atuação registrada nos sistemas**, não a competência do professor.
- Reprovação alta não significa professor ruim.
- A avaliação dos alunos é muito concentrada no topo (mediana ≈ 9,6/10) e
  diferencia pouco.
- O cadastro é de 2018: quem saiu da UFRN antes disso não aparece
  (viés de sobrevivência).
- A produção vem dos indicadores do SIGAA, não do Lattes; quem não está na
  lista tem produção **ausente**, não zero.
- Turmas EAD ficam de fora (não dá para classificá-las).
- Coordenação de curso ficou fora do score (a base é um retrato de 2018).
""")
