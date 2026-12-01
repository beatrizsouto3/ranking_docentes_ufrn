"""Gera dados de teste (mocks) no formato do contrato de dados, para destravar o banco e as telas.

Os valores são sintéticos e só servem para desenvolver; nunca para análise. As notas, os perfis e o
score saem de uma conta simplificada (percentis no ano), não da metodologia final do score.
Uso: python -m src.contract.mock  (usa data/processed/elegiveis.parquet ou gera a partir dos brutos)
"""
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score

from src.common.config import dimension_totals, load_config
from src.common.raw_io import PERIOD_YEARS, ROOT
from src.population.eligible import OUTPUT as ELIGIBLE_PATH
from src.population.eligible import build_eligible

PROCESSED = ROOT / "data" / "processed"
MOCK_DIR = PROCESSED / "mock"
SEED = 42
METHOD_VERSION = "mock-v1"

MIN_RESPONDENTS = 10
MIN_VALID_CLASSES = 2
N_PROFILES = 4

# Mesmos textos dos ETLs reais, para a interface e o banco tratarem igual
REASON_NO_BRIDGE = "sem vinculo na ponte id_docente-siape"
REASON_FEW_CLASSES = "menos de 2 turmas validas"
REASON_FEW_RESPONDENTS = "menos de 10 respondentes na avaliacao"
REASON_NO_PRODUCTION = "producao fora da base de indicadores de pesquisa"
REASON_NO_PROJECTS_2019 = "projetos de pesquisa sem coordenador confiavel em 2019"
REASON_AMBIGUOUS_NAME = "nome ambiguo no cadastro (falha de vinculo)"
YEAR_WITHOUT_PROJECTS = 2019

DIMENSION_COLUMNS = {"teaching": "nota_e", "research": "nota_p", "extension": "nota_x"}
PROFILE_LABELS = {"nota_e": "Ensino", "nota_p": "Pesquisa", "nota_x": "Extensão"}

CONTRACT = {
    "ensino_ano": ["siape", "ano", "avaliacao", "aprovacao", "trancamento", "reprovacao",
                   "projetos_ensino", "n_turmas_validas", "n_respondentes", "motivo_ausencia_ensino"],
    "pesquisa_ano": ["siape", "ano", "producao", "projetos_pesquisa", "bolsistas_ic", "producao_ausente",
                     "projetos_pesquisa_ausente", "motivo_ausencia_pesquisa"],
    "extensao_ano": ["siape", "ano", "acoes_extensao", "motivo_ausencia_extensao"],
    "notas_ano": ["siape", "ano", "nota_e", "nota_p", "nota_x", "nota_a", "peso_preenchido",
                  "incompleto_ano", "versao_metodo"],
    "perfis": ["perfil", "rotulo", "centroide_e", "centroide_p", "centroide_x", "n_docentes", "k",
               "silhouette", "versao_metodo"],
    "scores": ["siape", "periodo_inicio", "periodo_fim", "perfil", "media_a", "inclinacao_a", "destaque",
               "evolucao", "consistencia", "score", "posicao", "incompleto", "motivo_incompleto",
               "versao_metodo"],
}


def _base(eligible):
    """Uma linha por docente × ano."""
    years = pd.DataFrame({"ano": np.array(PERIOD_YEARS, dtype="int64")})
    return eligible[["siape"]].astype({"siape": str}).merge(years, how="cross")


def _sample_ids(eligible, frac, seed):
    return set(eligible["siape"].astype(str).sample(frac=frac, random_state=seed))


def _join_reasons(*columns):
    """Junta os motivos não nulos de cada linha com '; ' (ou None se não há nenhum)."""
    joined = pd.concat(columns, axis=1).apply(lambda row: "; ".join(row.dropna()), axis=1)
    return joined.where(joined != "", None).astype(object)


def mock_teaching(eligible, rng):
    df = _base(eligible)
    n = len(df)
    # Aptidão fixa por docente, para os anos serem correlacionados entre si
    skill_by_teacher = dict(zip(eligible["siape"].astype(str), rng.normal(0, 1, len(eligible))))
    skill = df["siape"].map(skill_by_teacher)

    df["n_turmas_validas"] = rng.integers(0, 9, n)
    df["n_respondentes"] = rng.integers(0, 120, n)
    df["avaliacao"] = np.clip(9.6 + 0.4 * skill + rng.normal(0, 0.3, n), 0, 10).round(2)
    df["aprovacao"] = np.clip(0.82 + 0.05 * skill + rng.normal(0, 0.05, n), 0.3, 1)
    df["trancamento"] = np.clip(0.05 - 0.01 * skill + rng.normal(0, 0.02, n), 0, 0.4)
    df["reprovacao"] = np.clip(1 - df["aprovacao"] - df["trancamento"], 0, 1)
    df["projetos_ensino"] = rng.poisson(0.15, n).astype("int64")  # maioria é zero real, não nulo

    # Cobertura mínima: sem respondentes ou turmas suficientes o indicador é nulo
    few_respondents = df["n_respondentes"] < MIN_RESPONDENTS
    few_classes = df["n_turmas_validas"] < MIN_VALID_CLASSES
    df.loc[few_respondents, "avaliacao"] = np.nan
    df.loc[few_classes, ["aprovacao", "trancamento", "reprovacao"]] = np.nan

    # Docente que a ponte não liga: nenhum indicador de Ensino em nenhum ano
    no_bridge = df["siape"].isin(_sample_ids(eligible, 0.01, SEED + 1))
    df.loc[no_bridge, ["avaliacao", "aprovacao", "trancamento", "reprovacao"]] = np.nan
    df.loc[no_bridge, ["n_turmas_validas", "n_respondentes"]] = 0

    df["motivo_ausencia_ensino"] = _join_reasons(
        pd.Series(np.where(no_bridge, REASON_NO_BRIDGE, None)),
        pd.Series(np.where(few_classes & ~no_bridge, REASON_FEW_CLASSES, None)),
        pd.Series(np.where(few_respondents & ~no_bridge, REASON_FEW_RESPONDENTS, None)),
    )
    df[["n_turmas_validas", "n_respondentes"]] = df[["n_turmas_validas", "n_respondentes"]].astype("int64")
    return df[CONTRACT["ensino_ano"]]


def mock_research(eligible, rng):
    df = _base(eligible)
    n = len(df)

    # Produção já normalizada pelo centro (0–100); a maioria tem pouca e alguns têm zero real
    production = np.clip(rng.gamma(1.2, 18, n), 0, 100).round(1)
    production[rng.random(n) < 0.08] = 0.0
    df["producao"] = production
    df["producao_ausente"] = df["siape"].isin(_sample_ids(eligible, 0.01, SEED + 2))
    df.loc[df["producao_ausente"], "producao"] = np.nan

    # Ausência estrutural: em 2019 ninguém tem projetos de pesquisa com coordenador confiável
    df["projetos_pesquisa_ausente"] = df["ano"] == YEAR_WITHOUT_PROJECTS
    df["projetos_pesquisa"] = pd.array(rng.poisson(0.7, n), dtype="Int64")
    df.loc[df["projetos_pesquisa_ausente"], "projetos_pesquisa"] = pd.NA
    df["bolsistas_ic"] = rng.poisson(0.4, n).astype("int64")

    df["motivo_ausencia_pesquisa"] = _join_reasons(
        pd.Series(np.where(df["producao_ausente"], REASON_NO_PRODUCTION, None)),
        pd.Series(np.where(df["projetos_pesquisa_ausente"], REASON_NO_PROJECTS_2019, None)),
    )
    return df[CONTRACT["pesquisa_ano"]]


def mock_extension(eligible, rng):
    df = _base(eligible)
    df["acoes_extensao"] = pd.array(rng.poisson(0.5, len(df)), dtype="Int64")
    ambiguous = df["siape"].isin(_sample_ids(eligible, 0.005, SEED + 3))
    df.loc[ambiguous, "acoes_extensao"] = pd.NA
    df["motivo_ausencia_extensao"] = pd.Series(np.where(ambiguous, REASON_AMBIGUOUS_NAME, None), dtype=object)
    return df[CONTRACT["extensao_ano"]]


def _percentile_by_year(indicators, columns):
    """Normalização simplificada do mock: percentil (0–100) do docente no ano; nulo continua nulo."""
    return indicators.groupby("ano")[columns].rank(pct=True) * 100


def mock_year_grades(teaching, research, extension, config):
    """Notas E/P/X/A por docente × ano a partir dos mocks dos ETLs."""
    indicators = teaching.merge(research, on=["siape", "ano"]).merge(extension, on=["siape", "ano"])
    dimensions = config["dimensions"]
    names = [name for weights in dimensions.values() for name in weights]
    normalized = _percentile_by_year(indicators.astype({name: "float64" for name in names}), names)
    for name in config["inverted_indicators"]:
        normalized[name] = 100 - normalized[name]

    # Projetos de 2019 é ausência estrutural: o peso fica com os outros da dimensão, não conta como falta
    structural = pd.DataFrame(False, index=indicators.index, columns=names)
    structural["projetos_pesquisa"] = indicators["projetos_pesquisa_ausente"]

    grades = indicators[["siape", "ano"]].copy()
    filled_weight = pd.Series(0.0, index=indicators.index)
    for dimension, weights in dimensions.items():
        weight = pd.Series(weights)
        values = normalized[list(weights)]
        present = values.notna()
        weight_present = present.mul(weight).sum(axis=1)
        grades[DIMENSION_COLUMNS[dimension]] = (values.fillna(0).mul(weight).sum(axis=1) / weight_present).where(
            weight_present > 0
        )
        filled_weight += (present | structural[list(weights)]).mul(weight).sum(axis=1)

    # Nota anual = média das dimensões preenchidas, ponderada pelos subtotais (50/35/15)
    totals = pd.Series({DIMENSION_COLUMNS[d]: total for d, total in dimension_totals(config).items()})
    dims = grades[totals.index]
    grades["nota_a"] = dims.fillna(0).mul(totals).sum(axis=1) / dims.notna().mul(totals).sum(axis=1)
    grades["peso_preenchido"] = filled_weight.round(2)
    grades["incompleto_ano"] = grades["peso_preenchido"] < config["min_filled_weight"]
    grades["versao_metodo"] = METHOD_VERSION
    grades[list(totals.index) + ["nota_a"]] = grades[list(totals.index) + ["nota_a"]].round(2)
    return grades[CONTRACT["notas_ano"]]


def _period_means(grades):
    return grades.groupby("siape")[["nota_e", "nota_p", "nota_x"]].mean()


def mock_profiles(grades):
    """K-Means nas proporções E/(E+P+X), P/…, X/… das médias do período; devolve perfis e perfil por docente."""
    means = _period_means(grades).dropna()
    shares = means.div(means.sum(axis=1), axis=0).fillna(1 / 3)
    model = KMeans(n_clusters=N_PROFILES, random_state=SEED, n_init=20).fit(shares)
    centroids = pd.DataFrame(model.cluster_centers_, columns=shares.columns)

    # Rótulo pelo eixo mais acima da média; o grupo mais perto da média é o "Equilibrado"
    deviation = centroids - shares.mean()
    labels = deviation.idxmax(axis=1).map(PROFILE_LABELS)
    labels[(deviation**2).sum(axis=1).idxmin()] = "Equilibrado"
    labels = labels.where(~labels.duplicated(keep=False), labels + " " + (centroids.index + 1).astype(str))
    profiles = pd.DataFrame({
        "perfil": [f"P{i + 1}" for i in range(N_PROFILES)],
        "rotulo": labels,
        "centroide_e": centroids["nota_e"].round(4),
        "centroide_p": centroids["nota_p"].round(4),
        "centroide_x": centroids["nota_x"].round(4),
        "n_docentes": np.bincount(model.labels_, minlength=N_PROFILES).astype("int64"),
        "k": N_PROFILES,
        "silhouette": round(float(silhouette_score(shares, model.labels_)), 4),
        "versao_metodo": METHOD_VERSION,
    })
    assignment = pd.Series(profiles["perfil"].to_numpy()[model.labels_], index=shares.index, name="perfil")
    return profiles[CONTRACT["perfis"]], assignment


def _slope(group):
    valid = group.dropna(subset=["nota_a"])
    if len(valid) < 2:
        return np.nan
    return np.polyfit(valid["ano"], valid["nota_a"], 1)[0]


def _incomplete_reason(row):
    reasons = []
    if row["anos_incompletos"]:
        reasons.append(f"peso preenchido abaixo do minimo em {row['anos_incompletos']}")
    if pd.isna(row["perfil"]):
        reasons.append("sem nota em alguma dimensao no periodo")
    return "; ".join(reasons) or None


def mock_scores(grades, assignment, config):
    """Score sintético por docente: Destaque no perfil, Evolução e Consistência como percentis."""
    by_teacher = grades.groupby("siape")
    df = pd.DataFrame({
        "media_a": by_teacher["nota_a"].mean(),
        "inclinacao_a": by_teacher[["ano", "nota_a"]].apply(_slope),
        "desvio_a": by_teacher["nota_a"].std(),
    })
    df["anos_incompletos"] = grades[grades["incompleto_ano"]].groupby("siape")["ano"].apply(
        lambda years: ", ".join(map(str, years))
    )
    df["anos_incompletos"] = df["anos_incompletos"].fillna("")
    df = df.join(assignment)

    df["destaque"] = df.groupby("perfil")["media_a"].rank(pct=True) * 100
    df["evolucao"] = df["inclinacao_a"].rank(pct=True) * 100
    df["consistencia"] = df["desvio_a"].rank(pct=True, ascending=False) * 100  # menor desvio, maior nota
    weights = pd.Series(config["final_score"]) / 100
    df["score"] = (weights["highlight"] * df["destaque"] + weights["evolution"] * df["evolucao"]
                   + weights["consistency"] * df["consistencia"])

    df["motivo_incompleto"] = df.apply(_incomplete_reason, axis=1).astype(object)
    df["incompleto"] = df["motivo_incompleto"].notna() | df["score"].isna()
    df.loc[df["incompleto"] & df["motivo_incompleto"].isna(), "motivo_incompleto"] = "componente do score sem valor"

    # Posição só para quem entra no ranking; empate desfeito pela média anual e depois pelo siape
    ranked = df[~df["incompleto"]].reset_index().sort_values(["score", "media_a", "siape"],
                                                             ascending=[False, False, True])
    df["posicao"] = pd.Series(np.arange(1, len(ranked) + 1), index=ranked["siape"]).astype("Int64")

    df = df.reset_index()
    df["periodo_inicio"] = PERIOD_YEARS[0]
    df["periodo_fim"] = PERIOD_YEARS[-1]
    df["versao_metodo"] = METHOD_VERSION
    rounded = ["media_a", "inclinacao_a", "destaque", "evolucao", "consistencia", "score"]
    df[rounded] = df[rounded].round(2)
    return df[CONTRACT["scores"]].sort_values("posicao", na_position="last").reset_index(drop=True)


def build_mocks(eligible, config):
    rng = np.random.default_rng(SEED)
    teaching = mock_teaching(eligible, rng)
    research = mock_research(eligible, rng)
    extension = mock_extension(eligible, rng)
    grades = mock_year_grades(teaching, research, extension, config)
    profiles, assignment = mock_profiles(grades)
    return {
        "ensino_ano": teaching,
        "pesquisa_ano": research,
        "extensao_ano": extension,
        "notas_ano": grades,
        "perfis": profiles,
        "scores": mock_scores(grades, assignment, config),
    }


def main():
    # Sem o Parquet de elegíveis, gera na hora a partir dos brutos (mesmas regras de eligible.py)
    eligible = pd.read_parquet(ELIGIBLE_PATH) if ELIGIBLE_PATH.exists() else build_eligible()[0]
    outputs = build_mocks(eligible, load_config())
    MOCK_DIR.mkdir(parents=True, exist_ok=True)
    eligible.to_parquet(MOCK_DIR / "elegiveis.parquet", index=False)
    for name, df in outputs.items():
        df.to_parquet(MOCK_DIR / f"{name}.parquet", index=False)
        print(f"{name}: {len(df)} linhas")
    scores = outputs["scores"]
    print(f"incompletos: {scores['incompleto'].sum()} de {len(scores)}")


if __name__ == "__main__":
    main()
