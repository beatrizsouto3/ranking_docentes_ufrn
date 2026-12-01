"""
Coleta dos CSVs do dados.ufrn.br arquivados no Wayback Machine.

Uso (na raiz do repositório):
  1) Listar tudo o que existe arquivado (não baixa nada):
       python -m src.collection.coleta_wayback listar
     -> gera data/raw/wayback_disponiveis.csv (arquivo, data da captura, tamanho, URL)

  2) Baixar só o que interessa, por palavra-chave no nome do arquivo:
       python -m src.collection.coleta_wayback baixar turmas docentes matriculas
     -> salva em data/raw/<pasta>/ e acrescenta linhas em data/raw/registro_coleta.csv

Requer: pip install requests
"""
import csv
import datetime as dt
import re
import sys
import time
from pathlib import Path

import requests

RAW = Path("data/raw")
CDX = "https://web.archive.org/cdx/search/cdx"
UA = {"User-Agent": "ranking-docentes-ufrn (trabalho academico)"}

# palavra-chave no nome do arquivo -> pasta em data/raw/
PASTAS = {
    "docentes": "docentes",
    "turmas": "turmas",
    "matricula": "matriculas",
    "componentes": "componentes",
    "estrutura": "componentes",
    "iniciacao": "bolsistas_ic",
    "bolsistas": "bolsistas_ic",
    "projetos-de-pesquisa": "projetos_pesquisa",
    "projetos-de-ensino": "projetos_ensino",
    "projetoensino": "projetos_ensino",
    "indicadores-pesquisa": "indicadores_pesquisa",
    "unidade": "unidades",
    "cursos-de-graduacao": "cursos",
    "pesquisadores": "pesquisadores",
    "extensao": "extensao",
    "funcoes": "funcoes_gratificadas",
    "orientac": "orientacoes",
    "avaliac": "avaliacao",
    "dicionario": "dicionarios",
}


def get(url, **kw):
    """GET com novas tentativas: o Wayback costuma limitar requisições."""
    for tentativa in range(5):
        try:
            r = requests.get(url, headers=UA, timeout=120, **kw)
            if r.status_code in (429, 502, 503, 504):
                raise requests.HTTPError(f"HTTP {r.status_code}")
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            espera = 10 * (tentativa + 1)
            print(f"  falhou ({e}); tentando de novo em {espera}s")
            time.sleep(espera)
    raise RuntimeError(f"Não consegui baixar: {url}")


def listar():
    params = {
        "url": "dados.ufrn.br/dataset/",
        "matchType": "prefix",
        "filter": ["statuscode:200", r"original:.*/download/.*\.(csv|CSV).*"],
        "fl": "timestamp,original,length",
        "output": "json",
    }
    linhas = get(CDX, params=params).json()[1:]  # primeira linha é o cabeçalho
    # fica com a captura mais recente de cada arquivo
    mais_recente = {}
    for ts, url, tam in linhas:
        nome = url.split("?")[0].rstrip("/").split("/")[-1]
        if nome not in mais_recente or ts > mais_recente[nome][0]:
            mais_recente[nome] = (ts, url, tam)

    RAW.mkdir(parents=True, exist_ok=True)
    saida = RAW / "wayback_disponiveis.csv"
    with saida.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["arquivo", "data_captura", "tamanho_bytes", "url_original"])
        for nome, (ts, url, tam) in sorted(mais_recente.items()):
            w.writerow([nome, ts[:8], tam, url])
    print(f"{len(mais_recente)} arquivos arquivados. Lista em {saida}")
    return mais_recente


def pasta_para(nome):
    n = nome.lower()
    for chave, pasta in PASTAS.items():
        if chave in n:
            return pasta
    return "outros"


def baixar(palavras):
    lista = RAW / "wayback_disponiveis.csv"
    if not lista.exists():
        listar()
    with lista.open(encoding="utf-8") as f:
        itens = list(csv.DictReader(f))

    alvo = [i for i in itens if any(p.lower() in i["arquivo"].lower() for p in palavras)]
    print(f"{len(alvo)} arquivos batem com {palavras}")

    registro = RAW / "registro_coleta.csv"
    novo = not registro.exists()
    with registro.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if novo:
            w.writerow(["base", "arquivo", "url_wayback", "data_captura", "data_download", "responsavel"])
        for i in alvo:
            pasta = RAW / pasta_para(i["arquivo"])
            pasta.mkdir(parents=True, exist_ok=True)
            destino = pasta / i["arquivo"]
            if destino.exists():
                print(f"  já existe, pulando: {destino}")
                continue
            ts = i["data_captura"]  # AAAAMMDD basta: o Wayback usa a captura mais próxima
            url_wb = f"https://web.archive.org/web/{ts}id_/{i['url_original']}"
            print(f"  baixando {i['arquivo']} ...")
            r = get(url_wb)
            conteudo = r.content
            # o Wayback às vezes devolve uma página HTML de erro em vez do CSV
            if re.match(rb"\s*<(!doctype|html)", conteudo[:200], re.I):
                print(f"  ATENÇÃO: veio HTML, não CSV. Arquivo não salvo: {i['arquivo']}")
                continue
            destino.write_bytes(conteudo)
            w.writerow([pasta.name, i["arquivo"], url_wb, i["data_captura"],
                        dt.date.today().isoformat(), ""])
            f.flush()
            time.sleep(3)  # pausa para não ser bloqueado
    print("Pronto. Confira data/raw/registro_coleta.csv e preencha a coluna 'responsavel'.")


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in ("listar", "baixar"):
        print(__doc__)
        sys.exit(1)
    if sys.argv[1] == "listar":
        listar()
    else:
        baixar(sys.argv[2:] or [""])