"""HTML das telas (Ranking, Professor, Metodologia), fiel ao protótipo em docs/Ranking Docentes UFRN."""
from __future__ import annotations

import base64
from dataclasses import dataclass
from functools import cache
from html import escape
from io import BytesIO
from pathlib import Path

import pandas as pd
from PIL import Image, ImageOps

from src.common.raw_io import PERIOD_YEARS
from src.interface import view_model as vm

SCREENS = [("ranking", "Ranking"), ("professor", "Professor"), ("metodo", "Metodologia")]
DIMENSION_KEYS = {"teaching": "e", "research": "p", "extension": "x"}
INDICATOR_LABELS = {
    "avaliacao": "Avaliação dos alunos",
    "aprovacao": "Aprovação",
    "trancamento": "Trancamento (inverso)",
    "reprovacao": "Reprovação (inversa)",
    "projetos_ensino": "Projetos de ensino",
    "producao": "Produção científica",
    "projetos_pesquisa": "Projetos coordenados",
    "bolsistas_ic": "Bolsistas de IC",
    "acoes_extensao": "Ações coordenadas",
}
AUTHORS_DIR = Path(__file__).parent / "static" / "autores"
PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".webp"}
PHOTO_SIZE = (800, 1000)  # 4:5, ~3× o card, nítido também em telas retina
# (nome, função, foto em static/autores/); foto ausente mostra o placeholder do design
AUTHORS = [
    ("Ana Beatriz", "TADS · UFRN · Dev full stack", "foto-bia.jpg"),
    ("Alan Deyvison", "TADS · UFRN · Dev full stack", "foto-alan.jpg"),
    ("Davi Santos", "TADS · UFRN · Dev full stack", "foto-davi.jpg"),
]
LIMITS = [
    ("Mede atuação, não competência.",
     "O score reflete o que está registrado nos sistemas da UFRN entre 2017 e 2019, não a qualidade do professor."),
    ("Reprovação alta não é professor ruim.",
     "Disciplinas introdutórias e de alta exigência reprovam mais por natureza; por isso o peso é baixo (5%)."),
    ("Avaliação concentrada no topo.",
     "A mediana da avaliação dos alunos é ≈ 9,6, o que reduz a capacidade de diferenciar docentes."),
    ("Participação integral na avaliação.",
     "Assume-se que todo o corpo discente avaliou; turmas com poucos respondentes podem distorcer a nota."),
    ("Produção ausente não é zero.",
     "Quando não há registro de produção no ano, o indicador fica ausente e não é tratado como nenhuma produção."),
    ("Ponte id_docente → siape.",
     "O cruzamento entre bases depende de uma tabela de correspondência; falhas aqui removem docentes ou dados."),
    ("Extensão ligada por nome.",
     "As ações de extensão são associadas ao docente pelo nome único, o que pode gerar perdas em homônimos."),
    ("Afastamentos ainda não são considerados.",
     "Josenalde Barbosa de Oliveira teve dois afastamentos por cooperação científica registrados pela UFRN em 2017 "
     "(01/02–02/07 e 06/07–19/12). Sem turmas válidas de graduação naquele ano, ficou com peso preenchido "
     "de 55%, abaixo do mínimo de 75%, e não recebe score. O sistema ainda não distingue esse afastamento "
     "de outras causas de dados incompletos."),
]

# Geometria do gráfico de notas por ano (mesma do protótipo)
CHART_W, CHART_H, PAD_L, PAD_R, PAD_T, PAD_B = 560, 230, 34, 24, 10, 30
LABEL_SPACE = 48  # rótulos "A 45,3" no fim das linhas ficam dentro do SVG, sem invadir a coluna ao lado


@dataclass
class UiState:
    screen: str = "ranking"
    query: str = ""
    center: str = vm.ALL
    profile: str = vm.ALL
    tab: str = "all"  # all | score | inc; "all" só vale durante a busca
    limit: int = vm.PAGE_SIZE
    selected: str | None = None
    detail_query: str = ""
    show_table: bool = False
    theme: str = "claro"


def esc(value) -> str:
    return escape(str(value), quote=True)


def act(action: str, value=None) -> str:
    """Atributos de um elemento clicável que vira evento no Python."""
    return f'data-action="{action}"' + (f' data-value="{esc(value)}"' if value is not None else "")


def tip(*lines: str) -> str:
    """Tooltip de hover desenhado pelo ui.js; a primeira linha vira o título."""
    return f'data-tip="{esc(chr(10).join(lines))}"'


def badge(person: pd.Series, prefix: str = "", large: bool = False) -> str:
    key = person["key"] if isinstance(person["key"], str) else "n"
    label = person["rotulo"] if key == "n" else f"{prefix}{person['rotulo']}"
    return f'<span class="badge badge-{key}{" is-lg" if large else ""}">{esc(label)}</span>'


def alert_icon() -> str:
    return '<span class="rk-alert-icon">!</span>'


def search_box(field: str, value: str, wide: bool = False) -> str:
    return (f'<label class="rk-search{" is-wide" if wide else ""}"><span class="rk-search-icon"></span>'
            f'<input data-input="{field}" value="{esc(value)}" placeholder="Buscar docente" autocomplete="off"></label>')


# ---------- Moldura ----------

def header(screen: str) -> str:
    tabs = "".join(
        f'<button class="rk-tab{" is-active" if screen == key else ""}" {act("nav", key)}>{label}</button>'
        for key, label in SCREENS
    )
    return (
        '<header class="rk-header"><div class="rk-wrap rk-header-inner">'
        f'<div class="rk-brand" {act("nav", "ranking")}>Ranking UFRN</div>'
        f'<nav class="rk-nav">{tabs}<button class="rk-theme" title="Alternar tema" {act("theme")}>'
        '<span class="rk-theme-icon"></span></button></nav></div></header>'
    )


def footer(sources: dict[str, str]) -> str:
    items = []
    for name, label in vm.SOURCE_LABELS.items():
        origin = sources.get(name, "ausente")
        real = origin == "real"
        title = f"{label} · {'dado real' if real else 'dado sintético (mock)' if origin == 'mock' else 'sem dado'}"
        items.append(f'<span title="{esc(title)}"><span class="rk-source-dot{"" if real else " is-mock"}"></span>{esc(label)}</span>')
    return (
        '<footer class="rk-wrap rk-footer"><span>Origem dos dados</span>' + "".join(items)
        + '<span class="spacer"></span><span>● real · ○ sintético</span></footer>'
    )


def page(state: UiState, body: str, sources: dict[str, str]) -> str:
    return f'<div class="rk">{header(state.screen)}{body}{footer(sources)}</div>'


def ranking_intro() -> str:
    return ('<h1 class="rk-h1">Ranking de docentes da UFRN</h1>'
            '<p class="rk-lead">Descubra quais professores combinam com você: mais sala de aula, '
            'mais pesquisa ou mais extensão.</p>')


def loading_screen() -> str:
    kpis = "".join('<div style="display:grid;gap:8px"><div class="sk" style="height:34px;width:60%"></div>'
                   '<div class="sk is-light" style="height:12px;width:40%"></div></div>' for _ in range(4))
    rows = "".join('<div class="rk-skel-row"><div class="sk is-light" style="width:24px;height:10px"></div>'
                   '<div class="sk" style="width:200px;height:10px"></div><div class="spacer"></div>'
                   '<div class="sk is-light" style="width:160px;height:10px"></div></div>' for _ in range(10))
    return (f'<main class="rk-wrap rk-main">{ranking_intro()}<div class="rk-skel-kpis">{kpis}</div>'
            f'<div class="rk-skel-rows">{rows}</div>'
            '<p style="margin-top:20px;font-size:13px;color:var(--ink3)">Carregando tabelas…</p></main>')


def empty_screen() -> str:
    return (f'<main class="rk-wrap rk-main">{ranking_intro()}<div class="rk-no-data">'
            '<span class="rk-no-data-title">Nenhuma tabela de dados encontrada.</span>'
            '<span class="ink2" style="max-width:56ch">Rode o pipeline de dados para gerar elegíveis, notas e scores. '
            'A página atualiza assim que os arquivos estiverem disponíveis.</span></div></main>')


# ---------- 1. Ranking ----------

def ranking_screen(ds: vm.Dataset, state: UiState, ranked: pd.DataFrame, incomplete: pd.DataFrame) -> str:
    kpis = "".join(f'<div class="rk-kpi"><span class="rk-kpi-value">{esc(v)}</span>'
                   f'<span class="rk-kpi-label">{esc(label)}</span></div>'
                   for v, label in vm.summary(ranked, incomplete, ds.profiles))
    centers = sorted(ds.people["centro"].unique(), key=vm.normalize)
    center_options = [(vm.ALL, "Todos os centros")] + [(c, c) for c in centers]
    chips = [(vm.ALL, "Todos", "var(--ink3)")] + [
        (code, row["rotulo"], f"var(--{row['key']})") for code, row in ds.profiles.iterrows()
    ]
    chips_html = "".join(
        f'<button class="rk-chip{" is-active" if state.profile == code else ""}" {act("profile", code)}>'
        f'<span class="dot" style="background:{dot}"></span>{esc(label)}</button>'
        for code, label, dot in chips
    )
    # Na busca, nenhuma aba marcada = todos (com score primeiro); clicar numa aba filtra. Sem busca, a lista é o ranking
    searching = bool(vm.normalize(state.query))
    tab = "score" if state.tab == "all" and not searching else state.tab
    tabs = [("score", "Com score", len(ranked)), ("inc", "Sem score", len(incomplete))]
    list_tabs = "".join(
        f'<button class="rk-list-tab{" is-active" if tab == key else ""}" {act("tab", key)}>'
        f'{label} ({vm.fmt_int(n)})</button>'
        for key, label, n in tabs
    )
    if tab == "inc":
        table = incomplete_table(incomplete, state.limit)
    elif tab == "all":
        table = scored_table(pd.concat([ranked, incomplete]), state.limit)
    else:
        table = scored_table(ranked, state.limit)
    return (
        f'<main class="rk-wrap rk-main">{ranking_intro()}'
        f'<section class="rk-kpis">{kpis}</section>'
        f'<section class="rk-filters">{search_box("query", state.query, wide=True)}'
        f'{dropdown("center", center_options, state.center)}'
        f'<div class="rk-segmented">{chips_html}</div><div class="spacer"></div>'
        f'<div class="rk-list-tabs">{list_tabs}</div></section>{table}</main>'
    )


def dropdown(action: str, options: list[tuple[str, str]], current: str) -> str:
    """Lista própria no lugar do <select> nativo, que fecha sozinho dentro do Streamlit."""
    label = next((text for value, text in options if value == current), options[0][1])
    items = "".join(
        f'<button class="rk-option{" is-active" if value == current else ""}" role="option" '
        f'aria-selected="{"true" if value == current else "false"}" {act(action, value)}>{esc(text)}</button>'
        for value, text in options
    )
    return (f'<div class="rk-dropdown" data-dropdown>'
            f'<button class="rk-select" data-toggle aria-haspopup="listbox"><span class="ellipsis">{esc(label)}</span>'
            f'<span class="rk-caret"></span></button><div class="rk-menu" role="listbox">{items}</div></div>')


def pager(shown: int, total: int, suffix: str = "") -> str:
    label = f"Mostrando {vm.fmt_int(shown)} de {vm.fmt_int(total)}{suffix}" if total else ""
    more = f'<button class="rk-button" {act("more")}>Mostrar mais {vm.PAGE_SIZE}</button>' if total > shown else ""
    return f'<div class="rk-pager"><span>{label}</span>{more}</div>'


def score_cells(p: pd.Series) -> str:
    """Score + Destaque/Evolução/Consistência; sem score, o aviso âmbar ocupa essas quatro colunas."""
    if p["incompleto"]:
        reason = esc(p["motivo_incompleto"])
        return (f'<span class="rk-reason" style="grid-column:span 4">{alert_icon()}'
                f'<span class="ellipsis" title="{reason}">Sem score · {reason}</span></span>')
    return (f'<span class="rk-scorebar"><span class="rk-scorebar-track"><span class="rk-scorebar-fill" '
            f'style="width:{float(p["score"]):.1f}%"></span></span>'
            f'<span class="rk-scorebar-value">{vm.fmt_decimal(p["score"])}</span></span>'
            f'<span class="rk-cell-sm right">{vm.fmt_decimal(p["destaque"])}</span>'
            f'<span class="rk-cell-sm right">{vm.fmt_decimal(p["evolucao"])}</span>'
            f'<span class="rk-cell-sm right">{vm.fmt_decimal(p["consistencia"])}</span>')


def scored_table(ranked: pd.DataFrame, limit: int) -> str:
    head = ('<div class="rk-grid-score rk-thead"><span>#</span><span>Docente</span><span>Centro</span><span>Perfil</span>'
            '<span>Score</span><span class="right" title="Destaque · 50% do score">Destaque</span>'
            '<span class="right" title="Evolução · 30% do score">Evolução</span>'
            '<span class="right" title="Consistência · 20% do score">Consist.</span></div>')
    rows = []
    for siape, p in ranked.head(limit).iterrows():
        rows.append(
            f'<div class="rk-grid-score rk-row" {act("open", siape)}>'
            f'<span class="rk-pos">{vm.fmt_int(p["posicao"])}</span>'
            f'<span class="rk-name ellipsis" title="{esc(p["nome"])}">{esc(p["nome"])}</span>'
            f'<span class="rk-cell-sm ellipsis" title="{esc(p["centro"])}">{esc(p["centro"])}</span>'
            f'<span>{badge(p)}</span>'
            f'{score_cells(p)}</div>'
        )
    empty = ""
    if ranked.empty:
        empty = ('<div class="rk-empty-filter"><span class="rk-empty-title">Nenhum docente com esses filtros.</span>'
                 f'<button class="rk-link" {act("clear")}>Limpar filtros</button></div>')
    shown = min(limit, len(ranked))
    return (f'<section class="rk-table">{head}{"".join(rows)}{empty}'
            f'{pager(shown, len(ranked), " · clique numa linha para ver o detalhe")}</section>')


def incomplete_table(incomplete: pd.DataFrame, limit: int) -> str:
    head = ('<div class="rk-grid-inc rk-thead"><span>Docente</span><span>Centro</span><span>Perfil</span>'
            '<span>Motivo</span></div>')
    rows = "".join(
        f'<div class="rk-grid-inc rk-row is-short" {act("open", siape)}>'
        f'<span class="rk-name ellipsis" title="{esc(p["nome"])}">{esc(p["nome"])}</span>'
        f'<span class="rk-cell-sm ellipsis">{esc(p["centro"])}</span><span>{badge(p)}</span>'
        f'<span class="rk-reason">{alert_icon()}<span class="ellipsis" title="{esc(p["motivo_incompleto"])}">'
        f'{esc(p["motivo_incompleto"])}</span></span></div>'
        for siape, p in incomplete.head(limit).iterrows()
    )
    return ('<section class="rk-table"><p class="rk-inc-note">Docentes com menos de 75% dos indicadores preenchidos '
            f'em algum ano. Não recebem score nem posição.</p>{head}{rows}'
            f'{pager(min(limit, len(incomplete)), len(incomplete))}</section>')


# ---------- 2. Professor ----------

def professor_screen(ds: vm.Dataset, state: UiState, config: dict) -> str:
    person = ds.people.loc[state.selected]
    grades = vm.teacher_grades(ds, state.selected)
    hits = vm.search_hits(ds.people, state.detail_query)
    hits_html = ""
    if len(hits):
        hits_html = '<div class="rk-hits">' + "".join(
            f'<div class="rk-hit" {act("open", siape)}><span>{esc(h["nome"])}</span>'
            f'<span style="font-size:12px;color:var(--ink3)">{esc(h["centro"])}</span></div>'
            for siape, h in hits.iterrows()
        ) + "</div>"
    bar = (
        '<div class="rk-prof-bar"><div class="rk-prof-nav">'
        f'<button class="ink2" {act("nav", "ranking")}>← Ranking</button><span class="rk-divider-v"></span>'
        f'<button class="ink3" {act("step", -1)}>‹ anterior</button>'
        f'<button class="ink3" {act("step", 1)}>próximo ›</button></div>'
        f'<div class="rk-prof-search">{search_box("detail_query", state.detail_query)}{hits_html}</div></div>'
    )
    banner = ""
    if person["incompleto"]:
        text = vm.incomplete_text(grades, config["min_filled_weight"], person["motivo_incompleto"])
        banner = (f'<div class="rk-banner">{alert_icon()}<span><strong style="font-weight:500">Incompleto.</strong> '
                  f'{esc(text)} Por isso não há score nem posição.</span></div>')
    total = ds.ranked_total
    if person["incompleto"]:
        score, pos, pct = "—", "sem posição", "dados insuficientes"
    else:
        score = vm.fmt_decimal(person["score"])
        pos = f"#{vm.fmt_int(person['posicao'])} de {vm.fmt_int(total)}"
        pct = f"acima de {vm.percentile_above(person['posicao'], total)}% dos docentes"
    head = (
        '<section class="rk-prof-head"><div style="display:grid;gap:12px">'
        f'<h1 class="rk-h1">{esc(person["nome"])}</h1>'
        f'<div class="rk-prof-meta"><span>{esc(person["centro"])}</span><span style="color:var(--line)">·</span>'
        f'{badge(person, "Perfil ", large=True)}</div></div>'
        '<div class="rk-prof-score"><span class="rk-overline">Score</span>'
        f'<span class="rk-score-big">{score}</span><span class="mono ink2" style="font-size:13px">{pos}</span>'
        f'<span class="ink3" style="font-size:13px">{pct}</span></div></section>'
    )
    compose = "" if person["incompleto"] else composition(person, config, score)
    two = f'<section class="rk-two"><div>{grades_panel(grades, state.show_table)}</div><div>{profile_panel(ds, person, grades)}</div></section>'
    return f'<main class="rk-wrap rk-main-prof">{bar}{banner}{head}{compose}{two}{raw_indicators(ds, state.selected)}</main>'


def composition(person: pd.Series, config: dict, score: str) -> str:
    parts = vm.score_parts(person, config["final_score"])
    segments = "".join(
        f'<span style="width:{s["contribution"]:.2f}%;background:var(--{s["color"]})" {_part_tip(s)}></span>' for s in parts
    )
    cols = "".join(
        '<div style="display:grid;gap:2px">'
        f'<span style="display:flex;align-items:center;gap:8px;font-size:13px;color:var(--ink2)">'
        f'<span class="rk-swatch" style="background:var(--{s["color"]})"></span>{s["label"]} '
        f'<span class="ink3">· peso {vm.fmt_int(s["weight"])}%</span></span>'
        f'<span class="mono" style="font-size:15px">{vm.fmt_decimal(s["value"])} '
        f'<span class="ink3" style="font-size:13px">→ +{vm.fmt_decimal(s["contribution"])}</span></span>'
        f'<span class="ink3" style="font-size:12.5px">{esc(s["hint"])}</span></div>'
        for s in parts
    )
    return ('<section class="rk-compose"><div style="display:flex;justify-content:space-between;font-size:13px;color:var(--ink3)">'
            f'<span>Como o score se compõe</span><span>contribuição em pontos · total {score}</span></div>'
            f'<div class="rk-compose-bar">{segments}</div><div class="rk-compose-cols">{cols}</div></section>')


def _part_tip(part: dict) -> str:
    formula = f'{vm.fmt_decimal(part["value"])} × {vm.fmt_int(part["weight"])}% = +{vm.fmt_decimal(part["contribution"])} pontos'
    return tip(part["label"], formula, part["hint"])


def _y(value: float) -> float:
    return PAD_T + (100 - value) / 100 * (CHART_H - PAD_T - PAD_B)


def _x(index: int) -> float:
    return PAD_L + index * (CHART_W - PAD_L - PAD_R - 8) / 2


def grades_chart(grades: pd.DataFrame) -> str:
    specs = [("E", "Ensino", "nota_e", "var(--e)"), ("P", "Pesquisa", "nota_p", "var(--p)"),
             ("X", "Extensão", "nota_x", "var(--x)"), ("A", "Nota anual", "nota_a", "var(--ink)")]
    series = []
    for key, label, col, color in specs:
        points = [(i, float(v)) for i, v in enumerate(grades[col]) if not vm.is_missing(v)]
        if points:
            series.append({"key": key, "label": label, "color": color, "points": points, "last": _y(points[-1][1])})
    # Rótulos de fim de linha sem sobreposição
    previous = -99.0
    for s in sorted(series, key=lambda s: s["last"]):
        s["label_y"] = max(s["last"] + 4, previous + 14)
        previous = s["label_y"]
    grid = "".join(
        f'<line x1="34" x2="544" y1="{_y(v):.1f}" y2="{_y(v):.1f}" stroke="var(--line2)" stroke-width="1"></line>'
        f'<text x="24" y="{_y(v) + 4:.1f}" text-anchor="end" font-size="11" fill="var(--ink3)" font-family="IBM Plex Mono">{v}</text>'
        for v in (0, 25, 50, 75, 100)
    )
    years = "".join(f'<text x="{_x(i):.1f}" y="222" text-anchor="middle" font-size="12" fill="var(--ink2)" '
                    f'font-family="IBM Plex Mono">{y}</text>' for i, y in enumerate(PERIOD_YEARS))
    lines = []
    for s in series:
        width, radius = (3, 4) if s["key"] == "A" else (1.5, 3)
        pts = " ".join(f"{_x(i):.1f},{_y(v):.1f}" for i, v in s["points"])
        dots = "".join(
            f'<circle cx="{_x(i):.1f}" cy="{_y(v):.1f}" r="{radius}" fill="var(--bg)" stroke="{s["color"]}" stroke-width="2"></circle>'
            for i, v in s["points"]
        )
        lines.append(
            f'<polyline points="{pts}" fill="none" stroke="{s["color"]}" stroke-width="{width}" stroke-linejoin="round"></polyline>'
            f'{dots}<text x="552" y="{s["label_y"]:.1f}" font-size="11.5" fill="{s["color"]}" font-family="IBM Plex Mono" '
            f'font-weight="500">{s["key"]} {vm.fmt_decimal(s["points"][-1][1])}</text>'
        )
    return (f'<svg class="rk-chart" viewBox="0 0 {CHART_W + LABEL_SPACE} {CHART_H}">{grid}{years}{"".join(lines)}'
            f'{_year_hits(grades, specs)}</svg>')


def _year_hits(grades: pd.DataFrame, specs: list[tuple[str, str, str, str]]) -> str:
    """Faixa invisível por ano: no hover mostra a linha-guia e as quatro notas do ano."""
    half = (_x(1) - _x(0)) / 2
    hits = []
    for i, (year, g) in enumerate(grades.iterrows()):
        lines = [str(year)] + [f"{label} {key}: {vm.fmt_decimal(g[col])}" for key, label, col, _ in specs]
        if not vm.is_missing(g["incompleto_ano"]) and bool(g["incompleto_ano"]):
            lines.append(f"Ano incompleto · peso preenchido {vm.fmt_int(g['peso_preenchido'])}")
        left, right = max(0.0, _x(i) - half), min(float(CHART_W), _x(i) + half)
        hits.append(
            f'<g class="rk-chart-hit" {tip(*lines)}>'
            f'<line class="rk-chart-guide" x1="{_x(i):.1f}" x2="{_x(i):.1f}" y1="{PAD_T}" y2="{CHART_H - PAD_B}"></line>'
            f'<rect x="{left:.1f}" y="0" width="{right - left:.1f}" height="{CHART_H}" fill="none" pointer-events="all"></rect></g>'
        )
    return "".join(hits)


def grades_table(grades: pd.DataFrame) -> str:
    head = ('<div class="rk-ytable-row rk-ytable-head"><span>Ano</span><span class="right">Ensino E</span>'
            '<span class="right">Pesquisa P</span><span class="right">Extensão X</span><span class="right">Anual A</span>'
            '<span class="right">Peso preench.</span><span class="right">Incompleto</span></div>')
    rows = []
    for year, g in grades.iterrows():
        low = bool(g["incompleto_ano"]) if not vm.is_missing(g["incompleto_ano"]) else False
        color = "var(--warn-i)" if low else "var(--ink2)"
        rows.append(
            f'<div class="rk-ytable-row rk-ytable-body"><span class="ink2">{year}</span>'
            f'<span class="right">{vm.fmt_decimal(g["nota_e"])}</span><span class="right">{vm.fmt_decimal(g["nota_p"])}</span>'
            f'<span class="right">{vm.fmt_decimal(g["nota_x"])}</span>'
            f'<span class="right" style="font-weight:500">{vm.fmt_decimal(g["nota_a"])}</span>'
            f'<span class="right" style="color:{color}">{vm.fmt_int(g["peso_preenchido"])}</span>'
            f'<span class="right" style="color:{color}">{"sim" if low else "não"}</span></div>'
        )
    return f'<div class="rk-ytable">{head}{"".join(rows)}</div>'


def grades_panel(grades: pd.DataFrame, show_table: bool) -> str:
    legend = "".join(f'<span><span style="width:14px;height:{h};background:{c}"></span>{label}</span>'
                     for label, c, h in [("Ensino E", "var(--e)", "2px"), ("Pesquisa P", "var(--p)", "2px"),
                                         ("Extensão X", "var(--x)", "2px"), ("Nota anual A", "var(--ink)", "3px")])
    body = grades_table(grades) if show_table else grades_chart(grades)
    return ('<div style="display:flex;justify-content:space-between;align-items:baseline">'
            '<h2 class="rk-h2">Notas por ano</h2>'
            f'<button class="rk-link" style="font-size:13px" {act("toggle_table")}>{"ver gráfico" if show_table else "ver tabela"}</button></div>'
            f'<div class="rk-legend">{legend}</div>{body}')


def profile_panel(ds: vm.Dataset, person: pd.Series, grades: pd.DataFrame) -> str:
    title = '<h2 class="rk-h2">Docente × perfil</h2>'
    shares = vm.dimension_shares(grades)
    if person["perfil"] not in ds.profiles.index or shares["e"] is None:
        return (f'{title}<p class="ink2" style="margin-top:10px;font-size:12.5px">Sem perfil: falta a média de alguma '
                'dimensão no período.</p>')
    centroid = ds.profiles.loc[person["perfil"]]
    items = "".join(
        f'<div class="rk-cmp-item" {_share_tip(name, shares[k], person["rotulo"], centroid[f"centroide_{k}"])}>'
        '<div style="display:flex;justify-content:space-between;font-size:13px">'
        f'<span class="ink2">{name}</span><span class="mono" style="white-space:nowrap">{vm.fmt_percent(shares[k])} '
        f'<span class="ink3">/ {vm.fmt_percent(centroid[f"centroide_{k}"])}</span></span></div>'
        f'<div class="rk-bar8"><div style="height:100%;width:{shares[k] * 100:.1f}%;background:var(--{k})"></div></div>'
        f'<div class="rk-bar3"><div style="width:{centroid[f"centroide_{k}"] * 100:.1f}%"></div></div></div>'
        for k, name in vm.DIMENSIONS.items()
    )
    legend = ('<div style="display:flex;gap:18px;font-size:12px;color:var(--ink3)">'
              '<span style="display:flex;align-items:center;gap:6px"><span style="width:14px;height:8px;background:var(--ink2)"></span>docente</span>'
              '<span style="display:flex;align-items:center;gap:6px"><span style="width:14px;height:3px;background:var(--ink3)"></span>centro do perfil</span></div>')
    return (f'{title}<p class="ink2" style="margin-top:10px;font-size:12.5px">Peso de cada dimensão na média 2017–2019 '
            f'do docente, comparado ao centro do perfil {esc(person["rotulo"])}.</p>'
            f'<div class="rk-cmp">{items}{legend}</div>')


def _share_tip(dimension: str, share: float, profile: str, center: float) -> str:
    return tip(dimension,
               f"Barra grossa (docente): {dimension} é {vm.fmt_percent(share)} das atividades do docente, "
               "na média 2017–2019. As três dimensões somam 100%.",
               f"Linha fina (perfil {profile}): {vm.fmt_percent(center)}, a mistura típica dos docentes desse perfil.")


def _spark(values: list) -> str:
    points = [(i, float(v)) for i, v in enumerate(values) if not vm.is_missing(v)]
    if not points:
        return ""
    top = max(v for _, v in points) or 1
    coords = [(i * 28, 16 - v / top * 14) for i, v in points]
    line = " ".join(f"{x},{y:.1f}" for x, y in coords)
    area = f"{coords[0][0]},16 {line} {coords[-1][0]},16"
    return (f'<polygon points="{area}" fill="currentColor" fill-opacity="0.18" stroke="none"></polygon>'
            '<line x1="0" x2="56" y1="16" y2="16" stroke="var(--line)" stroke-width="1"></line>'
            f'<polyline points="{line}" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"></polyline>')


def _missing_title(indicator: str, year: int, reason) -> str:
    if indicator == "producao":
        return f"Produção não registrada em {year}. Ausente não é zero"
    if indicator == "projetos_pesquisa":
        return f"Sem dado de projetos em {year} no SIGAA; peso redistribuído para produção e bolsistas"
    return f"Sem dado em {year}: {reason}" if isinstance(reason, str) and reason else f"Sem dado em {year}"


def raw_indicators(ds: vm.Dataset, siape: str) -> str:
    pct = vm.fmt_percent
    cards = [
        ("Ensino", "50%", "e", ds.teaching, "motivo_ausencia_ensino", [
            ("Avaliação dos alunos (0–10)", "avaliacao", vm.fmt_decimal), ("Aprovação", "aprovacao", pct),
            ("Trancamento", "trancamento", pct), ("Reprovação", "reprovacao", pct),
            ("Projetos de ensino", "projetos_ensino", vm.fmt_int), ("Turmas válidas", "n_turmas_validas", vm.fmt_int),
            ("Respondentes", "n_respondentes", vm.fmt_int)]),
        ("Pesquisa", "35%", "p", ds.research, "motivo_ausencia_pesquisa", [
            ("Produção (pontos)", "producao", vm.fmt_decimal), ("Projetos de pesquisa", "projetos_pesquisa", vm.fmt_int),
            ("Bolsistas de IC", "bolsistas_ic", vm.fmt_int)]),
        ("Extensão", "15%", "x", ds.extension, "motivo_ausencia_extensao", [
            ("Ações de extensão", "acoes_extensao", vm.fmt_int)]),
    ]
    html_cards = []
    for title, weight, key, table, reason_col, indicators in cards:
        if table is None:
            continue
        rows = table[table["siape"] == siape].set_index("ano").reindex(PERIOD_YEARS)
        body = []
        for label, col, fmt in indicators:
            values = rows[col].tolist() if col in rows else [None] * len(PERIOD_YEARS)
            cells = []
            for year, value in zip(PERIOD_YEARS, values):
                if vm.is_missing(value):
                    reason = rows.at[year, reason_col] if reason_col in rows else None
                    cells.append(f'<span class="is-missing" title="{esc(_missing_title(col, year, reason))}">—</span>')
                else:
                    cells.append(f"<span>{fmt(value)}</span>")
            body.append(
                f'<div class="rk-ind"><span class="ink2" style="font-size:13px">{label}</span>'
                f'<svg class="rk-spark" width="56" height="16" viewBox="0 0 56 16" style="color:var(--{key})">{_spark(values)}</svg>'
                f'<span class="rk-ind-vals">{"".join(cells)}</span></div>'
            )
        html_cards.append(
            '<div class="rk-card"><div class="rk-card-head">'
            f'<span class="rk-card-title"><span class="dot" style="width:8px;height:8px;background:var(--{key})"></span>{title}</span>'
            f'<span class="ink3" style="font-size:12px">peso {weight}</span></div>{"".join(body)}</div>'
        )
    return ('<section class="rk-raw"><div style="display:flex;justify-content:space-between;align-items:baseline;gap:16px">'
            '<h2 class="rk-h2">Indicadores brutos</h2><span class="ink3" style="font-size:13px">Valores antes da '
            'normalização · 2017 · 2018 · 2019 · “—” = ausente (passe o mouse)</span></div>'
            f'<div class="rk-raw-cards">{"".join(html_cards)}</div></section>')


# ---------- 3. Metodologia ----------

def _weights_html(config: dict) -> tuple[str, str, str]:
    """Barra das dimensões, sub-barra dos indicadores e listas de pesos, a partir do config."""
    dims = config["dimensions"]
    totals = {name: sum(w.values()) for name, w in dims.items()}
    names = {n: vm.DIMENSIONS[DIMENSION_KEYS[n]] for n in dims}
    top = "".join(f'<div style="flex:{totals[n]};background:var(--{DIMENSION_KEYS[n]})" '
                  f'{tip(names[n], f"{vm.fmt_int(totals[n])}% da nota anual")}>'
                  f'{names[n]} {vm.fmt_int(totals[n])}%</div>' for n in dims)
    sub = "".join(f'<div style="flex:{w};background:var(--{DIMENSION_KEYS[n]}-t)" '
                  f'{tip(INDICATOR_LABELS.get(ind, ind), f"{names[n]} · {vm.fmt_int(w)}% da nota anual")}></div>'
                  for n, ws in dims.items() for ind, w in ws.items())
    lists = "".join(
        f'<div style="flex:{totals[n]}">' + "".join(
            f'<span class="row"><span>{INDICATOR_LABELS.get(ind, ind)}</span>'
            f'<span class="mono" style="color:var(--{DIMENSION_KEYS[n]}-i)">{vm.fmt_int(w)}%</span></span>'
            for ind, w in ws.items()
        ) + "</div>"
        for n, ws in dims.items()
    )
    return top, sub, lists


def _redistribution(config: dict) -> tuple[str, str]:
    research = config["dimensions"]["research"]
    total = sum(research.values())
    kept = {k: v for k, v in research.items() if k != "projetos_pesquisa"}
    scaled = {k: v * total / sum(kept.values()) for k, v in kept.items()}
    style = {"producao": "background:var(--p);color:var(--bg)",
             "projetos_pesquisa": "background:var(--p-t);color:var(--p-i)",
             "bolsistas_ic": "background:var(--p);color:var(--bg);opacity:0.75"}
    short = {"producao": "Produção", "projetos_pesquisa": "Projetos", "bolsistas_ic": "Bolsistas"}
    before = "".join(f'<div style="flex:{w};{style[k]}" {tip(INDICATOR_LABELS[k], f"{vm.fmt_int(w)}% da nota anual em 2017–2018")}>'
                     f'{short[k]} {vm.fmt_int(w)}</div>' for k, w in research.items())
    after = "".join(f'<div style="flex:{w:.2f};{style[k]}" {tip(INDICATOR_LABELS[k], f"{vm.fmt_decimal(w)}% da nota anual em 2019")}>'
                    f'{short[k]} {vm.fmt_int(w)}</div>' for k, w in scaled.items())
    return before, after


def method_screen(ds: vm.Dataset | None, config: dict) -> str:
    final = config["final_score"]
    toc = "".join(f'<a href="#{key}" {act("scroll", key)}>{label}</a>' for key, label in [
        ("mede", "O que o ranking mede"), ("recorte", "Recorte"), ("periodo", "Por que 2017–2019"),
        ("indicadores", "Indicadores por dimensão"),
        ("redistribuicao", "Redistribuição de 2019"), ("scores", "Como ler os scores"), ("limitacoes", "Limitações"),
        ("autores", "Autores")])
    flow = (
        '<div class="rk-flow"><div class="rk-flow-line">'
        '<span class="rk-flow-box">Dados SIGAA</span><span class="ink3">→</span>'
        '<span class="rk-flow-box">Indicadores</span><span class="ink3">→</span>'
        '<span class="rk-flow-box">Notas <span style="color:var(--e-i);font-weight:500">E</span>'
        '<span style="color:var(--p-i);font-weight:500">P</span><span style="color:var(--x-i);font-weight:500">X</span>'
        '<span class="mono ink3" style="font-size:12px">0–100</span></span><span class="ink3">→</span>'
        '<span class="rk-flow-box is-strong">Nota anual A <span class="mono ink3" style="font-size:12px">50·35·15</span></span>'
        '</div><div class="rk-flow-line" style="padding-left:48px"><span class="ink3">↳</span>'
        '<span class="rk-flow-box">Perfis (K-Means)</span><span class="ink3">→</span>'
        '<span class="rk-flow-box">Destaque + Evolução + Consistência</span><span class="ink3">→</span>'
        '<span class="rk-flow-box is-final">Score</span></div></div>'
    )
    components = (
        '<div class="rk-stack" style="margin-top:24px;height:40px">'
        f'<div style="flex:{final["highlight"]};background:var(--s1)">Destaque {final["highlight"]}%</div>'
        f'<div style="flex:{final["evolution"]};background:var(--s2)">Evolução {final["evolution"]}%</div>'
        f'<div style="flex:{final["consistency"]};background:var(--s3)">Consist. {final["consistency"]}%</div></div>'
        '<div style="margin-top:8px;display:flex;gap:2px;font-size:12.5px;color:var(--ink3)">'
        f'<span style="flex:{final["highlight"]};padding-right:12px">Quão acima da média do seu perfil o docente está.</span>'
        f'<span style="flex:{final["evolution"]};padding-right:12px">Tendência de melhora entre 2017 e 2019.</span>'
        f'<span style="flex:{final["consistency"]}">Estabilidade entre os anos.</span></div>'
    )
    if ds is not None:
        stats = [(len(ds.people), "docentes elegíveis"), (ds.ranked_total, "com score"),
                 (len(ds.people) - ds.ranked_total, f"incompletos (peso &lt; {config['min_filled_weight']})")]
        stats_html = '<div class="rk-stats">' + "".join(
            f'<div class="rk-stat"><span class="rk-stat-value">{vm.fmt_int(n)}</span>'
            f'<span class="ink3" style="font-size:13px">{label}</span></div>' for n, label in stats) + "</div>"
    else:
        stats_html = ""
    top, sub, lists = _weights_html(config)
    before, after = _redistribution(config)
    limits = "".join(
        f'<div class="rk-limit"><span class="mono ink3" style="font-size:12px;padding-top:2px">{i:02d}</span>'
        f'<span style="font-weight:500;font-size:15px">{esc(t)}</span><span></span>'
        f'<span class="ink2" style="font-size:13.5px;text-wrap:pretty">{esc(d)}</span></div>'
        for i, (t, d) in enumerate(LIMITS, start=1)
    )
    return (
        '<main class="rk-wrap rk-main-method">'
        f'<aside class="rk-toc"><span class="ink3" style="font-size:11.5px;letter-spacing:0.06em;text-transform:uppercase;'
        f'margin-bottom:4px">Nesta página</span>{toc}</aside><article style="min-width:0">'
        '<h1 class="rk-h1">Metodologia e limitações</h1>'
        '<p class="rk-lead" style="max-width:64ch">Como a nota de cada docente é calculada a partir dos dados públicos '
        f'do SIGAA, e o que ela não consegue dizer.</p>{flow}'
        '<section id="mede" class="rk-section is-narrow"><h2 class="rk-h2-lg">O que o ranking mede</h2>'
        '<p class="rk-prose" style="margin:0 0 14px">Cada docente recebe, por ano, uma nota de 0 a 100 em três dimensões: '
        '<strong style="color:var(--e-i)">E</strong>nsino, <strong style="color:var(--p-i)">P</strong>esquisa e '
        'e<strong style="color:var(--x-i)">X</strong>tensão, abreviadas como E, P e X. Elas se combinam na '
        '<strong>nota anual A</strong>, com pesos de 50%, 35% e 15%. Com as notas médias, um K-Means agrupa os docentes '
        'em três perfis de atuação. O score final compara o docente com o próprio perfil, não com a universidade inteira.</p>'
        f'{components}<blockquote class="rk-quote">O score é um retrato da atuação registrada nos sistemas, não uma '
        'medida de competência docente.</blockquote></section>'
        '<section id="recorte" class="rk-section is-narrow"><h2 class="rk-h2-lg">Recorte</h2>'
        '<p class="rk-prose">O período coberto é 2017, 2018 e 2019. Há <strong>viés de sobrevivência</strong>: docentes '
        f'que saíram da UFRN depois de 2019 não constam mais no cadastro atual e, portanto, ficam de fora.</p>{stats_html}</section>'
        f'{period_section()}'
        '<section id="indicadores" class="rk-section"><h2 class="rk-h2-lg">Indicadores por dimensão</h2>'
        '<p class="rk-prose">Peso de cada indicador na nota anual. A barra de cima mostra as dimensões; a de baixo, como '
        'cada uma se divide.</p>'
        f'<div class="rk-stack" style="margin-top:28px;height:34px">{top}</div>'
        f'<div style="margin-top:3px;display:flex;gap:2px;height:22px">{sub}</div>'
        f'<div class="rk-weights">{lists}</div>'
        '<p class="rk-note"><strong>Produção científica:</strong> soma de quantidade × pontos por tipo de produção, '
        'normalizada pelo P95 do centro (ou da UFRN, em centros com menos de 20 docentes) e limitada a 100.</p></section>'
        '<section id="redistribuicao" class="rk-section"><h2 class="rk-h2-lg">Redistribuição de 2019</h2>'
        '<p class="rk-prose">Os projetos de pesquisa não têm dado em 2019. Para não penalizar ninguém, os 10% desse '
        'indicador são repartidos entre produção e bolsistas.</p><div class="rk-redis">'
        f'<span class="mono ink3" style="font-size:13px">2017–18</span><div class="rk-redis-bar">{before}</div>'
        f'<span class="mono ink3" style="font-size:13px">2019</span><div class="rk-redis-bar">{after}</div>'
        '<span></span><span class="ink3" style="font-size:12.5px">Projetos coordenados: 0 em 2019 · o total da '
        'Pesquisa continua 35%.</span></div></section>'
        f'{scores_section(ds, config)}'
        '<section id="limitacoes" class="rk-section"><h2 class="rk-h2-lg" style="margin-bottom:22px !important">Limitações</h2>'
        f'<div class="rk-limits">{limits}</div></section>{authors_section()}</article></main>'
    )


def period_section() -> str:
    """Por que a janela é 2017–2019: comparação das janelas medida no portal de dados da UFRN."""
    windows = ["2014–2016", "2017–2019", "2018–2020", "2023–2025"]
    chosen = 1
    # (critério, [(texto, ok) por janela])
    rows = [
        ("Produção científica", [("Só a cópia antiga", True), ("Sim", True), ("Sim", True), ("Não existe no portal", False)]),
        ("Projetos de pesquisa", [("Só a cópia antiga", True), ("2017–2018; 2019 vazio", True),
                                  ("2019 e 2020 vazios", False), ("Não existe no portal", False)]),
        ("Pandemia no período", [("Não", True), ("Não", True), ("Sim, 2020 remoto", False), ("Não", True)]),
        ("Docentes que já saíram", [("Mais perdas: 1.596 → 1.252", False), ("Menos perdas", True),
                                    ("Menos perdas", True), ("Menos perdas", True)]),
    ]
    head = '<div class="rk-period-row rk-period-head"><span></span>' + "".join(
        f'<span class="{"is-chosen" if i == chosen else ""}">{w}{" · escolhida" if i == chosen else ""}</span>'
        for i, w in enumerate(windows)) + "</div>"
    body = "".join(
        f'<div class="rk-period-row"><span class="ink2">{label}</span>' + "".join(
            f'<span class="{"is-chosen " if i == chosen else ""}{"" if ok else "warn-i"}">'
            f'{"" if ok else alert_icon()}{text}</span>'
            for i, (text, ok) in enumerate(cells)) + "</div>"
        for label, cells in rows
    )
    return (
        '<section id="periodo" class="rk-section"><h2 class="rk-h2-lg">Por que 2017–2019</h2>'
        '<p class="rk-prose">É a janela <strong>mais recente em que Ensino, Pesquisa e Extensão têm dados ao mesmo '
        'tempo</strong>, e ela termina antes da pandemia. Comparamos quatro janelas de três anos baixando os arquivos '
        'do portal de dados da UFRN:</p>'
        f'<div class="rk-period">{head}{body}</div>'
        '<p class="rk-note"><strong>Por que não a mais recente?</strong> O portal só tem produção científica até 2020 '
        'e projetos de pesquisa até 2019. Em 2023–2025, Pesquisa ficaria só com os bolsistas de IC (10% de 35%) e os '
        'perfis perderiam o sentido. <strong>Por que não uma mais antiga?</strong> O cadastro atual só lista quem ainda '
        'está na UFRN; quanto mais antiga a janela, mais docentes somem (em 2014–2016, de 1.596 para 1.252).</p>'
        '</section>'
    )


def scores_section(ds: vm.Dataset | None, config: dict) -> str:
    """Tabela com o que cada score mede, como é calculado e como ler o valor; e por que alguns não têm."""
    w = config["final_score"]
    rows = [
        ("Nota anual A", None, "base", "A atuação do docente em um ano.",
         "0,50 × E + 0,35 × P + 0,15 × X, de 0 a 100.",
         "É a matéria-prima dos três componentes abaixo."),
        ("Destaque D", w["highlight"], "s1", "Quanto o docente se sai melhor que os colegas do mesmo perfil.",
         "Percentil da média de A em 2017–2019, comparado só com o próprio perfil.",
         "80 = média acima de 80% dos docentes do perfil."),
        ("Evolução V", w["evolution"], "s2", "Se a nota anual melhorou ao longo do período.",
         "Percentil da inclinação da reta de A por ano, dentro do perfil.",
         "Alto = melhorou mais que os pares; não garante que a nota subiu."),
        ("Consistência C", w["consistency"], "s3", "Estabilidade da nota anual entre os anos.",
         "100 × (1 − desvio-padrão de A ÷ 50), limitado a 0–100.",
         "Premia quem é estável, mesmo em nível baixo; por isso pesa menos."),
        ("Score", None, "final", "A nota final usada no ranking.",
         f"{w['highlight'] / 100:.2f} × D + {w['evolution'] / 100:.2f} × V + {w['consistency'] / 100:.2f} × C"
         .replace(".", ","),
         "Empates exatos dividem a posição, e a seguinte não pula."),
    ]
    head = ('<div class="rk-score-table-row rk-score-table-head"><span>Score</span><span class="right">Peso</span>'
            '<span>O que mede</span><span>Como é calculado</span><span>Como ler</span></div>')
    body = []
    for name, weight, color, measures, formula, reading in rows:
        if color == "final":
            marker = '<span class="rk-swatch" style="background:var(--ink)"></span>'
        elif color == "base":
            marker = '<span class="rk-swatch" style="background:transparent;border:1px solid var(--ink3)"></span>'
        else:
            marker = f'<span class="rk-swatch" style="background:var(--{color})"></span>'
        body.append(
            f'<div class="rk-score-table-row{" is-final" if color == "final" else ""}">'
            f'<span class="rk-score-table-name">{marker}{name}</span>'
            f'<span class="mono right">{f"{weight}%" if weight is not None else "—"}</span>'
            f'<span class="ink2">{measures}</span><span class="mono rk-formula">{formula}</span>'
            f'<span class="ink2">{reading}</span></div>'
        )
    return ('<section id="scores" class="rk-section"><h2 class="rk-h2-lg">Como ler os scores</h2>'
            '<p class="rk-prose">Todos vão de 0 a 100. Destaque e Evolução são percentis: comparam o docente com '
            'quem atua de forma parecida (o mesmo perfil), não com a UFRN inteira.</p>'
            f'<div class="rk-score-table">{head}{"".join(body)}</div>'
            '<p class="rk-note"><strong>Exemplo:</strong> A = 50 · 56 · 59 em 2017 · 2018 · 2019. O desvio-padrão é 3,74, '
            'então C = 100 × (1 − 3,74 ÷ 50) = 92,5. Com D = 50 e V = 80, o score fica '
            f'0,50 × 50 + 0,30 × 80 + 0,20 × 92,5 = 67,5.</p>{missing_scores(ds, config)}</section>')


def missing_scores(ds: vm.Dataset | None, config: dict) -> str:
    minimum = config["min_filled_weight"]
    count = f"Hoje são {vm.fmt_int(len(ds.people) - ds.ranked_total)}, e eles" if ds is not None else "Esses docentes"
    return (
        '<div class="rk-missing"><div class="rk-missing-title">'
        f'{alert_icon()}<span>Por que alguns docentes não têm score</span></div>'
        '<p>O score exige os <strong>três anos completos</strong>. Um ano só conta quando os indicadores com dado '
        f'somam pelo menos <strong>{minimum}% do peso</strong> e há nota nas três dimensões (Ensino, Pesquisa e Extensão). '
        f'Sem a avaliação dos alunos (25%), o ano ainda fecha com {100 - 25}%; sem avaliação e sem produção (40%), fica '
        f'com 60% e não fecha.</p>'
        '<p>O dado ausente não vira zero: isso puniria quem apenas não tem registro no sistema. Por isso, em vez de uma '
        f'nota baixa, o docente fica sem score e sem posição. {count} aparecem na aba <strong>Sem score</strong> e na '
        'busca, com o ano e o motivo (ex.: <span class="mono">2018: peso preenchido 55 &lt; 75</span>).</p></div>'
    )


@cache
def author_photo(filename: str) -> str | None:
    """Foto recortada em 4:5 e reduzida com Lanczos, embutida como data URI no HTML."""
    path = AUTHORS_DIR / filename
    if path.suffix.lower() not in PHOTO_TYPES or not path.exists():
        return None
    # Reduzir aqui evita o navegador encolher ~9× de uma vez, o que serrilha e borra a foto
    with Image.open(path) as source:
        photo = ImageOps.fit(ImageOps.exif_transpose(source).convert("RGB"), PHOTO_SIZE, Image.Resampling.LANCZOS)
    buffer = BytesIO()
    photo.save(buffer, "JPEG", quality=90, subsampling=0, optimize=True)
    return f"data:image/jpeg;base64,{base64.b64encode(buffer.getvalue()).decode()}"


def authors_section() -> str:
    cards = []
    for number, (name, role, filename) in enumerate(AUTHORS, start=1):
        photo = author_photo(filename)
        image = (f'<img src="{photo}" alt="Foto de {esc(name)}">' if photo
                 else '<span class="rk-author-placeholder">Foto do autor</span>')
        cards.append(
            f'<figure class="rk-author"><div class="rk-author-photo">{image}</div>'
            f'<figcaption class="rk-author-caption"><span class="mono ink3" style="font-size:12px">{number:02d}</span>'
            f'<span class="rk-author-name">{esc(name)}</span>'
            f'<span class="ink2" style="font-size:13px">{esc(role)}</span></figcaption></figure>'
        )
    return ('<section id="autores" class="rk-section rk-authors"><div class="rk-authors-head">'
            '<h2 class="rk-h2-lg" style="margin:0 !important">Autores</h2>'
            '<span class="ink3" style="font-size:13px">Tecnologia em Análise e Desenvolvimento de Sistemas · UFRN</span>'
            f'</div><div class="rk-authors-grid">{"".join(cards)}</div></section>')
