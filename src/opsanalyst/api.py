"""FastAPI service and a minimal web page for business users.

    uvicorn opsanalyst.api:app --port 8000      # then open http://localhost:8000

POST /ask   {"question": "..."} -> answer, SQL, result rows, cited definitions
GET  /health
"""

from __future__ import annotations

import os
from dataclasses import asdict
from functools import lru_cache

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .agent import DB, ask
from .retriever import Retriever

app = FastAPI(title="GenAI ops analyst", version="1.0")


class Question(BaseModel):
    question: str = Field(..., min_length=3, max_length=500)


@lru_cache(maxsize=1)
def retriever() -> Retriever:
    return Retriever(os.environ.get("OPS_EMBEDDER", "tfidf"), os.environ.get("OPS_RERANK", "0") == "1")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "database": DB.exists(), "llm_key": bool(os.environ.get("ANTHROPIC_API_KEY"))}


@app.post("/ask")
def ask_endpoint(q: Question) -> dict:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise HTTPException(503, "ANTHROPIC_API_KEY is not configured")
    res = ask(q.question, retriever())
    if res.error:
        raise HTTPException(422, {"error": res.error, "sql": res.sql})
    out = asdict(res)
    out["rows"] = out["rows"][:50]
    return out


PAGE = """<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8"><title>營運資料問答</title>
<style>body{font-family:system-ui,sans-serif;max-width:860px;margin:40px auto;color:#1f2937}
input{width:75%;padding:10px;font-size:16px}button{padding:10px 16px;font-size:16px}
pre{background:#f3f4f6;padding:12px;white-space:pre-wrap}table{border-collapse:collapse}td,th{border:1px solid #e5e7eb;padding:4px 8px}</style></head>
<body><h1>營運資料問答 Ops Q&amp;A</h1>
<p>例：FY2023 哪個銷售區域的淨營收最高？ / What is the late shipment rate by shipper?</p>
<input id="q" placeholder="輸入問題"><button onclick="go()">查詢</button>
<div id="out"></div>
<script>
async function go(){const out=document.getElementById('out');out.textContent='查詢中…';
const r=await fetch('/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:document.getElementById('q').value})});
const d=await r.json();if(!r.ok){out.textContent=JSON.stringify(d.detail);return}
const esc=s=>String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
let t='<table><tr>'+d.columns.map(c=>'<th>'+esc(c)+'</th>').join('')+'</tr>'+d.rows.map(r=>'<tr>'+r.map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')+'</table>';
out.innerHTML='<h3>'+esc(d.answer)+'</h3>'+t+'<p>依據定義：'+d.citations.map(esc).join(', ')+'</p><pre>'+esc(d.sql)+'</pre>';}
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def page() -> str:
    return PAGE
