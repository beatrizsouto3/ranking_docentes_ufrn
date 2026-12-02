"""Tela de metodologia e limitações do ranking."""
import streamlit as st

st.set_page_config(page_title="Metodologia", page_icon="📐", layout="wide")

st.title("Metodologia e limitações")

st.markdown("""
## O que o ranking mede

O ranking combina, por docente e por ano, três dimensões — **Ensino**,
**Pesquisa** e **Extensão** — em uma nota (0–100) por dimensão, agrupa os
docentes em **perfis** (K-Means) e calcula um score final a partir de três
componentes:

| Componente | Peso |
|---|---:|
| Destaque no perfil | 50% |
| Evolução | 30% |
| Consistência | 20% |

> O score é um retrato da **atuação registrada nos sistemas**, não uma medida de
> competência docente.

## Recorte

**2017, 2018 e 2019.** O ranking é um retrato histórico da UFRN nesse período.
O cadastro atual não inclui todos os docentes que saíram depois de 2019 — há um
viés de sobrevivência que é medido e relatado.

## Indicadores por dimensão

- **Ensino (50%):** avaliação dos alunos (25%), aprovação (10%), trancamento
  inverso (5%), reprovação inversa (5%) e projetos de ensino (5%).
- **Pesquisa (35%):** produção científica (15%), projetos de pesquisa
  coordenados (10%) e bolsistas de IC distintos (10%).
- **Extensão (15%):** ações de extensão coordenadas (15%).

A **produção científica** é a soma de `quantidade × pontos` por tipo de item
(periódico Qualis vale mais que resumo em evento), normalizada pelo **P95 do
centro** do docente e limitada a 100. Centros com menos de 20 docentes elegíveis
e docentes sem centro usam o **P95 da UFRN** no ano, porque um percentil
calculado sobre 1–5 pessoas não tem sentido.

## Redistribuição de 2019

A cópia de projetos de pesquisa com coordenador confiável cobre apenas
**2017–2018**; em 2019 `projetos_pesquisa` fica nulo para todos. O peso de 10%
dos projetos é redistribuído em 2019 **dentro de Pesquisa** para produção e
bolsistas na proporção original 15:10 — os pesos efetivos daquele ano ficam 21%
e 14%, mantendo Pesquisa em 35%.

## Limitações

- O ranking mede **atuação registrada**, não competência do professor.
- Reprovação alta não significa professor ruim.
- A avaliação dos alunos é muito concentrada no topo (mediana ≈ 9,6/10) e
  diferencia pouco.
- A fonte de avaliação informa o tamanho da turma (`qtd_discentes`), sem uma
  contagem separada de respostas. Adotamos a premissa de participação integral
  definida pelo grupo, com base na exigência de avaliação para rematrícula na
  UFRN. Assim, `n_respondentes` é uma estimativa igual à soma de
  `qtd_discentes`, não uma contagem medida diretamente. Não aplicamos um
  mínimo anual de respondentes à média da avaliação.
- A produção vem dos indicadores do SIGAA; quem não está na lista tem produção
  **ausente**, não zero.
- Bolsistas e projetos dependem da ponte `id_docente → siape` (validação de
  vínculo); perdas de vínculo são relatadas.
- Extensão liga o coordenador por nome normalizado **apenas quando único** no
  cadastro; nomes ambíguos ficam sem vínculo.
""")
