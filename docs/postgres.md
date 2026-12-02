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
python -m src.database.verify

# A interface passa a ler o PostgreSQL ao definir DATABASE_URL
DATABASE_URL=postgresql://ranking:ranking_local@localhost:5432/ranking_docentes streamlit run app.py
```

Para outra instalação, defina `DATABASE_URL` antes da carga e do Streamlit. O carregador aceita `--input-dir DIR` para ler os sete Parquets de outra pasta. Cada carga substitui o conjunto anterior numa transação, verifica chaves e cobertura anual antes de apagar dados, e compara as contagens e todos os scores ao arquivo de entrada. A coluna `carga_metadata.origem` informa à interface se os dados são `mock` ou `real`.

Se o Docker Desktop estiver selecionado, mas indisponível, use `docker --context default compose up -d --wait` para acessar o daemon local. O verificador exige uma carga marcada como `real` e compara todos os valores e nulos dos sete Parquets carregados com a leitura do PostgreSQL usada pela interface. Também confere que a junção de docentes e scores não perde linhas. A ponte `id_docente → siape` não é carregada no banco e é auditada antes, no ETL.

Sem `DATABASE_URL`, a interface mantém a leitura local dos Parquets. A carga `real` exige `elegiveis`, os três indicadores anuais, `notas_ano`, `perfis` e `scores` na mesma pasta; não mistura dados reais e sintéticos. O script `src.contract.mock` grava uma cópia de `elegiveis.parquet` na pasta `mock` para manter esse conjunto independente.

Conferência de 01/12/2026: o PostgreSQL local foi atualizado com os Parquets reais. Há 1.642 docentes, 4.926 linhas por tabela anual, 3 perfis e 1.642 linhas de scores; 1.368 docentes têm score e 274 estão incompletos. `python -m src.database.verify` confirmou igualdade de todas as colunas, inclusive nulos e motivos de incompletude, nas sete tabelas lidas pela interface, além da junção um para um entre docentes e scores.
