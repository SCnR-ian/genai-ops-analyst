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

All numbers are written to `results/eval.json` by `eval/run_eval.py`. Text-to-SQL used Claude Sonnet 5.5 through the API, run in GitHub Actions.

### Text-to-SQL: definitions are what matter

40 questions in Chinese and English, each with a gold SQL query. Two scores are reported:
- **Exact**: the generated query returns exactly the gold result.
- **Contains answer**: the result includes the gold answer. Many "which X is highest" answers return the name plus its amount, which is correct but not an exact match.

| Setup | Exact | Contains answer |
|---|---|---|
| Schema only | 13/40 (32.5%) | 19/40 (47.5%) |
| **Schema + retrieved definitions (RAG)** | **28/40 (70.0%)** | **38/40 (95.0%)** |

- RAG fixed 15 questions and broke none.
- Without definitions, the model fails almost exactly on company-specific rules:
  - fiscal years and fiscal quarters;
  - sales regions;
  - "last 12 months" measured from the data cut-off;
  - the restocking rule;
  - excluding discontinued products from catalogue counts.
- The 2 remaining misses:
  - one used the customer's country and the model's own list of South American countries instead of the sales-region rule;
  - one picked a different top customer for FY2023.

### Retrieval: a reranker beats both TF-IDF and dense embeddings alone

Measured on the same 40 questions, retrieving the top 4 knowledge sections.

| Retriever | Recall@4 | All needed sections in top 4 | MRR | Time per query (CI runner, CPU) |
|---|---|---|---|---|
| TF-IDF (character n-grams) | 0.750 | 52.5% | 0.829 | 0.6 ms |
| Dense embeddings (multilingual-e5-small) | 0.671 | 40.0% | 0.817 | 18.5 ms |
| **Dense + reranker (bge-reranker-base)** | **0.825** | **65.0%** | **0.908** | 1.5 s |

- The small dense model alone was worse than TF-IDF. The definitions share exact terms with the questions ("FY2023", "late shipment"), which keyword matching catches well.
- Re-scoring the top 10 candidates with a cross-encoder gave the best recall, at about 1.5 s per question on CPU.
- That latency is acceptable next to an LLM call. On a GPU it would be far lower.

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
python eval/run_eval.py --rescore        # re-score saved SQL with the current metrics, no API calls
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
