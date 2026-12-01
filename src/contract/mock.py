"""Gera dados de teste (mocks) no formato do contrato de dados, para destravar quem consome os ETLs.

Os valores são sintéticos e só servem para desenvolver telas e o score; nunca para análise.
Uso: python -m src.contract.mock  (precisa de data/processed/elegiveis.parquet)
"""
import numpy as np
import pandas as pd

from src.common.raw_io import PERIOD_YEARS, ROOT

PROCESSED = ROOT / "data" / "processed"
MOCK_DIR = PROCESSED / "mock"
SEED = 42

MIN_RESPONDENTS = 10
MIN_VALID_CLASSES = 2


def _base(eligible):
    """Uma linha por docente × ano."""
    years = pd.DataFrame({"ano": PERIOD_YEARS})
    return eligible[["id_servidor"]].merge(years, how="cross")


def _with_nulls(values, rng, rate):
    """Troca uma fração dos valores por nulo."""
    series = pd.Series(values, dtype="float64")
    series[rng.random(len(series)) < rate] = np.nan
    return series


def mock_teaching(eligible, rng):
    df = _base(eligible)
    n = len(df)
    # Aptidão fixa por docente, para os anos serem correlacionados entre si
    skill_by_teacher = dict(zip(eligible["id_servidor"], rng.normal(0, 1, len(eligible))))
    skill = df["id_servidor"].map(skill_by_teacher)

    df["n_turmas_validas"] = rng.integers(0, 9, n)
    df["n_respondentes"] = rng.integers(0, 120, n)
    df["avaliacao"] = np.clip(9.6 + 0.4 * skill + rng.normal(0, 0.3, n), 5, 10).round(2)
    df["aprovacao"] = np.clip(0.82 + 0.05 * skill + rng.normal(0, 0.05, n), 0.3, 1)
    df["trancamento"] = np.clip(0.05 - 0.01 * skill + rng.normal(0, 0.02, n), 0, 0.4)
    df["reprovacao"] = np.clip(1 - df["aprovacao"] - df["trancamento"], 0, 1)
    df["projetos_ensino"] = rng.poisson(0.15, n)

    # Cobertura mínima: sem respondentes ou turmas suficientes o indicador é nulo
    df.loc[df["n_respondentes"] < MIN_RESPONDENTS, "avaliacao"] = np.nan
    df.loc[df["n_turmas_validas"] < MIN_VALID_CLASSES, ["aprovacao", "trancamento", "reprovacao"]] = np.nan
    columns = ["id_servidor", "ano", "avaliacao", "aprovacao", "trancamento", "reprovacao",
               "projetos_ensino", "n_turmas_validas", "n_respondentes"]
    return df[columns]


def mock_research(eligible, rng):
    df = _base(eligible)
    n = len(df)
    absent_ids = set(eligible["id_servidor"].sample(frac=0.16, random_state=SEED))

    # Produção já normalizada pelo centro (0–100); a maioria tem pouca
    df["producao"] = np.clip(rng.gamma(1.2, 18, n), 0, 100).round(1)
    df["producao_ausente"] = df["id_servidor"].isin(absent_ids)
    df.loc[df["producao_ausente"], "producao"] = np.nan
    df["projetos_pesquisa"] = rng.poisson(0.7, n)
    df["bolsistas_ic"] = rng.poisson(0.4, n)
    columns = ["id_servidor", "ano", "producao", "projetos_pesquisa", "bolsistas_ic", "producao_ausente"]
    return df[columns]


def mock_extension(eligible, rng):
    df = _base(eligible)
    df["acoes_extensao"] = _with_nulls(rng.poisson(0.5, len(df)), rng, rate=0.05)
    return df[["id_servidor", "ano", "acoes_extensao"]]


def main():
    eligible = pd.read_parquet(PROCESSED / "elegiveis.parquet")
    rng = np.random.default_rng(SEED)
    MOCK_DIR.mkdir(parents=True, exist_ok=True)

    outputs = {
        "ensino_ano": mock_teaching(eligible, rng),
        "pesquisa_ano": mock_research(eligible, rng),
        "extensao_ano": mock_extension(eligible, rng),
    }
    for name, df in outputs.items():
        df.to_parquet(MOCK_DIR / f"{name}.parquet", index=False)
        print(f"{name}: {len(df)} linhas, {df['id_servidor'].nunique()} docentes")


if __name__ == "__main__":
    main()
