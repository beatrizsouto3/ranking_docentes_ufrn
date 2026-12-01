"""B02–B06: indicadores anuais de Ensino a partir dos brutos de 2017–2019.

Execução: python -m src.etl.ensino
"""
from __future__ import annotations

import json

import pandas as pd

from src.common.raw_io import PERIOD_YEARS, ROOT, SEMESTERS, read_classes, read_components, read_enrollments, read_raw, to_number
from src.etl.docentes import build_id_to_siape, load_elegiveis, load_ponte
from src.etl.entregar import outliers, test_cardinalidade, write_parquet

PROCESSED = ROOT / "data" / "processed"
CONTRACT = ["siape", "ano", "avaliacao", "aprovacao", "trancamento", "reprovacao",
            "projetos_ensino", "n_turmas_validas", "n_respondentes", "motivo_ausencia_ensino"]

STATUS = {
    "APROVADO": "aprovado", "APROVADO POR NOTA": "aprovado",
    "REPROVADO": "reprovado", "REPROVADO POR MÉDIA E POR FALTAS": "reprovado",
    "REPROVADO POR NOTA": "reprovado", "REPROVADO POR FALTAS": "reprovado",
    "REPROVADO POR NOTA E FALTA": "reprovado",
    "REPROVADO EM TODO PERÍODO LETIVO": "reprovado",
    "TRANCADO": "trancamento", "DESISTENCIA": "trancamento",
    "CANCELADO": "fora", "INDEFERIDO": "fora", "EXCLUIDA": "fora",
    "MATRICULADO": "fora", "EM ESPERA": "fora", "AGUARDANDO DEFERIMENTO": "fora",
    "TRANSFERIDO": "fora", "DISPENSADO": "fora", "CUMPRIU": "fora",
    "INCORPORADO": "fora",
}
MIN_CLASSES = 2
MIN_STUDENTS = 5
EXCLUDED_COMPONENT = r"\bTCC\b|TRABALHO DE CONCLUSÃO|\bESTÁGIO\b|\bESTAGIO\b"
EVALUATION_DICTIONARY_URL = (
    "https://dados.ufrn.br/dataset/d5723d75-7e6e-4264-82aa-b96909b69f63/"
    "resource/781c88a6-80c9-4591-b626-3015501e33a5/download/"
    "dicionario-de-dados---avaliacoes-de-docentes.pdf"
)
EVALUATION_MANDATORY_URL = (
    "https://sigaa.ufrn.br/sigaa/downloadArquivoPublico?"
    "idProducao=17432902&key=bd0a31df8209becc5da796601c54b75d"
)


def classify_enrollments(enrollments: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Uma matrícula por turma/discente, sem multiplicação por unidades avaliativas.

    Resultado terminal prevalece sobre status administrativo. Dois resultados
    terminais diferentes para a mesma matrícula são conflito e não entram na taxa.
    """
    required = ["id_turma", "discente", "descricao"]
    missing_key = enrollments[["id_turma", "discente"]].isna().any(axis=1)
    clean = enrollments.loc[~missing_key, required].copy()
    clean["categoria"] = clean["descricao"].map(STATUS)
    unknown = clean.loc[clean["categoria"].isna(), "descricao"].fillna("<nulo>").value_counts()
    if not unknown.empty:
        raise ValueError(f"Status de matrícula não classificados: {unknown.to_dict()}")

    pair = ["id_turma", "discente"]
    total_pairs = int(clean[pair].drop_duplicates().shape[0])
    terminal = clean.loc[clean["categoria"] != "fora", pair + ["categoria"]].drop_duplicates()
    category_count = terminal.groupby(pair).size()
    conflict_keys = category_count[category_count > 1].index
    valid = terminal.set_index(pair).loc[lambda x: ~x.index.isin(conflict_keys)].reset_index()
    counts = valid.groupby(["id_turma", "categoria"]).size().unstack(fill_value=0)
    for category in ("aprovado", "reprovado", "trancamento"):
        if category not in counts:
            counts[category] = 0
    counts = counts[["aprovado", "reprovado", "trancamento"]].reset_index()
    counts["denominador"] = counts[["aprovado", "reprovado", "trancamento"]].sum(axis=1)
    with_terminal = int(category_count.size)
    diag = {"linhas_lidas": len(enrollments), "linhas_sem_chave": int(missing_key.sum()),
            "pares_distintos": total_pairs, "linhas_repetidas_por_unidade": len(clean) - total_pairs,
            "pares_status_administrativo": total_pairs - with_terminal,
            "pares_resultados_conflitantes": len(conflict_keys),
            "pares_no_denominador": int(counts["denominador"].sum()),
            "status": {str(k): int(v) for k, v in clean["descricao"].value_counts().items()}}
    assert diag["pares_no_denominador"] + diag["pares_resultados_conflitantes"] + diag["pares_status_administrativo"] == total_pairs
    return counts, diag


def filter_classes(classes: pd.DataFrame, components: pd.DataFrame,
                   enrollment_counts: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Aplica os filtros de B02 sobre turma/docente; tamanho é matrícula concluída distinta."""
    df = classes.copy()
    diag = {"linhas_iniciais": len(df), "turmas_iniciais": int(df["id_turma"].nunique())}

    def keep(label: str, condition: pd.Series) -> None:
        nonlocal df
        before = len(df)
        df = df.loc[condition.fillna(False)].copy()
        diag[label] = {"removidas": before - len(df), "restantes": len(df),
                       "turmas_restantes": int(df["id_turma"].nunique())}

    keep("graduacao", df["nivel_ensino"] == "GRADUAÇÃO")
    keep("consolidada", df["situacao_turma"] == "CONSOLIDADA")
    keep("presencial", df["distancia"].str.lower().eq("false") &
         df["modalidade_participantes"].eq("Presencial"))
    component_cols = ["id_componente", "tipo_componente", "nome"]
    components = components[component_cols].drop_duplicates("id_componente")
    before_join = len(df)
    df = df.merge(components, left_on="id_componente_curricular", right_on="id_componente",
                  how="left", validate="many_to_one")
    assert len(df) == before_join
    diag["componentes_sem_vinculo"] = int(df["tipo_componente"].isna().sum())
    keep("disciplina_modulo", df["tipo_componente"].isin(["DISCIPLINA", "MÓDULO"]))
    keep("sem_tcc_estagio", ~df["nome"].str.contains(EXCLUDED_COMPONENT, case=False, regex=True, na=True))
    keep("siape_presente", df["siape"].notna())
    # A turma pode ter co-docência; a chave daqui em diante é (id_turma, siape).
    dup = int(df.duplicated(["id_turma", "siape"]).sum())
    df = df.drop_duplicates(["id_turma", "siape"])
    diag["pares_turma_docente_duplicados"] = dup
    before_join = len(df)
    df = df.merge(enrollment_counts, on="id_turma", how="left", validate="many_to_one")
    assert len(df) == before_join
    df["denominador"] = df["denominador"].fillna(0).astype(int)
    keep("minimo_cinco_alunos", df["denominador"] >= MIN_STUDENTS)
    assert not df.duplicated(["id_turma", "siape"]).any()
    return df, diag


def yearly_rates(valid_classes: pd.DataFrame) -> pd.DataFrame:
    numeric = ["aprovado", "reprovado", "trancamento", "denominador"]
    df = valid_classes.copy()
    df[numeric] = df[numeric].fillna(0).astype(int)
    df["ano"] = df["ano"].astype(int)
    grouped = df.groupby(["siape", "ano"], as_index=False).agg(
        n_turmas_validas=("id_turma", "nunique"), **{col: (col, "sum") for col in numeric})
    assert (grouped[["aprovado", "reprovado", "trancamento"]].sum(axis=1) <= grouped["denominador"]).all()
    enough = (grouped["n_turmas_validas"] >= MIN_CLASSES) & (grouped["denominador"] > 0)
    for output, count in (("aprovacao", "aprovado"), ("reprovacao", "reprovado"),
                          ("trancamento", "trancamento")):
        grouped[output] = (grouped[count] / grouped["denominador"]).where(enough)
        assert grouped[output].dropna().between(0, 1).all()
    return grouped[["siape", "ano", "n_turmas_validas", "aprovacao", "trancamento", "reprovacao"]]


def yearly_evaluation(evaluation: pd.DataFrame, id_to_siape: dict[str, str],
                      eligible_siapes: set[str], valid_classes: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    df = evaluation[evaluation["ano"].isin(map(str, PERIOD_YEARS))].copy()
    source_posture = to_number(df["postura_profissional_media"])
    source_performance = to_number(df["atuacao_profissional_media"])
    source_zero = int(((source_posture == 0) | (source_performance == 0)).sum())
    class_size_zero = int((to_number(df["qtd_discentes"]) == 0).sum())
    df["siape"] = df["id_docente"].map(id_to_siape)
    lost = int(df["siape"].isna().sum())
    outside = int((df["siape"].notna() & ~df["siape"].isin(eligible_siapes)).sum())
    df = df[df["siape"].isin(eligible_siapes)]
    before_class_filter = len(df)
    keys = ["id_turma", "siape", "ano", "periodo"]
    df = df.merge(valid_classes[keys].drop_duplicates(), on=keys, how="inner", validate="many_to_one")
    excluded_class = before_class_filter - len(df)
    # O preenchimento é obrigatório para matrícula posterior, então o tamanho
    # da turma é usado como proxy de respostas, nunca como contagem observada.
    duplicate = int(df.duplicated(["id_docente", "id_turma", "ano", "periodo"]).sum())
    df = df.drop_duplicates(["id_docente", "id_turma", "ano", "periodo"])
    posture = to_number(df["postura_profissional_media"])
    performance = to_number(df["atuacao_profissional_media"])
    zero = int(((posture == 0) | (performance == 0)).sum())
    df["media_turma"] = (posture + performance) / 2
    invalid = ~df["media_turma"].between(0, 10)
    df.loc[invalid, "media_turma"] = pd.NA
    df["peso_proxy"] = to_number(df["qtd_discentes"])
    valid_weight = df["peso_proxy"].gt(0) & df["media_turma"].notna()
    zero_weight = int((df["peso_proxy"] == 0).sum())
    df["peso_proxy"] = df["peso_proxy"].where(valid_weight, 0)
    df["soma_ponderada"] = df["media_turma"].fillna(0) * df["peso_proxy"]
    df["ano"] = df["ano"].astype(int)
    grouped = df.groupby(["siape", "ano"], as_index=False).agg(
        n_discentes_proxy=("peso_proxy", "sum"), soma_ponderada=("soma_ponderada", "sum"),
        n_turmas_avaliadas=("peso_proxy", lambda s: int((s > 0).sum())))
    grouped["avaliacao"] = (grouped["soma_ponderada"] / grouped["n_discentes_proxy"].where(
        grouped["n_discentes_proxy"] >= 10)).astype(float)
    # Decisão do grupo: a avaliação é obrigatória para rematrícula; equiparar
    # qtd_discentes (tamanho da turma) a respostas. A fonte não mede ambas em
    # colunas separadas, então o relatório registra explicitamente a premissa.
    grouped["n_respondentes"] = grouped["n_discentes_proxy"].astype("Int64")
    grouped = grouped[["siape", "ano", "avaliacao", "n_respondentes", "n_discentes_proxy",
                       "n_turmas_avaliadas"]]
    diag = {"linhas_periodo": int(evaluation["ano"].isin(map(str, PERIOD_YEARS)).sum()),
            "linhas_sem_ponte": lost, "linhas_docente_fora_populacao": outside,
            "linhas_turma_fora_filtros_b02": excluded_class,
            "linhas_duplicadas": duplicate, "linhas_media_zero_suspeita": zero,
            "linhas_media_zero_suspeita_fonte": source_zero,
            "linhas_qtd_discentes_zero_fonte": class_size_zero,
            "linhas_qtd_discentes_zero_elegiveis": zero_weight,
            "linhas_media_invalida": int(invalid.sum()),
            "metodo": "média por turma ponderada por qtd_discentes; mínimo anual de 10 sob a premissa de participação integral",
            "respondentes_disponiveis": False,
            "limiar_dez_respondentes_verificavel": False,
            "limiar_dez_proxy_aplicado": True,
            "premissa_participacao_integral": True,
            "interpretacao_n_respondentes": "estimado pela soma de qtd_discentes sob a premissa de resposta obrigatória",
            "interpretacao_n_discentes_proxy": "soma de qtd_discentes das turmas com média válida",
            "dicionario_fonte": EVALUATION_DICTIONARY_URL,
            "obrigatoriedade_fonte": EVALUATION_MANDATORY_URL}
    return grouped, diag


def yearly_projects(projects: pd.DataFrame, eligible_siapes: set[str]) -> tuple[pd.DataFrame, dict]:
    df = projects.copy()
    # A base só traz um coordenador (siape) por linha; projetos com a mesma
    # chave são duplicação da fonte, não projetos adicionais.
    duplicate = int(df.duplicated(["titulo", "data_inicio", "data_fim", "siape"]).sum())
    df = df.drop_duplicates(["titulo", "data_inicio", "data_fim", "siape"])
    df["inicio"] = pd.to_numeric(df["data_inicio"].str[:4], errors="coerce")
    df["fim"] = pd.to_numeric(df["data_fim"].str[:4], errors="coerce")
    valid_dates = df["inicio"].notna() & df["fim"].notna() & (df["fim"] >= df["inicio"])
    bad_dates = int((~valid_dates).sum())
    df = df[valid_dates]
    outside = int((~df["siape"].isin(eligible_siapes)).sum())
    df = df[df["siape"].isin(eligible_siapes)]
    frames = []
    for year in PERIOD_YEARS:
        active = df[(df["inicio"] <= year) & (df["fim"] >= year)]
        frames.append(active.groupby("siape").size().rename("projetos_ensino").reset_index().assign(ano=year))
    result = pd.concat(frames, ignore_index=True)
    return result, {"linhas_lidas": len(projects), "duplicatas": duplicate,
                    "datas_invalidas": bad_dates, "coordenadores_fora_populacao": outside,
                    "regra_ano": "projeto contado em cada ano de vigência, uma vez por coordenador"}


def assemble(eligible: pd.DataFrame, rates: pd.DataFrame, evaluation: pd.DataFrame,
             projects: pd.DataFrame) -> pd.DataFrame:
    years = pd.DataFrame({"ano": list(PERIOD_YEARS)})
    base = eligible[["siape"]].astype(str).drop_duplicates().merge(years, how="cross")
    base = base.merge(rates, on=["siape", "ano"], how="left", validate="one_to_one")
    base = base.merge(evaluation, on=["siape", "ano"], how="left", validate="one_to_one")
    base = base.merge(projects, on=["siape", "ano"], how="left", validate="one_to_one")
    base["n_turmas_validas"] = base["n_turmas_validas"].fillna(0).astype(int)
    base["projetos_ensino"] = base["projetos_ensino"].fillna(0).astype(int)
    base["n_respondentes"] = base["n_respondentes"].astype("Int64")
    reasons = []
    for row in base.itertuples():
        missing = []
        if row.n_turmas_validas < MIN_CLASSES:
            missing.append("menos de 2 turmas validas")
        if pd.isna(row.avaliacao):
            if pd.notna(row.n_discentes_proxy) and row.n_discentes_proxy < 10:
                missing.append("menos de 10 discentes no proxy da avaliacao")
            else:
                missing.append("avaliacao ausente ou sem vinculo validado")
        reasons.append("; ".join(missing) if missing else None)
    base["motivo_ausencia_ensino"] = reasons
    result = base[CONTRACT].sort_values(["siape", "ano"]).reset_index(drop=True)
    test_cardinalidade(result, "ensino_ano", eligible["siape"].nunique())
    return result


def _sample_check(result: pd.DataFrame, valid_classes: pd.DataFrame,
                  raw_evaluation: pd.DataFrame, raw_projects: pd.DataFrame,
                  id_to_siape: dict[str, str]) -> dict:
    sample = result[(result["projetos_ensino"] > 0) & result["avaliacao"].notna() &
                    result["aprovacao"].notna()].iloc[0]
    siape, year = sample["siape"], int(sample["ano"])
    classes = valid_classes[(valid_classes["siape"] == siape) &
                            (valid_classes["ano"] == str(year))]
    counts = classes[["aprovado", "reprovado", "trancamento", "denominador"]].sum()
    assert int(classes["id_turma"].nunique()) == int(sample["n_turmas_validas"])
    assert abs(counts["aprovado"] / counts["denominador"] - sample["aprovacao"]) < 1e-12
    evaluation = raw_evaluation[(raw_evaluation["ano"] == str(year)) &
                                (raw_evaluation["id_docente"].map(id_to_siape) == siape) &
                                raw_evaluation["id_turma"].isin(set(classes["id_turma"]))]
    means = (to_number(evaluation["postura_profissional_media"]) +
             to_number(evaluation["atuacao_profissional_media"])) / 2
    weights = to_number(evaluation["qtd_discentes"])
    valid = means.between(0, 10) & weights.gt(0)
    avg = float((means[valid] * weights[valid]).sum() / weights[valid].sum())
    assert abs(avg - sample["avaliacao"]) < 1e-12
    assert int(weights[valid].sum()) == int(sample["n_respondentes"])
    projects = raw_projects.drop_duplicates(["titulo", "data_inicio", "data_fim", "siape"])
    projects = projects[projects["siape"] == siape]
    active = ((projects["data_inicio"].str[:4].astype(int) <= year) &
              (projects["data_fim"].str[:4].astype(int) >= year)).sum()
    assert int(active) == int(sample["projetos_ensino"])
    return {"siape": siape, "ano": year, "ids_turma": classes["id_turma"].tolist(),
            "matriculas_no_denominador": int(counts["denominador"]),
            "aprovados": int(counts["aprovado"]), "linhas_avaliacao": len(evaluation),
            "media_avaliacao": float(avg), "n_discentes_proxy": int(weights[valid].sum()),
            "projetos_ativos": int(active)}


def run() -> tuple[pd.DataFrame, dict]:
    eligible = load_elegiveis()
    eligible_siapes = set(eligible["siape"].astype(str))
    bridge = load_ponte()
    if bridge is None:
        raise FileNotFoundError("ponte_docente_siape.parquet ausente; execute python -m src.etl.ponte")
    id_to_siape, _ = build_id_to_siape(bridge)
    components, malformed_components = read_components()
    class_frames, counts_frames = [], []
    source = {"matriculas": {}, "turmas": {}}
    for semester in SEMESTERS:
        classes = read_classes(semester)
        enrollments = read_enrollments(semester, usecols=["id_turma", "discente", "descricao"])
        counts, details = classify_enrollments(enrollments)
        counts["semestre"] = semester
        class_frames.append(classes)
        counts_frames.append(counts)
        source["matriculas"][semester] = details
        source["turmas"][semester] = {"linhas": len(classes), "ids_distintos": int(classes["id_turma"].nunique())}
    classes = pd.concat(class_frames, ignore_index=True)
    counts = pd.concat(counts_frames, ignore_index=True)
    assert not counts.duplicated("id_turma").any(), "id_turma repetido em semestres distintos"
    valid_classes, filters = filter_classes(classes, components, counts.drop(columns="semestre"))
    rates = yearly_rates(valid_classes)
    evaluation = read_raw("avaliacao/avaliacaodocencia.csv")
    eval_year, eval_diag = yearly_evaluation(evaluation, id_to_siape, eligible_siapes, valid_classes)
    projects = read_raw("projetos_ensino/projetoensino.csv")
    proj_year, proj_diag = yearly_projects(projects, eligible_siapes)
    result = assemble(eligible, rates, eval_year, proj_year)

    coverage = result.merge(eligible[["siape", "centro"]], on="siape", how="left", validate="many_to_one")
    summary = coverage.groupby(["ano", "centro"], dropna=False).agg(
        docentes=("siape", "size"), avaliacao=("avaliacao", "count"),
        aprovacao=("aprovacao", "count"), projetos=("projetos_ensino", "count")).reset_index()
    matricula_totals = {key: sum(details[key] for details in source["matriculas"].values())
                        for key in ("linhas_lidas", "linhas_sem_chave", "linhas_repetidas_por_unidade",
                                    "pares_status_administrativo", "pares_resultados_conflitantes")}
    quality = {"recorte": list(PERIOD_YEARS), "n_docentes": len(eligible),
               "populacao_fonte": "data/processed/elegiveis.parquet" if
                   (PROCESSED / "elegiveis.parquet").exists() else "ETL local provisório de D02",
               "linhas_ensino_ano": len(result), "fontes": source,
               "balanco_linhas": {
                   "turmas_lidas": len(classes),
                   "pares_turma_docente_duplicados_corrigidos": filters["pares_turma_docente_duplicados"],
                   "pares_turma_docente_descartados_por_filtros": (
                       filters["linhas_iniciais"] - filters["pares_turma_docente_duplicados"] - len(valid_classes)),
                   "matriculas": matricula_totals,
                   "avaliacoes_lidas_periodo": eval_diag["linhas_periodo"],
                   "avaliacoes_sem_ponte": eval_diag["linhas_sem_ponte"],
                   "avaliacoes_fora_populacao": eval_diag["linhas_docente_fora_populacao"],
                   "avaliacoes_fora_turmas_validas": eval_diag["linhas_turma_fora_filtros_b02"],
                   "projetos_lidos": proj_diag["linhas_lidas"],
                   "projetos_duplicados_corrigidos": proj_diag["duplicatas"],
                   "projetos_datas_invalidas_descartados": proj_diag["datas_invalidas"],
                   "componentes_malformados_descartados": malformed_components,
               },
               "componentes_linhas_malformadas": malformed_components,
               "turmas_filtros": filters, "avaliacao": eval_diag, "projetos_ensino": proj_diag,
               "nulos": {col: int(result[col].isna().sum()) for col in CONTRACT},
               "outliers": {col: outliers(result[col]) for col in
                            ["avaliacao", "aprovacao", "trancamento", "reprovacao", "projetos_ensino"]},
               "amostra_conferida_na_fonte": _sample_check(
                   result, valid_classes, evaluation, projects, id_to_siape),
               "cobertura_ano_centro": summary.where(pd.notna(summary), None).to_dict("records")}
    write_parquet(result, "ensino_ano")
    PROCESSED.mkdir(parents=True, exist_ok=True)
    with (PROCESSED / "relatorio_bia_ensino.json").open("w", encoding="utf-8") as handle:
        json.dump(quality, handle, ensure_ascii=False, indent=2)
    return result, quality


if __name__ == "__main__":
    frame, report = run()
    print(f"ensino_ano: {len(frame)} linhas; {report['n_docentes']} docentes")
    print(f"turmas após filtros: {report['turmas_filtros']['minimo_cinco_alunos']['turmas_restantes']}")
    print(f"avaliação não nula: {frame['avaliacao'].notna().sum()}; taxas não nulas: {frame['aprovacao'].notna().sum()}")
