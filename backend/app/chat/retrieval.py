"""Lexical (TF-IDF) search over chat chunks.

No embedding API is part of this stack (Claude doesn't offer one, and
adding a second LLM provider just for embeddings didn't seem worth it for a
corpus of a handful of PDFs). Pure-Python TF-IDF + cosine similarity is
dependency-free, deterministic, and easy to reason about at this scale —
the tradeoff is it matches on wording rather than meaning, which is worth
revisiting if the corpus grows or questions get more paraphrase-heavy than
the sample set.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from backend.app.chat.chunking import Chunk

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    """
    a an the and or but if then else of to in on for with as by at from
    is are was were be been being this that these those it its it's their
    they them his her he she we us our your you i not no nor do does did
    have has had will would can could should may might shall must about
    into over under again further once here there all any both each few
    more most other some such only own same so than too very s t just
    """.split()
)


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS and len(t) > 1]


class TfidfIndex:
    def __init__(self, chunks: list[Chunk]):
        self._chunks = {chunk.id: chunk for chunk in chunks}

        doc_tokens = {chunk.id: tokenize(chunk.text) for chunk in chunks}
        doc_freq: Counter[str] = Counter()
        for tokens in doc_tokens.values():
            doc_freq.update(set(tokens))

        n_docs = len(chunks) or 1
        self._idf = {term: math.log((n_docs + 1) / (freq + 1)) + 1 for term, freq in doc_freq.items()}

        self._vectors = {cid: self._vectorize(tokens) for cid, tokens in doc_tokens.items()}
        self._norms = {
            cid: math.sqrt(sum(weight * weight for weight in vector.values()))
            for cid, vector in self._vectors.items()
        }

    def _vectorize(self, tokens: list[str]) -> dict[str, float]:
        term_freq = Counter(tokens)
        return {term: count * self._idf.get(term, 0.0) for term, count in term_freq.items()}

    def search(self, query: str, top_k: int) -> list[tuple[Chunk, float]]:
        query_vector = self._vectorize(tokenize(query))
        query_norm = math.sqrt(sum(weight * weight for weight in query_vector.values()))
        if query_norm == 0:
            return []

        scored: list[tuple[Chunk, float]] = []
        for chunk_id, vector in self._vectors.items():
            norm = self._norms[chunk_id]
            if norm == 0:
                continue
            dot = sum(weight * vector.get(term, 0.0) for term, weight in query_vector.items())
            if dot == 0:
                continue
            scored.append((self._chunks[chunk_id], dot / (query_norm * norm)))

        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:top_k]
