"""Knowledge-base retrieval: chunking, embeddings, FAISS vector index, optional reranker.

Chunks are the `## id` sections of the Markdown files in knowledge/. Each chunk
carries its id (e.g. metric:net_revenue) so answers can cite where a definition
came from and retrieval can be scored against labelled questions.

Embedders:
* ``tfidf`` - scikit-learn TF-IDF (character n-grams, works for Chinese and English); no download.
* ``dense`` - intfloat/multilingual-e5-small dense embeddings (Chinese + English) via sentence-transformers.
Reranker:
* ``BAAI/bge-reranker-base`` cross-encoder (Chinese + English) re-scores the top candidates.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import faiss
import numpy as np

KNOWLEDGE = Path(os.environ.get("OPS_KNOWLEDGE", Path(__file__).resolve().parents[2] / "knowledge"))
DENSE_MODEL = os.environ.get("OPS_EMBED_MODEL", "intfloat/multilingual-e5-small")
RERANK_MODEL = os.environ.get("OPS_RERANK_MODEL", "BAAI/bge-reranker-base")


@dataclass(frozen=True)
class Chunk:
    id: str
    text: str
    source: str


def load_chunks(folder: Path = KNOWLEDGE) -> list[Chunk]:
    chunks = []
    for md in sorted(folder.glob("*.md")):
        for m in re.finditer(r"^## (\S+)\n(.*?)(?=^## |\Z)", md.read_text(), re.S | re.M):
            chunks.append(Chunk(m.group(1), m.group(2).strip(), md.name))
    return chunks


class TfidfEmbedder:
    name = "tfidf"

    def fit(self, texts: list[str]):
        from sklearn.feature_extraction.text import TfidfVectorizer
        self.vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True).fit(texts)
        return self

    def encode(self, texts: list[str], query: bool = False) -> np.ndarray:
        x = self.vec.transform(texts).toarray().astype("float32")
        return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-9)


class DenseEmbedder:
    name = "dense"

    def fit(self, texts: list[str]):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(DENSE_MODEL, device="cpu")
        return self

    def encode(self, texts: list[str], query: bool = False) -> np.ndarray:
        prefix = "query: " if query else "passage: "  # e5 models expect these prefixes
        return self.model.encode([prefix + t for t in texts], normalize_embeddings=True, batch_size=16).astype("float32")


@lru_cache(maxsize=1)
def _reranker():
    from sentence_transformers import CrossEncoder
    return CrossEncoder(RERANK_MODEL, device="cpu")


class Retriever:
    """FAISS inner-product index over normalised chunk embeddings."""

    def __init__(self, embedder: str = "tfidf", rerank: bool = False, chunks: list[Chunk] | None = None):
        self.chunks = chunks or load_chunks()
        texts = [f"{c.id}\n{c.text}" for c in self.chunks]
        self.embedder = (DenseEmbedder() if embedder == "dense" else TfidfEmbedder()).fit(texts)
        vecs = self.embedder.encode(texts)
        self.index = faiss.IndexFlatIP(vecs.shape[1])
        self.index.add(vecs)
        self.rerank = rerank

    def search(self, query: str, k: int = 4, candidates: int = 10) -> list[tuple[Chunk, float]]:
        n = min(candidates if self.rerank else k, len(self.chunks))
        scores, idx = self.index.search(self.embedder.encode([query], query=True), n)
        hits = [(self.chunks[i], float(s)) for i, s in zip(idx[0], scores[0])]
        if self.rerank:
            rs = _reranker().predict([(query, f"{c.id}\n{c.text}") for c, _ in hits])
            hits = sorted(((c, float(s)) for (c, _), s in zip(hits, rs)), key=lambda t: -t[1])
        return hits[:k]
