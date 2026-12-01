#!/usr/bin/env bash
# Baixa todos os dados do projeto (janela 2017–2019) para data/raw/.
#
# Uso (em qualquer pasta):
#   bash scripts/download_data.sh
#
# Pode rodar de novo à vontade: o que já foi baixado é pulado.
# Se o certificado do portal falhar, o script tenta de novo sem verificar o SSL.
set -euo pipefail

cd "$(dirname "$0")/.."

# 1) Ambiente Python do projeto
if [ ! -x .venv/bin/python ]; then
    echo ">> Criando o ambiente virtual (.venv)..."
    python3 -m venv .venv
fi
echo ">> Instalando dependências..."
.venv/bin/pip install -q -r requirements.txt

# 2) Download (~500 MB; as matrículas são as maiores)
echo ">> Baixando dados do portal dados.ufrn.br..."
if ! .venv/bin/python -m src.collection.collect_portal; then
    echo ">> Falhou com SSL; tentando sem verificação (dados públicos, só leitura)..."
    SEM_SSL=1 .venv/bin/python -m src.collection.collect_portal
fi

echo ">> Pronto! Dados em data/raw/ (registro em data/raw/registro_coleta.csv)."
