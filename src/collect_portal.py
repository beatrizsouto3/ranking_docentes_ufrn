"""Baixa do portal dados.ufrn.br (API CKAN) os arquivos da janela 2017–2019 para data/raw/.

Uso (na raiz do repositório):
  python src/collect_portal.py --dry-run   # só confere se cada arquivo existe no portal
  python src/collect_portal.py             # baixa o que falta (pula o que já existe)

Se der erro de certificado: SEM_SSL=1 python src/collect_portal.py
"""
import argparse
import csv
import datetime as dt
import os
import re
import time
from pathlib import Path

import requests

API = "https://dados.ufrn.br/api/3/action"
RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
HEADERS = {"User-Agent": "ranking-docentes-ufrn (trabalho academico)"}
VERIFY_SSL = os.environ.get("SEM_SSL") != "1"

# pasta em data/raw -> arquivos no portal
MANIFEST = {
    "docentes": ["docentes.csv"],
    "avaliacao": ["avaliacaodocencia.csv"],
    "turmas": [f"turmas-{y}.{s}.csv" for y in (2017, 2018, 2019) for s in (1, 2)],
    "matriculas": [f"matricula-componente-{y}{s}.csv" for y in (2017, 2018, 2019) for s in (1, 2)],
    "indicadores_pesquisa": [f"indicadores-pesquisa-{y}.csv" for y in (2017, 2018, 2019)],
    "bolsistas_ic": ["bolsistas-iniciacao-cientificia.csv"],
    "extensao": ["atividades-extensao.csv"],
    "projetos_ensino": ["projetoensino.csv"],
    "componentes": ["componentes-curriculares-presenciais.csv"],
    "cursos": ["cursos-de-graduacao.csv"],
    "unidades": ["unidades.csv", "unidadesacademica.csv"],
}

# O portal atual veio sem coordenador nos projetos de pesquisa; usamos a cópia de 02/2019 do Wayback
LEGACY = {
    "projetos_pesquisa": {
        "projetos-de-pesquisa.csv": "https://web.archive.org/web/20190219id_/http://dados.ufrn.br/dataset/"
        "e48162fa-0668-4098-869a-8aacfd177f9f/resource/3f12a9a4-7084-43e7-a4ac-091a8ae14020/download/"
        "projetos-de-pesquisa.csv",
    },
}

if not VERIFY_SSL:
    import urllib3

    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    print("Aviso: verificação SSL desligada (SEM_SSL=1).")


def fetch(url, **kwargs):
    for attempt in range(1, 5):
        try:
            response = requests.get(url, headers=HEADERS, timeout=300, verify=VERIFY_SSL, **kwargs)
            response.raise_for_status()
            return response
        except requests.RequestException as error:
            wait = 5 * attempt
            print(f"  falhou ({error}); nova tentativa em {wait}s")
            time.sleep(wait)
    raise RuntimeError(f"Não consegui acessar: {url}")


def catalog():
    """Mapa nome do arquivo -> (url, última modificação) de todos os CSVs do portal."""
    packages = fetch(f"{API}/package_search", params={"rows": 1000}).json()["result"]["results"]
    files = {}
    for package in packages:
        for resource in package.get("resources", []):
            url = resource.get("url") or ""
            name = url.rstrip("/").split("/")[-1]
            modified = (resource.get("last_modified") or resource.get("created") or "")[:10]
            files.setdefault(name, (url, modified))
    return files


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="só confere a existência dos arquivos")
    dry_run = parser.parse_args().dry_run

    available = catalog()
    missing = [n for names in MANIFEST.values() for n in names if n not in available]
    if missing:
        raise SystemExit(f"Arquivos que não estão no portal: {missing}")
    print(f"{sum(len(v) for v in MANIFEST.values())} arquivos do manifesto encontrados no portal.")
    if dry_run:
        return

    log_path = RAW / "registro_coleta.csv"
    is_new = not log_path.exists()
    RAW.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", newline="", encoding="utf-8") as log_file:
        log = csv.writer(log_file)
        if is_new:
            log.writerow(["base", "arquivo", "url", "ultima_modificacao_portal", "data_download", "responsavel"])
        jobs = [(folder, name, *available[name]) for folder, names in MANIFEST.items() for name in names]
        jobs += [(folder, name, url, "2019-02-19") for folder, files in LEGACY.items() for name, url in files.items()]
        for folder, name, url, modified in jobs:
            (RAW / folder).mkdir(parents=True, exist_ok=True)
            target = RAW / folder / name
            if target.exists():
                print(f"  já existe, pulando: {folder}/{name}")
                continue
            print(f"  baixando {folder}/{name} ...")
            content = fetch(url).content
            if re.match(rb"\s*<(!doctype|html)", content[:200], re.I):
                print(f"  ATENÇÃO: veio HTML em vez de CSV, não salvei: {name}")
                continue
            target.write_bytes(content)
            log.writerow([folder, name, url, modified, dt.date.today().isoformat(), ""])
            log_file.flush()
            time.sleep(1)
    print("Pronto.")


if __name__ == "__main__":
    main()
