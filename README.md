# GenAI ops analyst: ask business questions, get SQL-backed answers

Ask a question about sales operations in Chinese or English, for example:

- 「FY2023 哪個銷售區域的淨營收最高？」
- "What is the late shipment rate by shipper?"

The system answers from the database. It first looks up the company's metric definitions and business rules (RAG), then has an LLM write one read-only SQL query. A guard checks the query, it runs against the data, and the answer cites the definitions it used. Every number in an answer comes from the executed query.

## Why I built this

Business users want answers like "which region lost the most margin last quarter", not dashboards. LLMs can write SQL, but on real company data they fail in a predictable way: they don't know the company's own definitions. A model has no way to tell from the schema that:
- "revenue" means after discount;
- the fiscal year starts in July;
- "last 12 months" is measured from the data cut-off date, not today;
- "Southern Europe" is a specific list of countries.

I wanted to measure how much a small semantic layer plus retrieval fixes this, and to make the SQL path safe enough to point at a real database.

## How it works

```
question ─► retrieve definitions (FAISS vector index + optional reranker) over knowledge/*.md
        ─► LLM writes one SQL query (schema + retrieved definitions in the prompt)
        ─► sql_guard: single read-only SELECT, allowed tables only, LIMIT added   (database also opened read-only)
        ─► run on SQLite ─► on error, one retry with the error message
        ─► short answer in the user's language + result table + cited definition ids
```

The pieces:
- **Data**: Northwind sample database (MIT licence) with 16,282 orders and 609k order lines, 2012–2023.
- **Knowledge base** (`knowledge/`): 23 short sections. Each one is a metric definition (net revenue, AOV, late-shipment rate, freight ratio…), a business rule (fiscal year, as-of date, sales regions, restocking, active customer…) or a table note.
- **Evaluation set** (`eval/questions.jsonl`): 40 questions in Chinese and English. Each has a hand-checked gold SQL query and the knowledge sections it needs.

## What I used

- **Retrieval**: FAISS (vector index); TF-IDF baseline; multilingual-e5-small embeddings; bge-reranker-base cross-encoder.
- **LLM**: Claude via the Anthropic API.
- **Query safety**: sqlglot (SQL parsing).
- **Serving and delivery**: FastAPI with a small web page, Docker, GitHub Actions.

## Results

Numbers are written by `eval/run_eval.py` to `results/eval.json`, which CI regenerates.

**Retrieval** (40 questions, top 4 sections):

| Retriever | Recall@4 | All needed sections in top 4 | MRR |
|---|---|---|---|
| TF-IDF (character n-grams) | 0.750 | 52.5% | 0.829 |
| Dense embeddings (multilingual-e5-small) | *CI* | *CI* | *CI* |
| Dense + reranker (bge-reranker-base) | *CI* | *CI* | *CI* |

**Text-to-SQL** execution accuracy: the generated query's result must match the gold result.

| Setup | Accuracy |
|---|---|
| Schema only | *CI* |
| Schema + retrieved definitions | *CI* |

*CI* marks results that are filled in when the GitHub Actions evaluation runs. The embedding models are downloaded there, and Text-to-SQL needs an API key stored as a repository secret.

## Safety

- Only one `SELECT` statement (CTEs allowed) gets through. Anything with INSERT, UPDATE, DELETE, DROP, PRAGMA or ATTACH is rejected, as is any table outside the allow-list, such as `sqlite_master`.
- A `LIMIT 200` is added when the query has none.
- The SQLite file is opened with `mode=ro`, so even a query that slipped past the guard could not write.
- Tests cover each blocked case and confirm the read-only connection.

## Run it

```bash
pip install -r requirements.txt          # add -r requirements-dense.txt for dense embeddings
./scripts/get_data.sh                    # downloads Northwind (pinned commit)
export PYTHONPATH=src ANTHROPIC_API_KEY=...
python -m opsanalyst.agent "FY2023 哪個銷售區域的淨營收最高？"
uvicorn opsanalyst.api:app --port 8000   # web page at http://localhost:8000
python eval/run_eval.py --retrieval tfidf dense dense+rerank --sql
```

Docker:
```bash
docker build -t genai-ops-analyst .
docker run -e ANTHROPIC_API_KEY=... -p 8000:8000 genai-ops-analyst
```

## Tests and CI

- `pytest` runs without an API key. It covers:
  - the SQL guard;
  - the read-only database connection;
  - knowledge chunks and retrieval;
  - result comparison;
  - the agent loop, using a scripted fake LLM to test the retry-after-error path.
- GitHub Actions:
  1. runs the tests and starts the API;
  2. builds the Docker image;
  3. on `main`, runs the retrieval evaluation, and the Text-to-SQL evaluation when the secret is set;
  4. commits `results/eval.json`.

## Limitations and next steps

- Northwind is a sample database. A real deployment needs the company's own metric definitions, written with finance and operations.
- Next steps:
  - row-level permissions;
  - a cache of approved query templates;
  - showing the user which definitions were applied before running costly queries.
