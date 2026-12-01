"""Perfis de atuação: K-Means nas proporções E/(E+P+X), P/(E+P+X), X/(E+P+X) das médias do período.

Regras em docs/metodologia_score.md (seção 3).
"""
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, silhouette_score

from src.score.grades import DIMENSION_LABELS, METHOD_VERSION

SEED = 42
STABILITY_SEED = 7
N_INIT = 20
K_RANGE = range(2, 7)
MIN_GROUP = 10
# Dimensão entra no rótulo se a proporção do centroide passa a média geral por mais que isso
LABEL_MARGIN = 0.05
LOW_LABELS = {"nota_e": "pouco Ensino", "nota_p": "pouca Pesquisa", "nota_x": "pouca Extensão"}

SHARE_COLUMNS = ["nota_e", "nota_p", "nota_x"]
PROFILE_COLUMNS = ["perfil", "rotulo", "centroide_e", "centroide_p", "centroide_x", "n_docentes", "k",
                   "silhouette", "versao_metodo"]


def period_shares(grades):
    """Proporções de cada dimensão nas médias do período; soma zero fica sem proporção (perfil indeterminado)."""
    means = grades.groupby("siape")[SHARE_COLUMNS].mean()
    total = means.sum(axis=1, min_count=3)
    return means.div(total.where(total > 0), axis=0)


def _fit(shares, k, seed):
    return KMeans(n_clusters=k, random_state=seed, n_init=N_INIT).fit(shares)


def choose_k(shares):
    """Métricas de k = 2..6; escolhe o maior silhouette entre os k com todos os grupos ≥ 10 docentes."""
    rows = []
    for k in K_RANGE:
        if k >= len(shares):
            break
        model = _fit(shares, k, SEED)
        sizes = np.bincount(model.labels_, minlength=k)
        rows.append({
            "k": k,
            "inercia": model.inertia_,
            "silhouette": silhouette_score(shares, model.labels_),
            "menor_grupo": int(sizes.min()),
            "tamanhos": " ".join(map(str, sorted(sizes, reverse=True))),
            "ari_outra_semente": adjusted_rand_score(model.labels_, _fit(shares, k, STABILITY_SEED).labels_),
        })
    metrics = pd.DataFrame(rows)
    valid = metrics[metrics["menor_grupo"] >= MIN_GROUP]
    if valid.empty:
        raise ValueError(f"Nenhum k entre 2 e 6 deixa todos os grupos com ≥ {MIN_GROUP} docentes")
    chosen = int(valid.loc[valid["silhouette"].idxmax(), "k"])
    metrics["escolhido"] = metrics["k"] == chosen
    return chosen, metrics


def label_profiles(centroids, overall):
    """Rótulo pelas dimensões acima da média geral; se repetir, acrescenta as bem abaixo (ex.: 'Ensino, pouca Extensão')."""
    base, detailed = [], []
    for _, centroid in centroids.iterrows():
        deviation = (centroid - overall).sort_values(ascending=False)
        above = [DIMENSION_LABELS[c] for c, value in deviation.items() if value > LABEL_MARGIN]
        below = [LOW_LABELS[c] for c, value in deviation[::-1].items() if value < -LABEL_MARGIN]
        label = " e ".join(above) if above else "Distribuído"
        base.append(label)
        detailed.append(f"{label}, {' e '.join(below)}" if below else label)
    base = pd.Series(base, index=centroids.index)
    labels = base.where(~base.duplicated(keep=False), pd.Series(detailed, index=centroids.index))
    repeated = labels.duplicated(keep=False)
    labels[repeated] = labels[repeated] + " " + (labels[repeated].groupby(labels[repeated]).cumcount() + 1).astype(str)
    return labels


def build_profiles(grades, ranked_siapes):
    """Treina com quem entra no ranking; os demais com proporções válidas recebem o perfil mais próximo."""
    shares = period_shares(grades).dropna()
    train = shares[shares.index.isin(ranked_siapes)]
    k, metrics = choose_k(train)
    model = _fit(train, k, SEED)

    # Perfis numerados pela proporção de Ensino do centroide (P1 = mais Ensino), para a ordem ser estável
    centroids = pd.DataFrame(model.cluster_centers_, columns=SHARE_COLUMNS)
    order = centroids["nota_e"].sort_values(ascending=False).index
    profile_of_cluster = pd.Series([f"P{i + 1}" for i in range(k)], index=order)
    centroids = centroids.loc[order]

    profiles = pd.DataFrame({
        "perfil": profile_of_cluster.loc[order].to_numpy(),
        "rotulo": label_profiles(centroids, train.mean()).to_numpy(),
        "centroide_e": centroids["nota_e"].round(4).to_numpy(),
        "centroide_p": centroids["nota_p"].round(4).to_numpy(),
        "centroide_x": centroids["nota_x"].round(4).to_numpy(),
        "n_docentes": np.bincount(model.labels_, minlength=k)[order].astype("int64"),
        "k": k,
        "silhouette": round(float(metrics.loc[metrics["escolhido"], "silhouette"].iloc[0]), 4),
        "versao_metodo": METHOD_VERSION,
    })
    assignment = pd.Series(profile_of_cluster.loc[model.predict(shares)].to_numpy(), index=shares.index,
                           name="perfil")
    return profiles[PROFILE_COLUMNS], assignment, metrics
