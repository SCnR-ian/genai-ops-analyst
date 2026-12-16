"""Guard, retrieval, result comparison and the agent loop (fake LLM, no API key)."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from opsanalyst import agent
from opsanalyst.retriever import Retriever, load_chunks
from opsanalyst.sql_guard import UnsafeSQL, check

ROOT = Path(__file__).resolve().parents[1]
import sys; sys.path.insert(0, str(ROOT / "eval"))
from run_eval import same_result  # noqa: E402


@pytest.mark.parametrize("sql", ["DROP TABLE Orders", "SELECT 1; DELETE FROM Orders", "PRAGMA table_info(Orders)",
                                 "SELECT * FROM sqlite_master", "ATTACH DATABASE 'x' AS y",
                                 "UPDATE Products SET UnitPrice = 0"])
def test_guard_blocks_unsafe_sql(sql):
    with pytest.raises(UnsafeSQL):
        check(sql)


def test_guard_allows_select_and_adds_limit():
    out = check('SELECT ProductName FROM Products')
    assert out.endswith("LIMIT 200")
    assert "LIMIT 5" in check('WITH t AS (SELECT * FROM Orders) SELECT * FROM t LIMIT 5')


def test_database_is_opened_read_only():
    with pytest.raises(Exception):
        agent.connect().execute("DELETE FROM Shippers")


def test_knowledge_chunks_and_retrieval():
    chunks = load_chunks()
    assert len(chunks) == len({c.id for c in chunks}) >= 20
    hits = [c.id for c, _ in Retriever("tfidf").search("延遲出貨率是多少", k=4)]
    assert "metric:late_shipment_rate" in hits


def test_every_question_label_exists():
    ids = {c.id for c in load_chunks()}
    for line in (ROOT / "eval" / "questions.jsonl").read_text().splitlines():
        assert set(json.loads(line)["relevant"]) <= ids


def test_result_comparison():
    assert same_result([[1.004, "A"]], [["a", 1.0]])
    assert same_result([[1], [2]], [[2], [1]])
    assert not same_result([[1]], [[1], [1]])
    assert not same_result([[3.1]], [[3.2]])


class FakeLLM:
    """First answer is broken SQL, second is correct: tests the retry path."""

    def __init__(self):
        self.messages = self
        self.prompts = []

    def create(self, **kw):
        self.prompts.append(kw["messages"][0]["content"])
        sql = "SELECT COUNT(*) FROM Shipers" if len(self.prompts) == 1 else "SELECT COUNT(*) AS n FROM Shippers"
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=f"```sql\n{sql}\n```")])


def test_agent_retries_after_sql_error_and_uses_definitions():
    llm = FakeLLM()
    res = agent.ask("How many shippers are there?", Retriever("tfidf"), llm=llm, explain=False)
    assert res.error is None and res.rows == [[3]] and res.attempts == 2
    assert "Business definitions" in llm.prompts[0]
    assert "previous query failed" in llm.prompts[1]
