"""Baixa o cadastro de 02/2019 (Wayback) para data/raw/docentes_2019/docentes.csv.

Esse arquivo é a cópia antiga usada só para medir o viés de sobrevivência
(tasks.md V3/D02) e como fallback da ponte `id_docente -> siape` (A03). Ele já
está no `registro_coleta.csv`, mas o arquivo ainda não foi baixado.

Uso (na raiz do repositório):
    .venv\\Scripts\\python scripts\\download_docentes_2019.py
"""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
DESTINO = ROOT / "data" / "raw" / "docentes_2019" / "docentes.csv"

URL = (
    "https://web.archive.org/web/20190203id_/http://dados.ufrn.br/dataset/"
    "8bf1a468-48ff-4f4d-95ee-b17b7a3a5592/resource/ff0a457e-76fa-4aca-ad99-48aebd7db070/download/docentes.csv"
)
# Hash registrado em data/raw/registro_coleta.csv (linha do docentes_2019)
SHA_ESPERADO = "23a59b6d43ec77be05803dd79ed6a161d4cce42b57276d6eea7a08d793e53f1e"

HEADERS = {"User-Agent": "ranking-docentes-ufrn (trabalho academico)"}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    if DESTINO.exists():
        print(f"já existe, pulando: {DESTINO}")
        return 0

    print(f"baixando {URL} ...")
    resp = requests.get(URL, headers=HEADERS, timeout=300)
    resp.raise_for_status()
    conteudo = resp.content

    # O Wayback às vezes devolve uma página HTML de erro em vez do CSV
    if re.match(rb"\s*<(!doctype|html)", conteudo[:200], re.I):
        print("ERRO: veio HTML em vez de CSV. Confira a URL/timestamp do Wayback.")
        return 1

    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    DESTINO.write_bytes(conteudo)

    digest = sha256(conteudo)
    print(f"salvo: {DESTINO} ({len(conteudo)} bytes)")
    print(f"sha256: {digest}")
    if digest == SHA_ESPERADO:
        print("hash confere com o registro_coleta.csv")
    else:
        print(f"ATENÇÃO: hash difere do manifesto (esperado {SHA_ESPERADO})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
