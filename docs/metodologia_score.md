# Metodologia do score — versão `score-v1`

*Especificação da T05 (D04 do plano). O código em `src/score/` segue este texto, e `tests/test_score.py` confere os exemplos 1 a 6 abaixo.*

Execução: `python -m src.score.pipeline` lê `ensino_ano`, `pesquisa_ano` e `extensao_ano` de `data/processed/` e grava `notas_ano.parquet`, `perfis.parquet`, `scores.parquet` e `curadoria/kmeans_escolha_k.csv`. Para testar com os mocks: `--input-dir data/processed/mock --output-dir <outra pasta>`.

```text
ETLs (siape × ano) ─► 1. normalização 0–100 ─► 2. notas E/P/X/A por ano ─► notas_ano
                                                     │
                                  3. K-Means nas proporções E/P/X ─► perfis
                                                     │
                     4. Destaque, Evolução, Consistência ─► 5. score e posição ─► scores
```

## 1. Normalização dos indicadores (0–100, direção positiva)

**Grupo de comparação.** Cada indicador é normalizado no **centro × ano**. Quando o centro tem menos de **20** docentes com valor naquele indicador e ano (STI, IH, EMUFRN, IPP, Instituto do Cérebro), ou o docente não tem centro (25 casos), a comparação é feita com a **UFRN inteira no ano**. Com 1 a 5 pessoas, um percentil ou P95 por centro não tem sentido.

| Indicadores | Método | Por quê |
|---|---|---|
| `avaliacao`, `aprovacao`, `trancamento`, `reprovacao` (taxas) | Percentil com empates pela posição média: `100 × (rank médio − 1)/(n − 1)`; `n < 2` fica nulo | A avaliação tem efeito teto (mediana 9,6 em 10): `nota × 10` daria ~96 para quase todos. O percentil separa quem está no topo e não é afetado por extremos. |
| `projetos_ensino`, `projetos_pesquisa`, `bolsistas_ic`, `acoes_extensao` (contagens) | `min(100, 100 × valor / P95 do grupo)`; se P95 = 0, usa o máximo; se o grupo todo for zero, todos ficam com 0 | A maioria tem zero. No percentil com empates, quem tem zero ficaria com ~35–40 pontos; com o P95, **zero observado continua 0**, o que importa para as proporções dos perfis. É a mesma regra da produção (seção 2.2 do plano). |
| `producao` | Já chega 0–100 do ETL de Pesquisa (pontos ÷ P95 do centro/ano, limitado a 100); só é limitada a 0–100 aqui | Evita normalizar duas vezes. |

**Inversão.** Trancamento e reprovação entram como `100 − valor normalizado`, depois da normalização.

**Nulo não vira zero.** Indicador nulo continua nulo depois da normalização e não entra na conta da dimensão (seção 2).

> **Exemplo 1 — percentil.** Avaliações `9,0 · 9,5 · 9,5 · 10,0` no grupo: ranks médios 1 · 2,5 · 2,5 · 4; com `n = 4`, os percentis são **0 · 50 · 50 · 100**. Trancamentos `0 · 0,05 · 0,10` viram percentis 0 · 50 · 100 e, invertidos, **100 · 50 · 0**.
>
> **Exemplo 2 — P95.** Bolsistas `0 · 0 · 1 · 2 · 5`: P95 (interpolação linear) = `2 + 0,8 × (5 − 2)` = 4,4. Notas: **0 · 0 · 22,73 · 45,45 · 100** (5/4,4 passa de 100 e é limitado).

## 2. Notas anuais E, P, X e A (`notas_ano`)

**Nota da dimensão** = soma dos indicadores normalizados × peso global, dividida pela soma dos pesos **dos indicadores presentes** naquele docente e ano. Com tudo presente, o divisor é o subtotal da dimensão (50, 35, 15), como no plano. Quando falta um indicador, o peso dele é redistribuído só para aquele docente, na proporção dos pesos dos outros da mesma dimensão.

**Projetos de pesquisa em 2019 (ausência estrutural).** O código trata como estrutural o indicador que está nulo para **todos** os docentes no ano, o que hoje só acontece com `projetos_pesquisa` em 2019. A regra de redistribuição é a mesma, então os 10% vão para produção e bolsistas na proporção 15:10: pesos efetivos de **21% e 14%**, e Pesquisa continua com 35%. A diferença em relação a uma ausência individual é que a estrutural **não reduz o peso preenchido**.

**Nota anual** `A = 0,50 × E + 0,35 × P + 0,15 × X`, calculada só quando as três dimensões existem.

**Peso preenchido** = soma dos pesos globais dos indicadores presentes, mais os de ausência estrutural (0 a 100).

**Ano incompleto** (`incompleto_ano`) quando o peso preenchido é **< 75** (`min_filled_weight` do YAML) **ou** falta alguma dimensão. Na prática: sem avaliação (25) o ano ainda fecha com 75; sem avaliação e sem produção (60), não fecha. Extensão tem um indicador só, então sem ações de extensão o ano fica sem X e é incompleto.

> **Exemplo 3 — ano completo.** Normalizados: avaliação 80, aprovação 60, trancamento (já invertido) 90, reprovação (já invertida) 70, projetos de ensino 0; produção 40, projetos de pesquisa 50, bolsistas 20; extensão 30.
> - `E = (25×80 + 10×60 + 5×90 + 5×70 + 5×0) / 50 = 3.400 / 50 =` **68**
> - `P = (15×40 + 10×50 + 10×20) / 35 = 1.300 / 35 =` **37,14**
> - `X =` **30**
> - `A = 0,50×68 + 0,35×37,14 + 0,15×30 = 34 + 13 + 4,5 =` **51,5**; peso preenchido 100.
>
> **Exemplo 4 — mesmo docente em 2019.** Sem projetos de pesquisa (estrutural): `P = (15×40 + 10×20) / 25 = 0,60×40 + 0,40×20 =` **32**; `A = 34 + 0,35×32 + 4,5 =` **49,7**; peso preenchido continua **100**.
>
> **Exemplo 5 — ausência individual.** Sem avaliação e sem produção: `E = (10×60 + 5×90 + 5×70 + 5×0) / 25 = 56`; peso preenchido `100 − 25 − 15 = 60 < 75` → **ano incompleto**, motivo `peso preenchido 60 < 75`.

## 3. Perfis (`perfis`)

- **Atributos:** médias de E, P e X de cada docente no período, transformadas em proporções `E/(E+P+X)`, `P/(E+P+X)`, `X/(E+P+X)`. Não se usam as contribuições ponderadas (`0,50 × E`…), que espremeriam a Extensão e fariam os grupos saírem só de Ensino × Pesquisa. Soma zero deixa o docente sem perfil (indeterminado).
- **Treino:** só quem entra no ranking (três anos completos), como pede a proposta ("cobertura completa para o modelo principal"). Os demais que têm média nas três dimensões recebem o perfil do centroide mais próximo, só para exibição; continuam fora do ranking.
- **Modelo:** `KMeans(random_state=42, n_init=20)`, `k` de 2 a 6. **Escolha:** maior silhouette entre os `k` em que todos os grupos têm ≥ 10 docentes. `curadoria/kmeans_escolha_k.csv` guarda inércia (para o cotovelo), silhouette, tamanhos e o ARI contra a semente 7 (estabilidade; 1 = mesmos grupos).
- **Numeração:** P1 é o perfil com maior proporção de Ensino no centroide, P2 o seguinte, e assim por diante, para a numeração não mudar entre execuções.
- **Rótulo automático:** as dimensões em que o centroide passa a proporção média geral por mais de 0,05 ("Ensino", "Pesquisa e Extensão"); nenhuma = "Distribuído". Se dois perfis empatam no nome, entram as dimensões bem abaixo da média ("Ensino, pouca Extensão"). O rótulo é provisório: revisar ao olhar os centroides reais.
- `n_docentes` = docentes **do ranking** em cada perfil (os do treino).

## 4. Componentes do score (`scores`)

Só para quem entra no ranking. Com três anos completos, os anos também são consecutivos.

| Componente | Fórmula | Leitura |
|---|---|---|
| `media_a` | média de A nos 3 anos | Base do Destaque. |
| **Destaque (D)** | percentil de `media_a` **dentro do perfil** (fórmula da seção 1) | Posição relativa entre quem atua de forma parecida. |
| `inclinacao_a` | inclinação da reta de mínimos quadrados de A × ano (pontos por ano) | Mostrada bruta na interface. |
| **Evolução (V)** | percentil de `inclinacao_a` dentro do perfil | Percentil alto = evolução relativamente maior, não necessariamente crescimento. |
| **Consistência (C)** | `100 × (1 − desvio-padrão populacional de A / 50)`, limitado a 0–100 | Recompensa estabilidade, inclusive em nível baixo (por isso pesa só 20%). |

> **Exemplo 6.** A = 50 · 56 · 59 em 2017 · 2018 · 2019. Média 55; desvios −5 · 1 · 4.
> - Inclinação = `(−1×−5 + 0×1 + 1×4) / ((−1)² + 0² + 1²) = 9/2 =` **4,5 pontos/ano**.
> - Desvio populacional = `√((25 + 1 + 16)/3) = √14 = 3,74`; `C = 100 × (1 − 3,74/50) =` **92,52**.
> - Se, no perfil, `media_a` fosse `40 · 55 · 55 · 70` (este docente é um dos 55), `D = 100 × (2,5 − 1)/3 =` **50**.
> - Com V = 80, por exemplo: `score = 0,50×50 + 0,30×80 + 0,20×92,52 =` **67,50**.

## 5. Score, posição e incompletude

- `score = 0,50 × D + 0,30 × V + 0,20 × C` (pesos em `final_score` do YAML).
- **Posição:** ranking **denso** pelo score **sem arredondamento**, decrescente: empates exatos dividem a posição e a seguinte não pula (80, 90, 80, 70 → 2, 1, 2, 3). Não há outro critério de desempate (proposta, seção 05); a interface ordena os empatados por nome só na exibição. Os valores saem arredondados a 2 casas no Parquet.
- **Incompleto:** quem não tem os três anos completos fica com `incompleto = True`, sem `media_a`, `inclinacao_a`, D, V, C, score e posição, e com `motivo_incompleto` no formato `2018: peso preenchido 55 < 75; 2019: sem nota de Extensão`, mais `sem perfil (…)` quando também não há perfil.

## 6. Decisões que diferem da proposta (e por quê)

| Proposta | `score-v1` | Motivo |
|---|---|---|
| `A = (E + P + X)/3` | `A = 0,50E + 0,35P + 0,15X` | O plano (seção 2.1) fixa os pesos globais 50/35/15; com a média simples eles não teriam efeito. |
| Percentil para todos os indicadores | Percentil para taxas; P95 para contagens | Contagens com maioria de zeros: o percentil daria pontos a quem tem zero e distorceria os perfis. |
| Normalização por indicador e ano | Por centro × ano, com UFRN × ano quando o centro tem < 20 valores | Plano (D04 e A02): comparar com a própria área sem usar grupos de 1 a 5 pessoas. |

## 7. Limitações que afetam o score

- O [dicionário de avaliação da UFRN](https://dados.ufrn.br/dataset/avaliacoes-de-docencia/resource/781c88a6-80c9-4591-b626-3015501e33a5) define `qtd_discentes` como quantidade de discentes da turma. Um [relatório da CPA/UFRN](https://sigaa.ufrn.br/sigaa/downloadArquivoPublico?idProducao=17432902&key=bd0a31df8209becc5da796601c54b75d) afirma que a rematrícula depende da avaliação e descreve participação de todos os alunos. Por decisão do grupo, o ETL assume participação integral em 2017–2019: usa `qtd_discentes` para ponderar as médias, aplica o mínimo de 10 à soma e publica essa soma como `n_respondentes` estimado. O CSV não oferece contagem independente de respostas para testar a premissa.
- Percentis e P95 são posições relativas no ano: uma Evolução alta não prova aumento absoluto de produção.
- Projetos de pesquisa em 2019: com os dados reais de Pesquisa (medido em 01/12), a média de P cai de 24,3 (2017) para 21,2 (2019). Cerca de 1,7 ponto vem da redistribuição (projetos tinham média normalizada 28,5, acima de produção, 25,8, e bolsistas, 17,6; sem projetos, 2017 daria 22,6) e cerca de 1,3 de uma queda real de bolsistas (17,6 → 15,2). A parte estrutural muda a inclinação de quem tinha muitos ou nenhum projeto em 2017–2018. Como V é percentil **dentro do perfil**, o efeito médio é pequeno, mas reordena o topo (seção 8).
- A lotação usada para o grupo de comparação é a de 2026, não a de 2017–2019.
- Professores EBTT entram na população, mas só a graduação é medida. Sem o ensino técnico, 49 dos 87 ficam incompletos por falta de turma de graduação em algum ano.

## 8. Resultados com os dados reais (01/12/2026)

Validação completa em [`validacao.md`](validacao.md); os números abaixo saem de `python -m src.score.pipeline`, `python -m src.score.validation` e `python -m src.score.sensitivity`.

- **População:** 1.642 elegíveis, efetivos do magistério superior (1.555) e EBTT (87) com turma de graduação.
- **`k = 3`**: maior silhouette (0,441) entre os `k` com todos os grupos ≥ 10. O menor grupo tem 421 docentes, e com a semente 7 os grupos saem iguais (ARI 1,0).
- **Rótulos revisados:** os automáticos descrevem bem os centroides e ficam como estão. O Ensino tem proporção alta nos três perfis (≥ 0,39) porque as notas de Ensino são as maiores (média de E de 43 contra 21–24 de P e 21–23 de X).

  | Perfil | Rótulo | E / P / X (proporções) | Docentes no treino |
  |---|---|---|---:|
  | P1 | Ensino | 0,84 / 0,10 / 0,07 | 463 |
  | P2 | Pesquisa | 0,47 / 0,44 / 0,09 | 421 |
  | P3 | Extensão | 0,39 / 0,19 / 0,42 | 466 |

- **Ranking:** 1.350 docentes; 292 incompletos (290 com peso preenchido 55 < 75, quase sempre Ensino com menos de 2 turmas válidas; 4 sem perfil; 2 sem Extensão por homônimo).
- **Conferência:** média, inclinação, Consistência, Destaque, Evolução, score e posição foram refeitos a partir de `notas_ano` para os 1.350, sem divergência além do arredondamento (`curadoria/conferencia_score.csv`).

> **Exemplo real — 1º colocado (siape 1752367, perfil P1).** A = 40,92 · 39,38 · 53,45.
> - Média 44,58; inclinação `(−1 × −3,66 + 0 + 1 × 8,87)/2 =` **6,26 pontos/ano**; desvio populacional 6,30, `C = 100 × (1 − 6,30/50) =` **87,40**.
> - No P1, D = **95,67** e V = **94,37**: `score = 0,50 × 95,67 + 0,30 × 94,37 + 0,20 × 87,40 =` **93,63**.
> - A subida de 2019 vem da Pesquisa (P 17,7 → 47,2): em 2017–2018 ele tinha 0 projetos, um zero que pesava 10/35 de P; em 2019 o indicador some e o peso vai para produção e bolsistas. Sem redistribuição ele cairia para 14º.

- **Efeito da redistribuição de 2019:** sem ela, a média de P em 2019 cai de 21,2 para 15,2, mas a Evolução média dos docentes com e sem projeto em 2017–2018 muda menos de 1 ponto. No topo o efeito pesa: 6 do top 10 se mantêm e o 1º vira 14º. Os 10 primeiros estão dentro de 1,3 ponto de score (92,31 a 93,63), então o top 10 deve ser lido como um grupo, não como uma ordem exata.
