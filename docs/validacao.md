# Validação e síntese da curadoria — `score-v1`

Resultados medidos em 01/12/2026 com os Parquets do contrato e os brutos do portal (recorte 2017–2019).
Os relatórios são gerados nesta ordem e gravados em `data/processed/curadoria/`. Execute os ETLs e `python -m src.score.pipeline` antes deles; `validation` usa os Parquets de score e os relatórios de Ensino e Pesquisa/Extensão da mesma execução.

```bash
python -m src.population.population_report  # funil, elegíveis sem centro e viés de sobrevivência
python -m src.score.validation    # perdas de vínculo, cobertura, motivos de incompletude, amostras, síntese
python -m src.score.sensitivity   # correlações, pesos finais, redistribuição de 2019
```

### O que faz parte da entrega

| Artefatos | Uso no projeto | Disponibilidade |
|---|---|---|
| Oito Parquets do contrato (`elegiveis`, ponte, três ETLs anuais, `notas_ano`, `perfis`, `scores`) | Alimentam banco e interface; permitem recalcular e conferir o ranking | Versionados |
| 13 CSVs de `curadoria/`, `relatorio_alan.json`, `extensao_tipos_situacoes.csv` e os relatórios de Ensino já versionados | Comprovam funil, perdas, cobertura, amostras, score e sensibilidade descritos aqui | Versionados por lista explícita no `.gitignore` |
| Brutos em `data/raw/`, mocks, inventário de Alan e listas nominais de curadoria | Permitem refazer ou investigar a análise; não são necessários para abrir o ranking a partir dos Parquets entregues | Locais; brutos fora do Git, com origem e hash em `registro_coleta.csv` |

`kmeans_escolha_k.csv` é gerado por `src.score.pipeline`. `relatorio_alan.json` e `extensao_tipos_situacoes.csv` vêm de `src.etl.pipeline_alan`. As listas nominais `elegiveis_sem_centro.csv` e `sairam_da_ufrn.csv` vêm de `src.population.population_report`; `extensao_nomes_ambiguos.csv` vem de `src.etl.pipeline_alan` e permanece local. Os dados brutos são necessários para **regenerar** os Parquets, conforme o manifesto de coleta.

## 1. População

| Etapa | Restantes |
|---|---:|
| Docentes no cadastro atual | 2.865 |
| Professor efetivo (magistério superior ou EBTT) | 2.420 |
| Admitidos antes de 01/01/2017 | 1.741 |
| Ao menos uma turma de graduação em 2017–2019 | **1.642** |

- **Quem conta como docente:** efetivos do magistério superior e do Ensino Básico, Técnico e Tecnológico (EBTT) que deram aula de graduação. Os EBTT são 87 dos 1.642, concentrados na Escola de Música (29), na Escola de Saúde (24), no IMD (14) e na EAJ (13). Substitutos, temporários e visitantes não passam nos outros filtros (admissão antes de 2017 e turma de graduação) em nenhum dos dois cadastros.
- 27 elegíveis sem centro; a lotação é a de 2026.
- **Viés de sobrevivência:** pelo cadastro de 02/2019, 2.028 docentes seriam elegíveis e 393 (19,4%) saíram da UFRN. Nenhum deles tem produção na base de indicadores, então ficam fora.

## 2. Perdas e limpeza por base

**Ensino** (`relatorio_bia_ensino.json`):

- Turmas: 52.158 no período, 28.080 válidas depois dos filtros (graduação, consolidada, presencial, disciplina/módulo, sem TCC/estágio, ≥ 5 alunos).
- Matrículas: 4.133.991 linhas lidas, das quais 2.915.719 se repetiam por unidade avaliativa. Foram deduplicadas por `(id_turma, discente)`.
- Avaliação: 51.436 linhas no período. 646 ficaram sem ponte, 19.510 eram de docentes fora da população e 3.974 de turmas fora dos filtros.

**Pesquisa:**

- Produção: 21 linhas de docentes fora da base de indicadores ficaram com produção nula (não zero). 265 linhas foram cortadas no teto 100. 189 linhas usaram o P95 da UFRN por serem de centro pequeno (< 20 elegíveis) ou sem centro.
- Projetos de pesquisa de 2019 são nulos para todos, por ausência estrutural da fonte: 1.642 linhas.

**Ids de Pesquisa que não ligam a um elegível** (`perdas_vinculo_pesquisa.csv`). Os projetos considerados são os ativos em 2017–2018; os bolsistas, os de IC/IT de 2017–2019.

| Fonte | Ids | Ligados | Fora da população | Empate na ponte | Sem vínculo |
|---|---:|---:|---:|---:|---:|
| Coordenadores de projeto | 1.246 | 919 | 285 | 7 | 35 |
| Orientadores de IC | 1.226 | 883 | 320 | 1 | 22 |

"Fora da população" significa que o id tem `siape` conhecido (pela ponte ou pelo cadastro de 2019), mas o docente não é elegível: técnico, admitido depois de 2016 ou que saiu. A perda real de vínculo é de 42 coordenadores e 23 orientadores.

**Extensão:**

- Deduplicação por `id_atividade`: havia 9.754 repetições, uma por local de realização.
- Situações contadas: concluída, pendente de relatório, em execução, aprovada com ou sem recursos e reconsideração aprovada. Ficam fora `REMOVIDA`, `PROJETO CANCELADO`, `NÃO APROVADA`, as propostas devolvidas, as submetidas e as que aguardam aprovação.
- Todos os tipos contam (evento, projeto, curso, produto, programa). Eventos são 48% das 7.070 ações contadas (`extensao_tipos_situacoes.csv`).
- 6 linhas ficaram nulas por nome homônimo no cadastro.
- Há um valor extremo de 35 ações num ano; a normalização pelo P95 o limita.

**Contrato:** os três ETLs têm 4.926 linhas (1.642 × 3), sem `(siape, ano)` duplicado.

## 3. Cobertura e incompletude

- 1.368 docentes entram no ranking e 274 ficam incompletos (`motivos_incompleto.csv`):
  - 272 têm peso preenchido 55 < 75 em algum ano. Quase sempre é Ensino sem taxa por ter menos de 2 turmas válidas.
  - 4 ficam sem perfil.
  - 2 ficam sem nota de Extensão (homônimos).
- **EBTT:** 38 dos 87 entram no ranking (melhor posição 56ª); 49 ficam incompletos. Quase sempre falta graduação em algum ano, porque parte da carga deles é no ensino técnico, que a base não cobre. Exemplo: siape 1375337 (EAJ) só começou a dar turmas de graduação em 2018.1. Ele aparece na lista com o motivo "2017: peso preenchido 55 < 75".
- **Efeito da inclusão nos 1.555 magistério superior:** nenhum entrou ou saiu do ranking, o top 10 é o mesmo, o Spearman do score antigo contra o novo é 0,997 e 6 mudaram de perfil.
- Cobertura do ranking por centro em 2019 (`cobertura_ano_centro.csv`): de 70% (CE) a 98% (IQ) na maioria dos centros com 20 ou mais elegíveis. A exceção é a EMUFRN, com 7 de 34: seus EBTT raramente têm graduação nos 3 anos. Nos menores e sem centro: STI, NEI/CE e SEDIS 0 de 1, sem centro 15 de 27, ES/UFRN 15 de 24, IPP 9 de 14, IH 5 de 5.

## 4. Perfis

| k | Silhouette | Menor grupo | ARI com outra semente |
|---:|---:|---:|---:|
| 2 | 0,414 | 551 | 1,000 |
| **3** | **0,443** | 433 | 0,998 |
| 4 | 0,403 | 249 | 0,998 |
| 5 | 0,404 | 253 | 0,897 |
| 6 | 0,424 | 191 | 1,000 |

`k = 3` tem o maior silhouette, todos os grupos com 10 ou mais docentes, e é quase idêntico com outra semente (ARI 0,998).

| Perfil | Rótulo | Centroide E / P / X | Docentes no treino |
|---|---|---|---:|
| P1 | Ensino | 0,84 / 0,10 / 0,07 | 466 |
| P2 | Pesquisa | 0,47 / 0,44 / 0,09 | 433 |
| P3 | Extensão | 0,39 / 0,19 / 0,42 | 469 |

## 5. Correlação entre indicadores (Spearman, `siape × ano`)

- Aprovação e reprovação: −0,93; aprovação e trancamento: −0,78. As três taxas medem quase a mesma coisa e juntas pesam 20%.
- Produção, projetos de pesquisa e bolsistas: de 0,29 a 0,52. Estão relacionados, mas cada um traz informação própria.
- Avaliação dos alunos quase não se correlaciona com os outros indicadores: no máximo 0,25 em módulo, com aprovação e reprovação.
- Entre dimensões, a correlação fica abaixo de 0,20: Ensino, Pesquisa e Extensão são eixos diferentes.

## 6. Sensibilidade

**Pesos finais (Destaque / Evolução / Consistência)**, comparados com 50/30/20:

| Pesos | Top 10 em comum | Spearman do score |
|---|---:|---:|
| 40/40/20 | 7 | 0,966 |
| 60/20/20 | 7 | 0,976 |

O score médio fica em 57,68 nos três conjuntos, porque Destaque e Evolução são percentis com média de cerca de 50. Os perfis não mudam com esses pesos, já que vêm antes do score.

**2019 com contra sem redistribuição do peso de projetos de pesquisa.** "Sem" significa que projetos entram como 0 e os 10% ficam no denominador de P.

| Métrica | Valor |
|---|---:|
| `k` com e sem | 3 e 3 |
| Docentes com perfil diferente | 36 de 1.642 |
| Top 10 em comum | 7 |
| Spearman da Evolução | 0,984 |
| Spearman da Consistência | 0,940 |
| Média de P em 2019 | 21,25 com, 15,16 sem |

Sem redistribuir, P cai em 2019 para todos, proporcionalmente à própria nota. A queda de 6 pontos aparece como piora em 2019, e por isso a Consistência muda mais. Com redistribuição, a média de P cai de 24,3 (2017) para 21,2 (2019), por dois motivos:

- Cerca de 1,7 ponto é composição. Projetos tinham média normalizada de 28,5, acima de produção (25,8) e bolsistas (17,6); calculado sem projetos, 2017 daria 22,6.
- Cerca de 1,3 ponto é queda real de bolsistas (17,6 → 15,2).

**No topo, a ordem muda:** as duas regras têm 7 docentes em comum no top 10. O 1º tinha 0 projetos em 2017–2018, um zero que deixa de pesar em P em 2019. Como os 10 primeiros estão entre 92,50 e 93,70 pontos de score, o top 10 deve ser apresentado como grupo, não como ordem exata.

## 7. Amostras conferidas na fonte

`amostras_conferidas.csv` recalcula, direto dos brutos, produção normalizada, projetos, bolsistas e ações de extensão de 5 docentes em 3 anos (60 valores). Os docentes são o 1º do ranking, a mediana do ranking, um incompleto, quem mais orientou IC e quem mais coordenou extensão. **Não houve divergência.** O teste `tests/test_validation.py` repete a conferência. A amostra de Ensino (siape 1012850, 2017) está em `relatorio_bia_ensino.json`.

`conferencia_score.csv` refaz, a partir de `notas_ano`, a média, a inclinação, a Consistência, o Destaque, a Evolução, o score e a posição dos 1.368 docentes do ranking. Não há divergência além do arredondamento das notas a 2 casas: até 0,01 nos valores diretos, 0,013 na Consistência e 0,44 nos percentis. A conferência também verifica duas regras: todos os docentes do ranking têm os 3 anos completos, e os 274 incompletos ficam sem score e posição, mas com motivo. O 1º colocado está calculado à mão em `metodologia_score.md` (seção 8).

## 8. Limitações para a apresentação

- O ranking é um retrato de 2017–2019 a partir do cadastro atual: 19,4% dos elegíveis de 2019 saíram e não aparecem.
- Só a graduação é medida. Para os EBTT, a parte do ensino técnico fica de fora, e por isso a maioria deles fica incompleta.
- A lotação é a de 2026, não a do período.
- Não há projetos de pesquisa com coordenador confiável em 2019; o peso é redistribuído dentro de Pesquisa.
- A avaliação dos alunos tem efeito teto (mediana 9,6 de 10). Por isso é normalizada por percentil.
- As três taxas de Ensino são fortemente correlacionadas.
- Extensão é ligada por nome único; homônimos ficam nulos.
- O score mede atuação registrada nos sistemas, não competência docente.
