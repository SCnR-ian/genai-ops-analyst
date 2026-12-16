"""Evaluate retrieval and Text-to-SQL on eval/questions.jsonl.

    python eval/run_eval.py --retrieval tfidf dense dense+rerank     # no API key needed
    python eval/run_eval.py --sql                               # needs ANTHROPIC_API_KEY

Retrieval: recall@4 of the labelled knowledge chunks, share of questions where
*all* needed chunks are retrieved, and MRR.
Text-to-SQL: execution accuracy - the generated query's result must equal the
gold query's result (rows compared as multisets, numbers rounded to 2 dp,
column order ignored). Compared with and without retrieved definitions.
Results are written to results/eval.json.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opsanalyst.agent import ask, run_sql  # noqa: E402
from opsanalyst.retriever import Retriever  # noqa: E402

K = 4


def load_questions() -> list[dict]:
    return [json.loads(l) for l in (ROOT / "eval" / "questions.jsonl").read_text().splitlines() if l.strip()]


def normalise(rows: list[list]) -> Counter:
    def cell(v):
        if isinstance(v, float):
            return f"{round(v, 2):.2f}"
        if isinstance(v, int):
            return f"{v:.2f}"
        return str(v).strip().lower()
    return Counter(tuple(sorted(cell(v) for v in r)) for r in rows)


def same_result(pred_rows: list[list], gold_rows: list[list]) -> bool:
    return normalise(pred_rows) == normalise(gold_rows)


def make_retriever(name: str) -> Retriever:
    embedder, _, rerank = name.partition("+")
    return Retriever(embedder, rerank == "rerank")


def eval_retrieval(name: str, qs: list[dict]) -> dict:
    r = make_retriever(name)
    recall, all_hit, rr = [], 0, []
    start = time.perf_counter()
    for q in qs:
        got = [c.id for c, _ in r.search(q["question"], k=K)]
        rel = set(q["relevant"])
        recall.append(len(rel & set(got)) / len(rel))
        all_hit += rel <= set(got)
        first = next((i for i, g in enumerate(got, 1) if g in rel), None)
        rr.append(1 / first if first else 0.0)
    return {"recall_at_4": sum(recall) / len(qs), "all_needed_chunks_at_4": all_hit / len(qs),
            "mrr": sum(rr) / len(qs), "ms_per_query": round(1000 * (time.perf_counter() - start) / len(qs), 1)}


def eval_sql(config: str, qs: list[dict], retriever: Retriever | None) -> dict:
    correct, errors, details = 0, 0, []
    for q in qs:
        gold_cols, gold_rows = run_sql(q["gold_sql"])
        try:
            res = ask(q["question"], retriever, explain=False)
        except Exception as e:  # API/auth/network errors: record the type, never the key
            details.append({"id": q["id"], "ok": False, "sql": None, "error": f"{type(e).__name__}: {str(e)[:300]}", "attempts": 0})
            errors += 1
            if len(details) >= 2 and all(d["attempts"] == 0 for d in details):
                break  # the API itself is failing; stop instead of burning through every question
            continue
        ok = res.error is None and same_result(res.rows, gold_rows)
        correct += ok
        errors += res.error is not None
        details.append({"id": q["id"], "ok": ok, "sql": res.sql, "error": res.error, "attempts": res.attempts})
    return {"config": config, "execution_accuracy": correct / len(qs), "correct": correct,
            "questions": len(qs), "sql_errors_after_retry": errors, "details": details}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--retrieval", nargs="*", default=[])
    ap.add_argument("--sql", action="store_true")
    ap.add_argument("--sql-retriever", default="dense+rerank")
    ap.add_argument("--out", type=Path, default=ROOT / "results" / "eval.json")
    args = ap.parse_args()
    qs = load_questions()
    out = json.loads(args.out.read_text()) if args.out.exists() else {}
    out["questions"] = len(qs)
    if args.retrieval:
        out["retrieval"] = {name: eval_retrieval(name, qs) for name in args.retrieval}
        for name, m in out["retrieval"].items():
            print(f"retrieval {name:12s} recall@4 {m['recall_at_4']:.3f} all-needed@4 {m['all_needed_chunks_at_4']:.3f} MRR {m['mrr']:.3f}")
    if args.sql:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            sys.exit("ANTHROPIC_API_KEY is not set; skipping Text-to-SQL evaluation")
        out["model"] = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")
        out["text_to_sql"] = {"schema_only": eval_sql("schema_only", qs, None)}
        (args.out).write_text(json.dumps(out, indent=2, ensure_ascii=False))  # keep partial results if the next run fails
        out["text_to_sql"][f"rag_{args.sql_retriever}"] = eval_sql(f"rag_{args.sql_retriever}", qs, make_retriever(args.sql_retriever))
        for name, m in out["text_to_sql"].items():
            print(f"text-to-sql {name:20s} accuracy {m['execution_accuracy']:.3f} ({m['correct']}/{m['questions']})")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
