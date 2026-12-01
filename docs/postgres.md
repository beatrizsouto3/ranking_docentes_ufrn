# PostgreSQL local (B07)

O Compose inicia PostgreSQL 16 em `127.0.0.1:5432`, com volume persistente e o esquema em `config/schema.sql`. As credenciais abaixo são apenas para desenvolvimento local.

```bash
docker compose up -d --wait
pip install -r requirements.txt

# Carga sintética para testar banco e telas
python -m src.population.eligible
python -m src.contract.mock
python -m src.database.load --source mock

# Carga real, após produzir os Parquets do contrato
python -m src.etl.pipeline_alan
python -m src.score.pipeline
python -m src.database.load --source real

# A interface passa a ler o PostgreSQL ao definir DATABASE_URL
DATABASE_URL=postgresql://ranking:ranking_local@localhost:5432/ranking_docentes streamlit run app.py
```

Para outra instalação, defina `DATABASE_URL` antes da carga e do Streamlit. O carregador aceita `--input-dir DIR` para ler os sete Parquets de outra pasta. Cada carga substitui o conjunto anterior numa transação, verifica chaves e cobertura anual antes de apagar dados, e compara as contagens e todos os scores ao arquivo de entrada. A coluna `carga_metadata.origem` informa à interface se os dados são `mock` ou `real`.

Sem `DATABASE_URL`, a interface mantém a leitura local dos Parquets. A carga `real` exige `elegiveis`, os três indicadores anuais, `notas_ano`, `perfis` e `scores` na mesma pasta; não mistura dados reais e sintéticos. O script `src.contract.mock` grava uma cópia de `elegiveis.parquet` na pasta `mock` para manter esse conjunto independente.

Conferência de 01/12/2026: mocks e reais foram carregados no PostgreSQL; em ambos há 1.555 docentes, 4.665 linhas por tabela anual e 1.555 scores. Com dados reais, há 3 perfis e 1.312 docentes com score. A leitura de `elegiveis` e `scores` pela camada da interface retornou 1.555 linhas cada, com junção um para um e origem `real`.
