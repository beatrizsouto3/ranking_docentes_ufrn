import pandas as pd

from src.etl.ensino import assemble, classify_enrollments, filter_classes, yearly_evaluation, yearly_rates


def test_matricula_conta_uma_vez_e_status_final_prevalece():
    raw = pd.DataFrame([
        ("1", "a", "INDEFERIDO"), ("1", "a", "APROVADO"), ("1", "a", "APROVADO"),
        ("1", "b", "REPROVADO POR NOTA"), ("1", "b", "REPROVADO POR FALTAS"),
        ("1", "c", "DESISTENCIA"), ("1", "d", "CANCELADO"),
        ("1", "e", "APROVADO"), ("1", "e", "TRANCADO"),
    ], columns=["id_turma", "discente", "descricao"])
    counts, diag = classify_enrollments(raw)
    row = counts.iloc[0]
    assert (row["aprovado"], row["reprovado"], row["trancamento"], row["denominador"]) == (1, 1, 1, 3)
    assert diag["pares_distintos"] == 5
    assert diag["pares_resultados_conflitantes"] == 1
    assert diag["pares_status_administrativo"] == 1


def test_turmas_compartilhadas_preservadas_sem_duplicar_matriculas():
    classes = pd.DataFrame([
        ("1", "100", "2017", "1", "GRADUAÇÃO", "CONSOLIDADA", "false", "Presencial", "10"),
        ("1", "100", "2017", "1", "GRADUAÇÃO", "CONSOLIDADA", "false", "Presencial", "10"),
        ("1", "200", "2017", "1", "GRADUAÇÃO", "CONSOLIDADA", "false", "Presencial", "10"),
        ("2", "100", "2017", "1", "GRADUAÇÃO", "CONSOLIDADA", "false", "Presencial", "11"),
    ], columns=["id_turma", "siape", "ano", "periodo", "nivel_ensino", "situacao_turma",
                "distancia", "modalidade_participantes", "id_componente_curricular"])
    components = pd.DataFrame({"id_componente": ["10", "11"], "tipo_componente": ["DISCIPLINA", "DISCIPLINA"],
                               "nome": ["CÁLCULO", "TRABALHO DE CONCLUSÃO DE CURSO"]})
    counts = pd.DataFrame({"id_turma": ["1", "2"], "aprovado": [5, 5], "reprovado": [0, 0],
                           "trancamento": [0, 0], "denominador": [5, 5]})
    valid, diag = filter_classes(classes, components, counts)
    assert set(zip(valid.id_turma, valid.siape)) == {("1", "100"), ("1", "200")}
    assert diag["pares_turma_docente_duplicados"] == 1
    rates = yearly_rates(valid)
    assert rates["aprovacao"].isna().all()  # apenas uma turma válida por docente


def test_avaliacao_usa_tamanho_da_turma_como_proxy_e_aplica_minimo_anual():
    evaluation = pd.DataFrame([
        ("10", "1", "2017", "1", "2", "10", "10"),
        ("10", "2", "2017", "1", "100", "6", "6"),
        ("20", "3", "2017", "1", "9", "10", "10"),
        ("30", "4", "2017", "1", "0", "9", "9"),
        ("10", "5", "2017", "1", "1000", "1", "1"),
    ], columns=["id_docente", "id_turma", "ano", "periodo", "qtd_discentes",
                "postura_profissional_media", "atuacao_profissional_media"])
    valid_classes = pd.DataFrame([
        ("1", "100", "2017", "1"), ("2", "100", "2017", "1"),
        ("3", "200", "2017", "1"), ("4", "300", "2017", "1"),
    ], columns=["id_turma", "siape", "ano", "periodo"])
    year, diag = yearly_evaluation(evaluation, {"10": "100", "20": "200", "30": "300"},
                                   {"100", "200", "300"}, valid_classes)
    by_siape = year.set_index("siape")
    assert abs(by_siape.loc["100", "avaliacao"] - 620 / 102) < 1e-12
    assert by_siape.loc["100", "n_respondentes"] == 102
    assert by_siape.loc["100", "n_discentes_proxy"] == 102
    assert pd.isna(by_siape.loc["200", "avaliacao"])
    assert by_siape.loc["200", "n_respondentes"] == 9
    assert by_siape.loc["200", "n_discentes_proxy"] == 9
    assert pd.isna(by_siape.loc["300", "avaliacao"])
    assert by_siape.loc["300", "n_respondentes"] == 0
    assert by_siape.loc["300", "n_discentes_proxy"] == 0
    assert not diag["limiar_dez_respondentes_verificavel"]
    assert diag["limiar_dez_proxy_aplicado"]
    assert diag["linhas_turma_fora_filtros_b02"] == 1


def test_assemble_preserva_nulos_e_zero_observado():
    eligible = pd.DataFrame({"siape": ["100"]})
    rates = pd.DataFrame({"siape": ["100"], "ano": [2017], "n_turmas_validas": [2],
                          "aprovacao": [.8], "trancamento": [.1], "reprovacao": [.1]})
    evaluation = pd.DataFrame({"siape": ["100"], "ano": [2017], "avaliacao": [9.0],
                               "n_respondentes": [20], "n_discentes_proxy": [20],
                               "n_turmas_avaliadas": [2]})
    projects = pd.DataFrame(columns=["siape", "ano", "projetos_ensino"])
    result = assemble(eligible, rates, evaluation, projects)
    assert len(result) == 3
    assert result.loc[result.ano == 2017, "projetos_ensino"].item() == 0
    assert result.loc[result.ano == 2018, "aprovacao"].isna().all()
    assert result.loc[result.ano == 2017, "n_respondentes"].item() == 20
    assert result.loc[result.ano == 2018, "n_respondentes"].isna().all()
