"""Refaz data/raw/registro_coleta.csv a partir dos arquivos que estão em data/raw/.

Cada linha descreve um bruto usado pelo projeto: de onde veio (portal ou cópia antiga do Wayback),
URL, data de referência da fonte, data do download, tamanho e SHA-256.

Uso (na raiz do repositório):
  python -m src.collection.manifest   # usa o catálogo do portal salvo em data/raw/portal_disponivel.csv
"""
import csv
import datetime as dt
import hashlib
import re

from src.collection.collect_portal import LEGACY, MANIFEST, RAW

MANIFEST_PATH = RAW / "registro_coleta.csv"
CATALOG_PATH = RAW / "portal_disponivel.csv"
COLUMNS = ["base", "arquivo", "fonte", "url", "data_referencia", "data_download", "tamanho_bytes", "sha256",
           "observacao"]

LEGACY_NOTES = {
    "projetos_pesquisa": "cópia antiga: o arquivo atual do portal veio sem id_coordenador",
    "docentes_2019": "cópia antiga: cadastro de 02/2019, só para medir o viés de sobrevivência",
}


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_catalog(path=CATALOG_PATH):
    """Mapa nome do arquivo -> (url, última modificação) a partir do catálogo salvo do portal."""
    with path.open(encoding="utf-8") as fh:
        return {row["arquivo"]: (row["url"], row["ultima_modificacao"]) for row in csv.DictReader(fh)}


def _previous_downloads():
    """Data de download já registrada por hash, para não perdê-la quando o arquivo não mudou."""
    if not MANIFEST_PATH.exists():
        return {}
    with MANIFEST_PATH.open(encoding="utf-8") as fh:
        return {row["sha256"]: row["data_download"] for row in csv.DictReader(fh) if row.get("sha256")}


def _wayback_capture(url):
    stamp = re.search(r"/web/(\d{8})", url).group(1)
    return f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:]}"


def build_rows(catalog):
    sources = [(folder, name, "portal", *catalog[name], "") for folder, names in MANIFEST.items() for name in names]
    sources += [(folder, name, "wayback", url, _wayback_capture(url), LEGACY_NOTES.get(folder, "cópia antiga"))
                for folder, files in LEGACY.items() for name, url in files.items()]

    previous = _previous_downloads()
    rows, missing = [], []
    for folder, name, source, url, reference_date, note in sources:
        path = RAW / folder / name
        if not path.exists():
            missing.append(f"{folder}/{name}")
            continue
        digest = sha256(path)
        # Sem registro anterior, a data de download vem da modificação do arquivo
        downloaded = previous.get(digest) or dt.date.fromtimestamp(path.stat().st_mtime).isoformat()
        rows.append([folder, name, source, url, reference_date, downloaded, path.stat().st_size, digest, note])
    return rows, missing


def write_manifest(catalog):
    rows, missing = build_rows(catalog)
    with MANIFEST_PATH.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(COLUMNS)
        writer.writerows(rows)
    print(f"{len(rows)} arquivos registrados em {MANIFEST_PATH}")
    if missing:
        print(f"ATENÇÃO: arquivos esperados que não estão em data/raw: {missing}")
    return rows, missing


if __name__ == "__main__":
    write_manifest(load_catalog())
