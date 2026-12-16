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
    """Strict: the exact same result set (column order ignored)."""
    return normalise(pred_rows) == normalise(gold_rows)


def contains_answer(pred_rows: list[list], gold_rows: list[list]) -> bool:
    """Lenient: the result contains the gold answer, e.g. a top-1 question answered with
    the name plus its amount, or a ranked list whose first row is the gold row."""
    if same_result(pred_rows, gold_rows):
        return True
    if not pred_rows or not gold_rows:
        return False
    from itertools import permutations
    width = len(gold_rows[0])
    if width > len(pred_rows[0]):
        return False
    candidates = [pred_rows[:1]] if len(gold_rows) == 1 else [pred_rows]
    for rows in candidates:
        for cols in permutations(range(len(pred_rows[0])), width):
            if same_result([[r[c] for c in cols] for r in rows], gold_rows):
                return True
    return False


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
    correct, answered, errors, details = 0, 0, 0, []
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
        has = res.error is None and contains_answer(res.rows, gold_rows)
        correct += ok
        answered += has
        errors += res.error is not None
        details.append({"id": q["id"], "ok": ok, "contains_answer": has, "sql": res.sql, "error": res.error,
                        "attempts": res.attempts})
    return summarise(config, qs, details, errors)


def summarise(config: str, qs: list[dict], details: list[dict], errors: int) -> dict:
    correct = sum(d["ok"] for d in details)
    answered = sum(d.get("contains_answer", False) for d in details)
    return {"config": config, "execution_accuracy": correct / len(qs), "correct": correct,
            "answer_accuracy": answered / len(qs), "contains_answer": answered,
            "questions": len(qs), "sql_errors_after_retry": errors, "details": details}


def rescore(out: dict, qs: list[dict]) -> None:
    """Re-score saved SQL with the current metrics (no API calls)."""
    for name, block in out.get("text_to_sql", {}).items():
        for d in block["details"]:
            gold = run_sql(next(q for q in qs if q["id"] == d["id"])["gold_sql"])[1]
            pred = run_sql(d["sql"])[1] if d["sql"] and not d["error"] else None
            d["ok"] = pred is not None and same_result(pred, gold)
            d["contains_answer"] = pred is not None and contains_answer(pred, gold)
        out["text_to_sql"][name] = summarise(name, qs, block["details"], block["sql_errors_after_retry"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--retrieval", nargs="*", default=[])
    ap.add_argument("--sql", action="store_true")
    ap.add_argument("--sql-retriever", default="dense+rerank")
    ap.add_argument("--rescore", action="store_true", help="re-score saved Text-to-SQL results, no API calls")
    ap.add_argument("--out", type=Path, default=ROOT / "results" / "eval.json")
    args = ap.parse_args()
    qs = load_questions()
    out = json.loads(args.out.read_text()) if args.out.exists() else {}
    out["questions"] = len(qs)
    if args.retrieval:
        out["retrieval"] = {name: eval_retrieval(name, qs) for name in args.retrieval}
        for name, m in out["retrieval"].items():
            print(f"retrieval {name:12s} recall@4 {m['recall_at_4']:.3f} all-needed@4 {m['all_needed_chunks_at_4']:.3f} MRR {m['mrr']:.3f}")
    if args.rescore:
        rescore(out, qs)
    if args.sql or args.rescore:
        if args.rescore:
            for name, m in out.get("text_to_sql", {}).items():
                print(f"text-to-sql {name:20s} strict {m['correct']}/{m['questions']}  contains-answer {m['contains_answer']}/{m['questions']}")
    if args.sql:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            sys.exit("ANTHROPIC_API_KEY is not set; skipping Text-to-SQL evaluation")
        out["model"] = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")
        out["text_to_sql"] = {"schema_only": eval_sql("schema_only", qs, None)}
        (args.out).write_text(json.dumps(out, indent=2, ensure_ascii=False))  # keep partial results if the next run fails
        out["text_to_sql"][f"rag_{args.sql_retriever}"] = eval_sql(f"rag_{args.sql_retriever}", qs, make_retriever(args.sql_retriever))
        for name, m in out["text_to_sql"].items():
            print(f"text-to-sql {name:20s} strict {m['correct']}/{m['questions']}  contains-answer {m['contains_answer']}/{m['questions']}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
