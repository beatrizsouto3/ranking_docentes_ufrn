#!/usr/bin/env bash
# Troca os dados antigos (Wayback, 2014–2016) pelos novos do portal (2017–2019).
#
# Uso (na raiz do repositório):
#   bash scripts/switch_data.sh             # guarda os dados antigos em data/_backup_2014-2016
#   bash scripts/switch_data.sh --delete    # idem, e apaga o backup ao final se tudo deu certo
#
# Se o certificado do portal falhar: SEM_SSL=1 bash scripts/switch_data.sh
set -euo pipefail

cd "$(dirname "$0")/.."
BACKUP="data/_backup_2014-2016"
PYTHON=".venv/bin/python"
DELETE=0
[ "${1:-}" = "--delete" ] && DELETE=1

[ -x "$PYTHON" ] || { echo "Crie o venv antes: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"; exit 1; }
[ -e "$BACKUP" ] && { echo "Já existe $BACKUP; apague ou renomeie antes de rodar de novo."; exit 1; }

# 1) Confere o portal antes de mexer em qualquer coisa
$PYTHON -m src.collection.collect_portal --dry-run

# 2) Guarda os dados antigos (brutos e derivados)
mkdir -p "$BACKUP"
mv data/raw "$BACKUP/raw"
[ -d data/processed ] && mv data/processed "$BACKUP/processed"

# 3) Recria data/raw e devolve só o que o portal não tem mais (coordenador dos projetos de pesquisa)
mkdir -p data/raw/projetos_pesquisa data/processed
cp "$BACKUP/raw/projetos_pesquisa/projetos-de-pesquisa.csv" data/raw/projetos_pesquisa/

# 4) Baixa os dados novos (se falhar, o backup continua intacto)
$PYTHON -m src.collection.collect_portal

# 5) Apaga o backup só se pedido
if [ "$DELETE" = 1 ]; then
    rm -rf "$BACKUP"
    echo "Backup apagado."
else
    echo "Dados antigos guardados em $BACKUP (apague com: rm -rf $BACKUP)."
fi
echo "Pronto. Próximo passo: adaptar src/common/raw_io.py e src/population/eligible.py (ver docs/caderno.md)."
