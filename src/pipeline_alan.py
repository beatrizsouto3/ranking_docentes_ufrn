"""Pipeline da trilha do Alan: Pesquisa e Extensão (T15 → T18).

Uso (na raiz do repositório):
    .venv/bin/python -m src.pipeline_alan        # Linux/macOS
    .venv\\Scripts\\python -m src.pipeline_alan  # Windows

Gera `data/processed/pesquisa_ano.parquet` e `data/processed/extensao_ano.parquet`,
com testes de cardinalidade (1 linha por id_servidor × ano).
"""
from __future__ import annotations

import time

from .docentes import load_elegiveis
from .entregar import resumo_cobertura, test_cardinalidade, write_parquet
from .extensao import build_extensao_ano
from .pesquisa import build_pesquisa_ano


def run() -> None:
    t0 = time.time()

    print("== Trilha do Alan: Pesquisa + Extensão ==")
    docentes = load_elegiveis()
    n = len(docentes)
    print(f"  docentes carregados: {n}")
    print(f"  com centro mapeado: {int(docentes['id_centro'].notna().sum())} "
          f"({docentes['id_centro'].notna().mean():.1%})")

    print("\n[ T15 + T16 ] pesquisa_ano ...")
    pesquisa = build_pesquisa_ano(docentes)
    test_cardinalidade(pesquisa, "pesquisa_ano", n)

    print("\n[ T17 ] extensao_ano ...")
    extensao = build_extensao_ano(docentes)
    test_cardinalidade(extensao, "extensao_ano", n)

    print("\n[ T18 ] gravando Parquets ...")
    p_path = write_parquet(pesquisa, "pesquisa_ano")
    e_path = write_parquet(extensao, "extensao_ano")

    print(f"\n  {p_path}")
    print(f"  {e_path}")

    print("\n== Resumo de cobertura ==")
    for col in ("producao", "projetos_pesquisa", "bolsistas_ic"):
        r = resumo_cobertura(pesquisa, col)
        print(f"  pesquisa_ano.{col}: {r['acima_de_zero']}/{r['total']} > 0")
    r = resumo_cobertura(extensao, "acoes_extensao")
    print(f"  extensao_ano.acoes_extensao: {r['acima_de_zero']}/{r['total']} > 0")

    ausentes = int(pesquisa["producao_ausente"].sum() / 3)
    print(f"  produção ausente (siape fora da base): {ausentes}/{n} docentes")

    print(f"\nPronto em {time.time() - t0:.1f}s.")


if __name__ == "__main__":
    run()
