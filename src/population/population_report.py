"""Relatório de curadoria da população: funil de filtros, elegíveis sem centro e viés de sobrevivência.

O viés é medido aplicando as mesmas regras de elegibilidade ao cadastro de 02/2019 (Wayback):
quem seria elegível em 2019 e não aparece no cadastro atual saiu da UFRN depois disso.

Uso (na raiz do repositório): python -m src.population.population_report
Saídas em data/processed/curadoria/.
"""
import pandas as pd

from src.population.eligible import build_eligible, undergrad_class_counts
from src.common.raw_io import PERIOD_YEARS, ROOT, TEACHERS_2019_FILE, TEACHERS_FILE, read_raw

OUTPUT_DIR = ROOT / "data" / "processed" / "curadoria"


def research_siapes():
    """Siapes presentes nos indicadores de produção de algum ano do período."""
    files = [f"indicadores_pesquisa/indicadores-pesquisa-{year}.csv" for year in PERIOD_YEARS]
    return set(pd.concat([read_raw(f, usecols=["siape"])["siape"] for f in files]))


def survivorship(current, past, current_registry, research):
    """Elegíveis pelo cadastro de 2019 que não estão no cadastro atual (lotação e centro de 2019)."""
    left = past[~past["siape"].isin(current_registry["siape"])].copy()
    left["na_base_producao"] = left["siape"].isin(research)
    in_both = past["siape"].isin(current["siape"])
    summary = {
        "elegiveis_cadastro_2019": len(past),
        "elegiveis_cadastro_atual": len(current),
        "sairam_da_ufrn": len(left),
        "pct_sairam": round(100 * len(left) / len(past), 1),
        "elegiveis_nos_dois": int(in_both.sum()),
        # Continuam na UFRN, mas mudaram de categoria ou de lotação e não passam mais nos filtros
        "so_em_2019_ainda_na_ufrn": int((~in_both).sum() - len(left)),
        "so_no_atual": int((~current["siape"].isin(past["siape"])).sum()),
        "sairam_com_producao_na_base": int(left["na_base_producao"].sum()),
    }
    return left, summary


def centers_comparison(current, past, left):
    """Distribuição por centro: elegíveis atuais, elegíveis em 2019 e os que saíram."""
    counts = pd.DataFrame({
        "elegiveis_atual": current["centro"].fillna("SEM CENTRO").value_counts(),
        "elegiveis_2019": past["centro"].fillna("SEM CENTRO").value_counts(),
        "sairam": left["centro"].fillna("SEM CENTRO").value_counts(),
    }).fillna(0).astype(int)
    counts["pct_sairam"] = (100 * counts["sairam"] / counts["elegiveis_2019"].where(counts["elegiveis_2019"] > 0)).round(1)
    return counts.sort_values("elegiveis_2019", ascending=False).rename_axis("centro").reset_index()


def main():
    class_counts = undergrad_class_counts()
    current, funnel_current = build_eligible(TEACHERS_FILE, class_counts)
    past, funnel_past = build_eligible(TEACHERS_2019_FILE, class_counts)
    current_registry = read_raw(TEACHERS_FILE, usecols=["siape", "lotacao"])

    funnel = pd.concat([funnel_current.assign(cadastro="atual"), funnel_past.assign(cadastro="2019")])
    no_center = current[current["centro"].isna()].merge(current_registry, on="siape", how="left")
    left, summary = survivorship(current, past, current_registry, research_siapes())
    centers = centers_comparison(current, past, left)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    funnel[["cadastro", "etapa", "descricao", "restantes", "removidos"]].to_csv(OUTPUT_DIR / "funil_elegiveis.csv", index=False)
    no_center[["siape", "nome", "lotacao"]].to_csv(OUTPUT_DIR / "elegiveis_sem_centro.csv", index=False)
    left[["siape", "nome", "centro", "admissao", "na_base_producao"]].to_csv(OUTPUT_DIR / "sairam_da_ufrn.csv", index=False)
    centers.to_csv(OUTPUT_DIR / "vies_por_centro.csv", index=False)
    pd.Series(summary, dtype=object).rename_axis("medida").rename("valor").to_csv(OUTPUT_DIR / "vies_sobrevivencia.csv")

    print(funnel.to_string(index=False))
    print(f"\nElegíveis sem centro (cadastro atual): {len(no_center)}")
    print(no_center["lotacao"].value_counts().to_string())
    print("\nViés de sobrevivência:")
    print(pd.Series(summary, dtype=object).to_string())
    print("\nPor centro:")
    print(centers.to_string(index=False))
    print(f"\nRelatórios em {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
