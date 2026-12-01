"""Pipeline da trilha do Alan: Pesquisa e Extensão (A01 → A05).

Uso (na raiz do repositório):
    .venv/bin/python -m src.etl.pipeline_alan        # Linux/macOS
    .venv\\Scripts\\python -m src.etl.pipeline_alan  # Windows

Roda o inventário (A01), gera `data/processed/pesquisa_ano.parquet` e
`data/processed/extensao_ano.parquet` (A02–A04) com testes de cardinalidade
(1 linha por siape × ano) e salva o relatório de qualidade (A05).
"""
from __future__ import annotations

import time

from src.etl.docentes import load_elegiveis, load_ponte
from src.etl.entregar import relatorio_qualidade, salvar_relatorio, test_cardinalidade, write_parquet
from src.etl.extensao import build_extensao_ano
from src.etl.inventario import run as run_inventario
from src.etl.pesquisa import DIAGNOSTICO, build_pesquisa_ano


def run() -> None:
    t0 = time.time()

    print("== Trilha do Alan: Pesquisa + Extensão ==")
    docentes = load_elegiveis()
    ponte = load_ponte()
    n = int(docentes["siape"].nunique())
    print(f"  docentes carregados: {n} (siape)")
    print(f"  com centro mapeado: {int(docentes['id_centro'].notna().sum())} "
          f"({docentes['id_centro'].notna().mean():.1%})")
    print(f"  ponte id_docente->siape: {'presente' if ponte is not None else 'ausente (usa fallback do cadastro de 2019)'}")

    print("\n[ A01 ] inventário ...")
    inventario = run_inventario()

    print("\n[ A02 + A03 ] pesquisa_ano ...")
    pesquisa = build_pesquisa_ano(docentes, ponte)
    test_cardinalidade(pesquisa, "pesquisa_ano", n)

    print("\n[ A04 ] extensao_ano ...")
    extensao = build_extensao_ano(docentes)
    test_cardinalidade(extensao, "extensao_ano", n)

    print("\n[ A05 ] gravando Parquets e relatório ...")
    p_path = write_parquet(pesquisa, "pesquisa_ano")
    e_path = write_parquet(extensao, "extensao_ano")

    from src.etl.docentes import build_id_to_siape
    from src.etl.pesquisa import perdas_vinculo
    id_to_siape, origem_id = build_id_to_siape(ponte)
    vinculo = perdas_vinculo(docentes, id_to_siape)
    rel = relatorio_qualidade(
        pesquisa, extensao, n, origem_id, vinculo,
        inventario=inventario, diag_pesquisa=DIAGNOSTICO,
    )
    rel_path = salvar_relatorio(rel)

    print(f"\n  {p_path}")
    print(f"  {e_path}")
    print(f"  {rel_path}")

    print("\n== Resumo de cobertura ==")
    for col in ("producao", "projetos_pesquisa", "bolsistas_ic"):
        r = rel["cobertura"][col]
        print(f"  pesquisa_ano.{col}: {r['acima_de_zero']}/{r['total']} > 0 "
              f"({r['nao_nulo']} não nulos)")
    r = rel["cobertura"]["acoes_extensao"]
    print(f"  extensao_ano.acoes_extensao: {r['acima_de_zero']}/{r['total']} > 0")
    print(f"  produção ausente (fora da base): {rel['pesquisa_producao_ausente']} linhas")
    print(f"  projetos ausentes (2019 estrutural): {rel['pesquisa_projetos_ausente']} linhas")
    print(f"  extensão com nome ambíguo: {rel['extensao_nome_ambiguo']} linhas")
    if "producao_valores_extremos" in rel:
        x = rel["producao_valores_extremos"]
        print(f"  produção cortada no teto 100: {x['cortados_no_teto_100']} linhas")
        print(f"  produção retirada (P95 e máximo zero): {x['centro_ano_com_denominador_zero']} linhas")
        print(f"  produção normalizada pelo P95 da UFRN (centro pequeno ou sem centro): "
              f"{x['normalizados_pelo_p95_ufrn']} linhas")
    if "perdas_vinculo" in rel:
        v = rel["perdas_vinculo"]
        print(f"  perdas de vínculo — projetos: {v['projetos']['perdidos']}/{v['projetos']['total_ids']} ids")
        print(f"  perdas de vínculo — bolsistas: {v['bolsistas']['perdidos']}/{v['bolsistas']['total_ids']} ids")

    print(f"\nPronto em {time.time() - t0:.1f}s.")


if __name__ == "__main__":
    run()
