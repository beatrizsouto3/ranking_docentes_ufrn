"""Validação e síntese da curadoria: perdas de vínculo, cobertura, amostras conferidas na fonte.

Gera em `data/processed/curadoria/`:
  - `perdas_vinculo_pesquisa.csv` — ids de projetos e bolsistas não ligados, por causa.
  - `cobertura_ano_centro.csv`    — docentes com cada indicador, nota anual e ranking por ano × centro.
  - `motivos_incompleto.csv`      — motivos de quem ficou fora do ranking.
  - `amostras_conferidas.csv`     — indicadores de Pesquisa e Extensão recalculados direto dos brutos.
  - `conferencia_score.csv`       — componentes, score e posição refeitos a partir de notas_ano.
  - `sintese_curadoria.csv`       — números de população, Ensino, Pesquisa, Extensão e score num só lugar.

Uso: python -m src.score.validation
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from src.common.config import load_config
from src.common.raw_io import PERIOD_YEARS, ROOT, normalize_name, read_raw, read_raw_tolerant, to_number
from src.etl.docentes import build_id_to_siape, load_elegiveis, load_ponte
from src.etl.extensao import STATUS_EXECUTADOS
from src.etl.pesquisa import (BOLSISTAS_CATEGORIAS, BOLSISTAS_STATUS, MIN_CENTER_SIZE, PROJETOS_ANOS_ATIVOS,
                              perdas_vinculo)
from src.score.grades import merge_indicators

PROCESSED = ROOT / "data" / "processed"
OUTPUT_DIR = PROCESSED / "curadoria"

INDICATORS = ["avaliacao", "aprovacao", "trancamento", "reprovacao", "projetos_ensino",
              "producao", "projetos_pesquisa", "bolsistas_ic", "acoes_extensao"]
TOLERANCE = 1e-6


def load_contract() -> dict[str, pd.DataFrame]:
    names = ["elegiveis", "ensino_ano", "pesquisa_ano", "extensao_ano", "notas_ano", "perfis", "scores"]
    return {name: pd.read_parquet(PROCESSED / f"{name}.parquet") for name in names}


def link_losses(eligible: pd.DataFrame, ponte: pd.DataFrame | None) -> pd.DataFrame:
    id_to_siape, _ = build_id_to_siape(ponte)
    losses = perdas_vinculo(eligible, id_to_siape, ponte)
    return pd.DataFrame([{"fonte": fonte, **values} for fonte, values in losses.items()])


def coverage_by_year_center(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Quantos docentes têm cada indicador (não nulo), nota anual e entrada no ranking, por ano × centro."""
    indicators = merge_indicators(tables["elegiveis"], tables["ensino_ano"], tables["pesquisa_ano"],
                                  tables["extensao_ano"], PERIOD_YEARS)
    indicators = indicators.merge(tables["notas_ano"][["siape", "ano", "nota_a"]], on=["siape", "ano"], how="left")
    ranked = set(tables["scores"].loc[~tables["scores"]["incompleto"], "siape"].astype(str))
    indicators["no_ranking"] = indicators["siape"].isin(ranked)
    centers = tables["elegiveis"].astype({"siape": str}).set_index("siape")["centro"]
    indicators["centro"] = indicators["siape"].map(centers).fillna("(sem centro)")

    grouped = indicators.groupby(["ano", "centro"])
    out = grouped.size().rename("docentes").to_frame()
    out = out.join(grouped[INDICATORS + ["nota_a"]].count())
    out["no_ranking"] = grouped["no_ranking"].sum()
    return out.reset_index()


def incomplete_reasons(scores: pd.DataFrame) -> pd.DataFrame:
    """Contagem dos motivos de incompletude, sem o ano (um docente pode ter o mesmo motivo em vários anos)."""
    reasons = scores.loc[scores["incompleto"], ["siape", "motivo_incompleto"]].copy()
    reasons["motivo"] = reasons["motivo_incompleto"].str.split(";")
    reasons = reasons.explode("motivo")
    reasons["motivo"] = reasons["motivo"].str.replace(r"^\s*\d{4}:\s*", "", regex=True).str.strip()
    reasons = reasons.drop_duplicates(["siape", "motivo"])
    return reasons.groupby("motivo")["siape"].nunique().rename("docentes").sort_values(ascending=False).reset_index()


def pick_samples(scores: pd.DataFrame, research: pd.DataFrame, extension: pd.DataFrame) -> list[str]:
    """1º do ranking, mediana do ranking, primeiro incompleto e quem mais orientou IC e coordenou extensão."""
    ranked = scores[~scores["incompleto"]].sort_values(["posicao", "siape"])
    samples = [ranked["siape"].iloc[0], ranked["siape"].iloc[len(ranked) // 2],
               scores.loc[scores["incompleto"], "siape"].sort_values().iloc[0],
               research.sort_values(["bolsistas_ic", "siape"], ascending=[False, True])["siape"].iloc[0],
               extension.sort_values(["acoes_extensao", "siape"], ascending=[False, True])["siape"].iloc[0]]
    return list(dict.fromkeys(str(s) for s in samples))


def _raw_production_points(year: int, eligible_ids: set) -> pd.Series:
    points = load_config()["production_points"]
    raw = read_raw(f"indicadores_pesquisa/indicadores-pesquisa-{year}.csv")
    raw = raw[raw["siape"].astype(str).isin(eligible_ids)]
    total = sum(to_number(raw[col]).fillna(0) * value for col, value in points.items() if col in raw.columns)
    return pd.Series(np.asarray(total, dtype="float64"), index=raw["siape"].astype(str).to_numpy())


def _expected_production(siape: str, year: int, eligible: pd.DataFrame) -> float:
    """Produção normalizada pelo P95 do centro × ano (UFRN se o centro é pequeno ou falta), limitada a 100."""
    centers = eligible.set_index("siape")["id_centro"]
    points = _raw_production_points(year, set(centers.index))
    if siape not in points.index:
        return np.nan
    center = centers.get(siape)
    center_size = int((centers == center).sum()) if pd.notna(center) else 0
    group = points if center_size < MIN_CENTER_SIZE else points[points.index.map(centers) == center]
    reference = group.quantile(0.95)
    reference = reference if reference > 0 else group.max()
    return np.nan if reference == 0 else min(100.0, 100 * points[siape] / reference)


def _expected_counts(siape: str, year: int, ids_of_siape: set, name_norm: str, raws: dict) -> dict:
    projects, fellows, extension = raws["projetos"], raws["bolsistas"], raws["extensao"]
    if year in PROJETOS_ANOS_ATIVOS:
        own = projects[projects["id_coordenador"].astype(str).isin(ids_of_siape)]
        active = own[(own["ano_inicio"] <= year) & (own["ano_fim"] >= year)]
        n_projects = float(active["id_projeto_pesquisa"].nunique())
    else:
        n_projects = np.nan
    own_fellows = fellows[(fellows["ano"] == str(year)) & fellows["id_orientador"].astype(str).isin(ids_of_siape)]
    own_actions = extension[(extension["ano_projeto"] == str(year)) & (extension["coordenador_norm"] == name_norm)]
    return {"projetos_pesquisa": n_projects,
            "bolsistas_ic": float(own_fellows["id_discente"].nunique()),
            "acoes_extensao": float(own_actions["id_atividade"].nunique())}


def _load_raw_sources() -> dict[str, pd.DataFrame]:
    projects, _ = read_raw_tolerant("projetos_pesquisa/projetos-de-pesquisa.csv")
    projects = projects.assign(ano_inicio=pd.to_numeric(projects["data_inicio"].str[:4], errors="coerce"),
                               ano_fim=pd.to_numeric(projects["data_fim"].str[:4], errors="coerce"))
    fellows = read_raw("bolsistas_ic/bolsistas-iniciacao-cientificia.csv")
    fellows = fellows[fellows["categoria"].isin(BOLSISTAS_CATEGORIAS) & fellows["status"].isin(BOLSISTAS_STATUS)]
    extension = read_raw("extensao/atividades-extensao.csv").drop_duplicates("id_atividade")
    extension = extension[extension["situacao"].isin(STATUS_EXECUTADOS)]
    extension = extension.assign(coordenador_norm=normalize_name(extension["coordenador"]))
    return {"projetos": projects, "bolsistas": fellows, "extensao": extension}


def known_samples(tables: dict[str, pd.DataFrame], ponte: pd.DataFrame | None, samples: list[str]) -> pd.DataFrame:
    """Recalcula Pesquisa e Extensão das amostras direto dos brutos e compara com os Parquets."""
    eligible = tables["elegiveis"].astype({"siape": str})
    id_to_siape, _ = build_id_to_siape(ponte)
    names = dict(zip(eligible["siape"], normalize_name(eligible["nome"])))
    raws = _load_raw_sources()
    delivered = tables["pesquisa_ano"].merge(tables["extensao_ano"], on=["siape", "ano"]).astype({"siape": str})
    delivered = delivered.set_index(["siape", "ano"])

    rows = []
    for siape in samples:
        ids_of_siape = {i for i, s in id_to_siape.items() if s == siape}
        for year in PERIOD_YEARS:
            expected = {"producao": _expected_production(siape, year, eligible),
                        **_expected_counts(siape, year, ids_of_siape, names[siape], raws)}
            for indicator, value in expected.items():
                got = delivered.loc[(siape, year), indicator]
                got = np.nan if pd.isna(got) else float(got)
                same = (np.isnan(value) and np.isnan(got)) or abs(value - got) <= TOLERANCE
                rows.append({"siape": siape, "ano": year, "indicador": indicator, "esperado_bruto": value,
                             "parquet": got, "confere": bool(same)})
    return pd.DataFrame(rows)


def _percentile_in_group(values: pd.Series, groups: pd.Series) -> pd.Series:
    rank = values.groupby(groups).rank(method="average")
    n = values.groupby(groups).transform("count")
    return 100 * (rank - 1) / (n - 1)


def score_consistency(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Refaz média, inclinação, consistência, Destaque, Evolução, score e posição a partir de notas_ano.

    As notas do Parquet têm 2 casas, então as tolerâncias cobrem o arredondamento: 0,01 nos valores
    diretos, 0,02 na consistência (C = 100 − 2σ dobra o erro de A) e 1 ponto nos percentis,
    em que valores quase empatados podem trocar de posição.
    """
    scores = tables["scores"].astype({"siape": str})
    grades = tables["notas_ano"].astype({"siape": str})
    weights = pd.Series(load_config()["final_score"], dtype="float64") / 100
    ranked = scores[~scores["incompleto"]].set_index("siape")
    by_teacher = grades[grades["siape"].isin(ranked.index)].sort_values("ano").groupby("siape")

    redone = pd.DataFrame({
        "anos_completos": by_teacher["incompleto_ano"].apply(lambda s: int((~s).sum())),
        "media_a": by_teacher["nota_a"].mean(),
        "inclinacao_a": by_teacher.apply(lambda g: np.polyfit(g["ano"], g["nota_a"], 1)[0], include_groups=False),
        "consistencia": by_teacher["nota_a"].apply(lambda a: float(np.clip(100 * (1 - a.std(ddof=0) / 50), 0, 100))),
    }).reindex(ranked.index)
    redone["destaque"] = _percentile_in_group(redone["media_a"], ranked["perfil"])
    redone["evolucao"] = _percentile_in_group(redone["inclinacao_a"], ranked["perfil"])
    score_from_parts = (weights["highlight"] * ranked["destaque"] + weights["evolution"] * ranked["evolucao"]
                        + weights["consistency"] * ranked["consistencia"])
    by_position = ranked.sort_values("posicao")["score"]
    incomplete = scores[scores["incompleto"]]

    def check(name, diff, tolerance):
        diff = diff.abs()
        return {"conferencia": name, "docentes": int(diff.size), "fora_da_tolerancia": int((diff > tolerance).sum()),
                "maior_diferenca": round(float(diff.max()), 4), "tolerancia": tolerance}

    rows = [
        {"conferencia": "ranking só com os 3 anos completos", "docentes": len(ranked),
         "fora_da_tolerancia": int((redone["anos_completos"] != len(PERIOD_YEARS)).sum()),
         "maior_diferenca": np.nan, "tolerancia": np.nan},
        check("media_a", redone["media_a"] - ranked["media_a"], 0.01),
        check("inclinacao_a", redone["inclinacao_a"] - ranked["inclinacao_a"], 0.01),
        check("consistencia", redone["consistencia"] - ranked["consistencia"], 0.02),
        check("destaque (percentil no perfil)", redone["destaque"] - ranked["destaque"], 1.0),
        check("evolucao (percentil no perfil)", redone["evolucao"] - ranked["evolucao"], 1.0),
        check("score = 0,50 D + 0,30 V + 0,20 C", score_from_parts - ranked["score"], 0.01),
        {"conferencia": "posição densa acompanha o score", "docentes": len(by_position),
         "fora_da_tolerancia": int((by_position.diff().dropna() > 0).sum()), "maior_diferenca": np.nan,
         "tolerancia": np.nan},
        {"conferencia": "incompletos sem score e posição, com motivo", "docentes": len(incomplete),
         "fora_da_tolerancia": int((incomplete["score"].notna() | incomplete["posicao"].notna()
                                    | incomplete["motivo_incompleto"].isna()).sum()),
         "maior_diferenca": np.nan, "tolerancia": np.nan},
    ]
    return pd.DataFrame(rows)


def _read_json(name: str) -> dict | None:
    path = PROCESSED / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def curation_summary(tables: dict[str, pd.DataFrame], losses: pd.DataFrame, samples: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por número da curadoria, com a etapa e o relatório de origem."""
    rows = []

    def add(etapa, metrica, valor, fonte):
        rows.append({"etapa": etapa, "metrica": metrica, "valor": valor, "fonte": fonte})

    funnel_path = OUTPUT_DIR / "funil_elegiveis.csv"
    if funnel_path.exists():
        funnel = pd.read_csv(funnel_path)
        for _, step in funnel[funnel["cadastro"] == "atual"].iterrows():
            add("população", f"funil: {step['descricao']}", step["restantes"], "funil_elegiveis.csv")
    bias_path = OUTPUT_DIR / "vies_sobrevivencia.csv"
    if bias_path.exists():
        for _, row in pd.read_csv(bias_path).iterrows():
            add("população", row["medida"], row["valor"], "vies_sobrevivencia.csv")

    teaching = _read_json("relatorio_bia_ensino.json")
    if teaching:
        for key, value in teaching.get("balanco_linhas", {}).items():
            if isinstance(value, dict):
                for sub, sub_value in value.items():
                    add("ensino", f"{key}.{sub}", sub_value, "relatorio_bia_ensino.json")
            else:
                add("ensino", key, value, "relatorio_bia_ensino.json")
        add("ensino", "turmas válidas (≥ 5 alunos)",
            teaching.get("turmas_filtros", {}).get("minimo_cinco_alunos", {}).get("turmas_restantes"),
            "relatorio_bia_ensino.json")
    else:
        add("ensino", "relatorio_bia_ensino.json", "ausente nesta branch", "-")

    research = _read_json("relatorio_alan.json") or {}
    for key in ("pesquisa_producao_ausente", "pesquisa_projetos_ausente", "extensao_nome_ambiguo"):
        if key in research:
            add("pesquisa/extensão", key, research[key], "relatorio_alan.json")
    for key, value in research.get("producao_valores_extremos", {}).items():
        add("pesquisa", f"producao.{key}", value, "relatorio_alan.json")
    for _, row in losses.iterrows():
        for key in ("total_ids", "ligados", "fora_da_populacao", "empate_na_ponte", "sem_vinculo"):
            add("pesquisa", f"vinculo_{row['fonte']}.{key}", row[key], "perdas_vinculo_pesquisa.csv")

    for name in ("ensino_ano", "pesquisa_ano", "extensao_ano"):
        table = tables[name]
        add("contrato", f"{name}: linhas", len(table), f"{name}.parquet")
        add("contrato", f"{name}: (siape, ano) duplicados", int(table.duplicated(["siape", "ano"]).sum()),
            f"{name}.parquet")
        for column in [c for c in INDICATORS if c in table.columns]:
            add("contrato", f"{name}.{column}: nulos", int(table[column].isna().sum()), f"{name}.parquet")
            add("contrato", f"{name}.{column}: zeros", int((table[column] == 0).sum()), f"{name}.parquet")

    profiles, scores = tables["perfis"], tables["scores"]
    add("score", "k", int(profiles["k"].iloc[0]), "perfis.parquet")
    add("score", "silhouette", float(profiles["silhouette"].iloc[0]), "perfis.parquet")
    for _, row in profiles.iterrows():
        add("score", f"perfil {row['perfil']} ({row['rotulo']}): docentes no treino", int(row["n_docentes"]),
            "perfis.parquet")
    add("score", "no ranking", int((~scores["incompleto"]).sum()), "scores.parquet")
    add("score", "incompletos", int(scores["incompleto"].sum()), "scores.parquet")
    add("validação", "amostras: valores conferidos", len(samples), "amostras_conferidas.csv")
    add("validação", "amostras: divergências", int((~samples["confere"]).sum()), "amostras_conferidas.csv")
    return pd.DataFrame(rows)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    tables = load_contract()
    tables["elegiveis"] = load_elegiveis()
    ponte = load_ponte()

    losses = link_losses(tables["elegiveis"], ponte)
    losses.to_csv(OUTPUT_DIR / "perdas_vinculo_pesquisa.csv", index=False)
    print(losses.to_string(index=False))

    coverage_by_year_center(tables).to_csv(OUTPUT_DIR / "cobertura_ano_centro.csv", index=False)
    reasons = incomplete_reasons(tables["scores"])
    reasons.to_csv(OUTPUT_DIR / "motivos_incompleto.csv", index=False)
    print("\n" + reasons.to_string(index=False))

    samples = known_samples(tables, ponte, pick_samples(tables["scores"], tables["pesquisa_ano"],
                                                        tables["extensao_ano"]))
    samples.to_csv(OUTPUT_DIR / "amostras_conferidas.csv", index=False)
    print(f"\namostras: {len(samples)} valores conferidos, {int((~samples['confere']).sum())} divergências")
    if not samples["confere"].all():
        print(samples[~samples["confere"]].to_string(index=False))

    consistency = score_consistency(tables)
    consistency.to_csv(OUTPUT_DIR / "conferencia_score.csv", index=False)
    print("\n" + consistency.to_string(index=False))

    curation_summary(tables, losses, samples).to_csv(OUTPUT_DIR / "sintese_curadoria.csv", index=False)
    print("síntese escrita em", OUTPUT_DIR / "sintese_curadoria.csv")


if __name__ == "__main__":
    main()
