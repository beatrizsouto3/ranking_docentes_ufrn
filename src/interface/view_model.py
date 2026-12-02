"""Dados das telas: junta as tabelas do contrato, filtra a lista e formata números (sem HTML)."""
from __future__ import annotations

import math
import unicodedata
from dataclasses import dataclass

import pandas as pd

from src.common.raw_io import PERIOD_YEARS

ALL = "Todos"
PAGE_SIZE = 25
DIMENSIONS = {"e": "Ensino", "p": "Pesquisa", "x": "Extensão"}
GRADE_KEYS = {"e": "nota_e", "p": "nota_p", "x": "nota_x"}
LOWER_PARTICLES = {"da", "das", "de", "di", "do", "dos", "du", "e"}
SOURCE_LABELS = {
    "elegiveis": "Elegíveis",
    "ensino_ano": "Ensino",
    "pesquisa_ano": "Pesquisa",
    "extensao_ano": "Extensão",
    "notas_ano": "Notas",
    "scores": "Scores",
}


def normalize(text: str) -> str:
    """Minúsculas e sem acento, para a busca por nome."""
    decomposed = unicodedata.normalize("NFD", str(text))
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn").lower().strip()


def display_name(name: str) -> str:
    """'MARIA DA SILVA' → 'Maria da Silva'."""
    words = str(name).split()
    return " ".join(
        w.lower() if i and w.lower() in LOWER_PARTICLES else w[:1].upper() + w[1:].lower()
        for i, w in enumerate(words)
    )


def is_missing(value) -> bool:
    return value is None or value is pd.NA or (isinstance(value, float) and math.isnan(value))


def fmt_decimal(value, digits: int = 1) -> str:
    if is_missing(value):
        return "—"
    return f"{float(value):.{digits}f}".replace(".", ",")


def fmt_int(value) -> str:
    if is_missing(value):
        return "—"
    return f"{int(round(float(value))):,}".replace(",", ".")


def fmt_percent(fraction) -> str:
    """Proporção 0–1 → '76%'."""
    if is_missing(fraction):
        return "—"
    return f"{round(float(fraction) * 100):d}%"


@dataclass
class Dataset:
    people: pd.DataFrame  # um docente por linha, indexado por siape
    profiles: pd.DataFrame  # indexado por perfil (P1, P2…)
    grades: pd.DataFrame
    teaching: pd.DataFrame | None
    research: pd.DataFrame | None
    extension: pd.DataFrame | None
    sources: dict[str, str]

    @property
    def ranked_total(self) -> int:
        return int((~self.people["incompleto"]).sum())


def _profile_key(label: str, position: int) -> str:
    """Cor do perfil pela dimensão que abre o rótulo ('Ensino', 'Pesquisa e Extensão'…)."""
    first = normalize(str(label).split(",")[0].split(" e ")[0])
    for key, name in DIMENSIONS.items():
        if first == normalize(name):
            return key
    return list(DIMENSIONS)[position % len(DIMENSIONS)]


def build_profiles(perfis: pd.DataFrame | None) -> pd.DataFrame:
    if perfis is None or perfis.empty:
        return pd.DataFrame(columns=["rotulo", "key", "centroide_e", "centroide_p", "centroide_x"])
    out = perfis.sort_values("perfil").reset_index(drop=True).copy()
    out["key"] = [_profile_key(label, i) for i, label in enumerate(out["rotulo"])]
    return out.set_index("perfil")


def build_dataset(tables: dict[str, pd.DataFrame | None], sources: dict[str, str]) -> Dataset | None:
    """None quando faltam as tabelas mínimas (elegíveis e scores)."""
    eligible, scores = tables.get("elegiveis"), tables.get("scores")
    if eligible is None or scores is None:
        return None
    profiles = build_profiles(tables.get("perfis"))
    people = eligible[["siape", "nome", "centro"]].merge(
        scores[["siape", "perfil", "destaque", "evolucao", "consistencia", "score", "posicao",
                "incompleto", "motivo_incompleto"]],
        on="siape", how="inner",
    )
    people["nome"] = people["nome"].map(display_name)
    people["busca"] = people["nome"].map(normalize)
    people["centro"] = people["centro"].fillna("—").astype(str)
    people["incompleto"] = people["incompleto"].fillna(True).astype(bool)
    people["rotulo"] = people["perfil"].map(profiles["rotulo"]).fillna("Sem perfil")
    people["key"] = people["perfil"].map(profiles["key"])
    grades = tables.get("notas_ano")
    if grades is None:
        grades = pd.DataFrame(columns=["siape", "ano", "nota_e", "nota_p", "nota_x", "nota_a",
                                       "peso_preenchido", "incompleto_ano"])
    return Dataset(
        people=people.set_index("siape", drop=False),
        profiles=profiles,
        grades=grades,
        teaching=tables.get("ensino_ano"),
        research=tables.get("pesquisa_ano"),
        extension=tables.get("extensao_ano"),
        sources=sources,
    )


def filter_people(people: pd.DataFrame, query: str = "", center: str = ALL,
                  profile: str = ALL) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(com score, por posição) e (incompletos, por nome) depois de busca, centro e perfil."""
    mask = pd.Series(True, index=people.index)
    if center != ALL:
        mask &= people["centro"] == center
    if profile != ALL:
        mask &= people["perfil"] == profile
    needle = normalize(query)
    if needle:
        mask &= people["busca"].str.contains(needle, regex=False)
    chosen = people[mask]
    ranked = chosen[~chosen["incompleto"]].sort_values(["posicao", "busca"])
    incomplete = chosen[chosen["incompleto"]].sort_values("busca")
    return ranked, incomplete


def summary(ranked: pd.DataFrame, incomplete: pd.DataFrame, profiles: pd.DataFrame) -> list[tuple[str, str]]:
    """KPIs do topo do ranking, recalculados com os filtros."""
    median = fmt_decimal(ranked["score"].median()) if len(ranked) else "—"
    common = "—"
    if len(ranked) and ranked["perfil"].notna().any():
        top = ranked["perfil"].value_counts().idxmax()
        label = profiles["rotulo"].get(top, "")
        common = f"{top} · {label}" if label else top
    return [
        (fmt_int(len(ranked)), "docentes com score"),
        (median, "score mediano"),
        (fmt_int(len(incomplete)), "incompletos (sem score)"),
        (common, "perfil mais comum"),
    ]


def search_hits(people: pd.DataFrame, query: str, limit: int = 6) -> pd.DataFrame:
    needle = normalize(query)
    if len(needle) < 2:
        return people.iloc[0:0]
    return people[people["busca"].str.contains(needle, regex=False)].sort_values("busca").head(limit)


def neighbor(people: pd.DataFrame, ranked: pd.DataFrame, incomplete: pd.DataFrame,
             siape: str, step: int) -> str:
    """Docente anterior/seguinte na lista filtrada atual (circular)."""
    current = people.loc[siape]
    pool = incomplete if current["incompleto"] else ranked
    if siape not in pool.index:
        pool = people[people["incompleto"] == current["incompleto"]]
        pool = pool.sort_values("busca") if current["incompleto"] else pool.sort_values(["posicao", "busca"])
    order = list(pool.index)
    return order[(order.index(siape) + step) % len(order)]


def teacher_grades(ds: Dataset, siape: str) -> pd.DataFrame:
    rows = ds.grades[ds.grades["siape"] == siape].sort_values("ano")
    return rows.set_index("ano").reindex(PERIOD_YEARS)


def incomplete_text(grades: pd.DataFrame, min_filled_weight: float, reason: str | None) -> str:
    """Frase da faixa âmbar: quais anos ficaram abaixo do peso mínimo."""
    low = grades[grades["peso_preenchido"] < min_filled_weight]
    if low.empty:
        return f"{str(reason or 'Faltam dados no período').capitalize().rstrip('.')}."
    minimum = fmt_int(min_filled_weight)
    weights = {fmt_int(w) for w in low["peso_preenchido"]}
    if len(weights) == 1:
        return f"Em {_join([str(y) for y in low.index])}, só {weights.pop()}% dos indicadores tinham dado; o mínimo é {minimum}%."
    parts = [f"{year} ({fmt_int(row['peso_preenchido'])}%)" for year, row in low.iterrows()]
    return f"Em {_join(parts)}, menos de {minimum}% dos indicadores tinham dado."


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " e " + items[-1]


def dimension_shares(grades: pd.DataFrame) -> dict[str, float | None]:
    """Proporção de cada dimensão na média do período (mesma base do K-Means dos perfis)."""
    means = {key: grades[col].mean() for key, col in GRADE_KEYS.items()}
    if any(is_missing(v) for v in means.values()) or sum(means.values()) <= 0:
        return {key: None for key in GRADE_KEYS}
    total = sum(means.values())
    return {key: value / total for key, value in means.items()}


def percentile_above(position, total: int) -> int:
    return math.floor((total - int(position)) / total * 100)


def score_parts(person: pd.Series, final_weights: dict[str, float]) -> list[dict]:
    """Contribuição em pontos de Destaque, Evolução e Consistência no score."""
    specs = [
        ("Destaque", "destaque", final_weights["highlight"], "s1",
         f"acima da média do perfil {person['rotulo']}"),
        ("Evolução", "evolucao", final_weights["evolution"], "s2", "tendência 2017 → 2019"),
        ("Consistência", "consistencia", final_weights["consistency"], "s3", "estabilidade entre os anos"),
    ]
    return [
        {"label": label, "value": float(person[col]), "weight": weight,
         "contribution": float(person[col]) * weight / 100, "color": color, "hint": hint}
        for label, col, weight, color, hint in specs
    ]
