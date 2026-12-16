"""Question -> (retrieve definitions) -> SQL -> guard -> run read-only -> answer.

    python -m opsanalyst.agent "FY2023 哪個銷售區域的淨營收最高？"

Needs ANTHROPIC_API_KEY. The LLM only writes SQL and the final sentence; every
number in the answer comes from the executed query.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import time
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

from .retriever import Retriever
from .sql_guard import UnsafeSQL, check

DB = Path(os.environ.get("OPS_DB", Path(__file__).resolve().parents[2] / "data" / "northwind.db"))
MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")
MAX_ATTEMPTS = 2

SYSTEM = """You translate business questions into one SQLite query over the Northwind sales database.
Rules:
- Return exactly one read-only SELECT statement inside a ```sql block, nothing else.
- Follow the business definitions provided; they override your own assumptions about metric meaning.
- Quote the table "Order Details". Wrap date columns in date() before comparing.
- Return only the columns needed to answer, with clear aliases. Round money to 2 decimals.
"""


@dataclass
class Result:
    question: str
    sql: str | None = None
    columns: list[str] = field(default_factory=list)
    rows: list[list] = field(default_factory=list)
    answer: str | None = None
    citations: list[str] = field(default_factory=list)
    error: str | None = None
    attempts: int = 0
    seconds: float = 0.0


def connect() -> sqlite3.Connection:
    return sqlite3.connect(f"file:{DB}?mode=ro", uri=True)


@lru_cache(maxsize=1)
def schema_text() -> str:
    con = connect()
    lines = []
    for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                            "AND name NOT IN ('CustomerCustomerDemo','CustomerDemographics') ORDER BY name"):
        cols = [f"{r[1]} {r[2]}" for r in con.execute(f'PRAGMA table_info("{t}")') if r[1] not in ("Picture", "Photo")]
        lines.append(f'"{t}"({", ".join(cols)})')
    return "\n".join(lines)


def _client():
    import anthropic
    # Tolerate keys pasted with surrounding whitespace, quotes or a trailing backslash.
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip().strip('"\'\\ ').strip()
    return anthropic.Anthropic(api_key=key or None)


def _extract_sql(text: str) -> str:
    m = re.search(r"```sql\s*(.*?)```", text, re.S | re.I)
    return (m.group(1) if m else text).strip().rstrip(";")


def generate_sql(question: str, context: list[str], llm, feedback: str | None = None) -> str:
    parts = [f"Database schema:\n{schema_text()}"]
    if context:
        parts.append("Business definitions (follow these):\n" + "\n\n".join(context))
    parts.append(f"Question: {question}")
    if feedback:
        parts.append(f"Your previous query failed: {feedback}\nReturn a corrected query.")
    msg = llm.messages.create(model=MODEL, max_tokens=1024, system=SYSTEM,
                              messages=[{"role": "user", "content": "\n\n".join(parts)}])
    return _extract_sql("".join(b.text for b in msg.content if b.type == "text"))


def run_sql(sql: str) -> tuple[list[str], list[list]]:
    cur = connect().execute(sql)
    return [d[0] for d in cur.description], [list(r) for r in cur.fetchall()]


def ask(question: str, retriever: Retriever | None = None, llm=None, explain: bool = True, k: int = 4) -> Result:
    start = time.perf_counter()
    llm = llm or _client()
    res = Result(question)
    hits = retriever.search(question, k=k) if retriever else []
    res.citations = [c.id for c, _ in hits]
    context = [f"[{c.id}]\n{c.text}" for c, _ in hits]
    feedback = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        res.attempts = attempt
        try:
            res.sql = check(generate_sql(question, context, llm, feedback))
            res.columns, res.rows = run_sql(res.sql)
            res.error = None
            break
        except (UnsafeSQL, sqlite3.Error) as e:
            res.error = f"{type(e).__name__}: {e}"
            feedback = res.error
    if explain and res.error is None:
        preview = json.dumps({"columns": res.columns, "rows": res.rows[:20]}, ensure_ascii=False, default=str)
        msg = llm.messages.create(
            model=MODEL, max_tokens=300,
            system="Answer the user's question in their language in 1-3 sentences, using only numbers from the query result.",
            messages=[{"role": "user", "content": f"Question: {question}\nSQL: {res.sql}\nResult: {preview}"}])
        res.answer = "".join(b.text for b in msg.content if b.type == "text").strip()
    res.seconds = round(time.perf_counter() - start, 2)
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--embedder", default="tfidf", choices=["tfidf", "dense"])
    ap.add_argument("--rerank", action="store_true")
    ap.add_argument("--no-rag", action="store_true")
    args = ap.parse_args()
    retriever = None if args.no_rag else Retriever(args.embedder, args.rerank)
    print(json.dumps(asdict(ask(args.question, retriever)), ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
