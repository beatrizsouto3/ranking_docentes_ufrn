# Validação e síntese da curadoria — `score-v1`

Resultados medidos em 01/12/2026 com os Parquets do contrato e os brutos do portal (recorte 2017–2019).
Tudo aqui sai de dois comandos, que gravam as tabelas em `data/processed/curadoria/`:

```bash
python -m src.score.validation    # perdas de vínculo, cobertura, motivos de incompletude, amostras, síntese
python -m src.score.sensitivity   # correlações, pesos finais, redistribuição de 2019
```

## 1. População

| Etapa | Restantes |
|---|---:|
| Docentes no cadastro atual | 2.865 |
| Magistério superior | 2.207 |
| Admitidos antes de 01/01/2017 | 1.592 |
| Ao menos uma turma de graduação em 2017–2019 | **1.555** |

- 25 elegíveis sem centro; a lotação é a de 2026.
- **Viés de sobrevivência:** pelo cadastro de 02/2019, 1.927 docentes seriam elegíveis e 378 (19,6%) saíram da UFRN. Nenhum deles tem produção na base de indicadores, então ficam fora.

## 2. Perdas e limpeza por base

**Ensino** (`relatorio_bia_ensino.json`):

- Turmas: 52.158 no período, 28.080 válidas depois dos filtros (graduação, consolidada, presencial, disciplina/módulo, sem TCC/estágio, ≥ 5 alunos).
- Matrículas: 4.133.991 linhas lidas, das quais 2.915.719 se repetiam por unidade avaliativa. Foram deduplicadas por `(id_turma, discente)`.
- Avaliação: 51.436 linhas no período. 646 ficaram sem ponte, 20.109 eram de docentes fora da população e 3.944 de turmas fora dos filtros.

**Pesquisa:**

- Produção: 18 linhas de docentes fora da base de indicadores ficaram com produção nula (não zero). 247 linhas foram cortadas no teto 100. 192 linhas usaram o P95 da UFRN por serem de centro pequeno (< 20 elegíveis) ou sem centro.
- Projetos de pesquisa de 2019 são nulos para todos, por ausência estrutural da fonte: 1.555 linhas.

**Ids de Pesquisa que não ligam a um elegível** (`perdas_vinculo_pesquisa.csv`). Os projetos considerados são os ativos em 2017–2018; os bolsistas, os de IC/IT de 2017–2019.

| Fonte | Ids | Ligados | Fora da população | Empate na ponte | Sem vínculo |
|---|---:|---:|---:|---:|---:|
| Coordenadores de projeto | 1.246 | 883 | 324 | 7 | 32 |
| Orientadores de IC | 1.226 | 845 | 361 | 1 | 19 |

"Fora da população" significa que o id tem `siape` conhecido (pela ponte ou pelo cadastro de 2019), mas o docente não é elegível: técnico, admitido depois de 2016 ou que saiu. A perda real de vínculo é de 39 coordenadores e 20 orientadores.

**Extensão:**

- Deduplicação por `id_atividade`: havia 9.754 repetições, uma por local de realização.
- Situações contadas: concluída, pendente de relatório, em execução, aprovada com ou sem recursos e reconsideração aprovada. Ficam fora `REMOVIDA`, `PROJETO CANCELADO`, `NÃO APROVADA`, as propostas devolvidas, as submetidas e as que aguardam aprovação.
- Todos os tipos contam (evento, projeto, curso, produto, programa). Eventos são 48% das 7.070 ações contadas (`extensao_tipos_situacoes.csv`).
- 6 linhas ficaram nulas por nome homônimo no cadastro.
- Há um valor extremo de 35 ações num ano; a normalização pelo P95 o limita.

**Contrato:** os três ETLs têm 4.665 linhas (1.555 × 3), sem `(siape, ano)` duplicado.

## 3. Cobertura e incompletude

- 1.312 docentes entram no ranking e 243 ficam incompletos (`motivos_incompleto.csv`):
  - 241 têm peso preenchido 55 < 75 em algum ano. Quase sempre é Ensino sem taxa por ter menos de 2 turmas válidas, muitas vezes também sem avaliação.
  - 3 ficam sem perfil.
  - 2 ficam sem nota de Extensão (homônimos).
- Cobertura do ranking por centro em 2019 (`cobertura_ano_centro.csv`): de 70% (CE) a 98% (IQ) nos centros com 20 ou mais elegíveis. Nos centros pequenos e sem centro: STI 0 de 1, sem centro 14 de 25, EMUFRN 3 de 5, IPP 9 de 14, IH 5 de 5.

## 4. Perfis

| k | Silhouette | Menor grupo | ARI com outra semente |
|---:|---:|---:|---:|
| 2 | 0,414 | 527 | 1,000 |
| **3** | **0,444** | 416 | 1,000 |
| 4 | 0,405 | 234 | 0,983 |
| 5 | 0,410 | 239 | 0,983 |
| 6 | 0,421 | 190 | 1,000 |

`k = 3` tem o maior silhouette, todos os grupos com 10 ou mais docentes, e se mantém igual com outra semente (ARI 1,0).

| Perfil | Rótulo | Centroide E / P / X | Docentes no treino |
|---|---|---|---:|
| P1 | Ensino | 0,84 / 0,10 / 0,06 | 445 |
| P2 | Pesquisa | 0,47 / 0,44 / 0,09 | 416 |
| P3 | Extensão | 0,39 / 0,19 / 0,42 | 451 |

## 5. Correlação entre indicadores (Spearman, `siape × ano`)

- Aprovação e reprovação: −0,93; aprovação e trancamento: −0,78. As três taxas medem quase a mesma coisa e juntas pesam 20%.
- Produção, projetos de pesquisa e bolsistas: de 0,29 a 0,52. Estão relacionados, mas cada um traz informação própria.
- Avaliação dos alunos quase não se correlaciona com os outros indicadores: no máximo 0,26 em módulo, com aprovação e reprovação.
- Entre dimensões, a correlação fica abaixo de 0,20: Ensino, Pesquisa e Extensão são eixos diferentes.

## 6. Sensibilidade

**Pesos finais (Destaque / Evolução / Consistência)**, comparados com 50/30/20:

| Pesos | Top 10 em comum | Spearman do score |
|---|---:|---:|
| 40/40/20 | 7 | 0,966 |
| 60/20/20 | 8 | 0,976 |

O score médio fica em 57,69 nos três conjuntos, porque Destaque e Evolução são percentis com média de cerca de 50. Os perfis não mudam com esses pesos, já que vêm antes do score.

**2019 com contra sem redistribuição do peso de projetos de pesquisa.** "Sem" significa que projetos entram como 0 e os 10% ficam no denominador de P.

| Métrica | Valor |
|---|---:|
| `k` com e sem | 3 e 3 |
| Docentes com perfil diferente | 31 de 1.555 |
| Top 10 em comum | 7 |
| Spearman da Evolução | 0,984 |
| Spearman da Consistência | 0,939 |
| Média de P em 2019 | 21,5 com, 15,4 sem |

Sem redistribuir, P cai em 2019 para todos, proporcionalmente à própria nota. Isso puxa a Evolução e a Consistência de quem pesquisa mais, e por isso a Consistência muda mais. Com redistribuição, a média de P em 2019 (21,5) fica perto da de 2017–2018 (24,4 e 23,9), o que sustenta a regra adotada.

## 7. Amostras conferidas na fonte

`amostras_conferidas.csv` recalcula, direto dos brutos, produção normalizada, projetos, bolsistas e ações de extensão de 5 docentes em 3 anos (60 valores). Os docentes são o 1º do ranking, a mediana do ranking, um incompleto, quem mais orientou IC e quem mais coordenou extensão. **Não houve divergência.** O teste `tests/test_validation.py` repete a conferência. A amostra de Ensino (siape 1012850, 2017) está em `relatorio_bia_ensino.json`.

## 8. Limitações para a apresentação

- O ranking é um retrato de 2017–2019 a partir do cadastro atual: 19,6% dos elegíveis de 2019 saíram e não aparecem.
- A lotação é a de 2026, não a do período.
- Não há projetos de pesquisa com coordenador confiável em 2019; o peso é redistribuído dentro de Pesquisa.
- A avaliação dos alunos tem efeito teto (mediana 9,6 de 10). Por isso é normalizada por percentil.
- As três taxas de Ensino são fortemente correlacionadas.
- Extensão é ligada por nome único; homônimos ficam nulos.
- O score mede atuação registrada nos sistemas, não competência docente.
