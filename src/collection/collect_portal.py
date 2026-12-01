"""Baixa do portal dados.ufrn.br (API CKAN) os arquivos da janela 2017–2019 para data/raw/.

Uso (na raiz do repositório):
  python -m src.collection.collect_portal --dry-run   # só confere se cada arquivo existe no portal
  python -m src.collection.collect_portal             # baixa o que falta (pula o que já existe) e refaz o registro_coleta.csv

Se der erro de certificado: SEM_SSL=1 python -m src.collection.collect_portal
"""
import argparse
import os
import re
import time
from pathlib import Path

import requests

API = "https://dados.ufrn.br/api/3/action"
RAW = Path(__file__).resolve().parents[2] / "data" / "raw"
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

# Cópias antigas do Wayback: projetos com coordenador (o portal atual veio sem) e o cadastro de 02/2019,
# que ainda lista quem saiu da UFRN depois de 2019 (medição do viés de sobrevivência)
LEGACY = {
    "projetos_pesquisa": {
        "projetos-de-pesquisa.csv": "https://web.archive.org/web/20190219id_/http://dados.ufrn.br/dataset/"
        "e48162fa-0668-4098-869a-8aacfd177f9f/resource/3f12a9a4-7084-43e7-a4ac-091a8ae14020/download/"
        "projetos-de-pesquisa.csv",
    },
    "docentes_2019": {
        "docentes.csv": "https://web.archive.org/web/20190203id_/http://dados.ufrn.br/dataset/"
        "8bf1a468-48ff-4f4d-95ee-b17b7a3a5592/resource/ff0a457e-76fa-4aca-ad99-48aebd7db070/download/docentes.csv",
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

    RAW.mkdir(parents=True, exist_ok=True)
    jobs = [(folder, name, available[name][0]) for folder, names in MANIFEST.items() for name in names]
    jobs += [(folder, name, url) for folder, files in LEGACY.items() for name, url in files.items()]
    for folder, name, url in jobs:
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
        time.sleep(1)

    # Importado aqui porque manifest.py importa as listas deste módulo
    from src.collection.manifest import write_manifest

    write_manifest({name: available[name] for names in MANIFEST.values() for name in names})
    print("Pronto.")


if __name__ == "__main__":
    main()
