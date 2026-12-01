"""Embeddings and reranking.

With VOYAGE_API_KEY set: Voyage AI embeddings and reranker (the embedding partner Anthropic recommends).
Without it: a local hashing embedding and a word-overlap reranker, so the system and tests run offline.
The offline versions are for development only; evals should run with the real ones.
"""
import hashlib
import math
import re

import httpx

from .. import config

WORD = re.compile(r"[a-z0-9]+")
STOP = set("a an the of for to in on is are was be it my your our we you i and or do does how what can with this that".split())


def _words(text: str) -> list[str]:
    """Lower-case words, stop words dropped, crude stemming (offline mode only)."""
    out = []
    for w in WORD.findall(text.lower()):
        if w in STOP:
            continue
        for suf in ("ing", "ed", "es", "s"):
            if len(w) > 4 and w.endswith(suf):
                w = w[: -len(suf)]
                break
        out.append(w)
    return out


def _local(text: str) -> list[float]:
    v = [0.0] * config.EMBED_DIM
    words = _words(text)
    for w in words + [a + "_" + b for a, b in zip(words, words[1:])]:
        h = int(hashlib.md5(w.encode()).hexdigest(), 16)
        v[h % config.EMBED_DIM] += 1.0 if (h >> 64) & 1 else -1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def embed(texts: list[str], kind: str = "document") -> list[list[float]]:
    if not config.VOYAGE_API_KEY:
        return [_local(t) for t in texts]
    r = httpx.post("https://api.voyageai.com/v1/embeddings", timeout=30,
                   headers={"Authorization": f"Bearer {config.VOYAGE_API_KEY}"},
                   json={"input": texts, "model": config.EMBED_MODEL, "input_type": kind, "output_dimension": config.EMBED_DIM})
    r.raise_for_status()
    return [d["embedding"] for d in r.json()["data"]]


def rerank(query: str, docs: list[str], top: int) -> list[int]:
    """Return the indexes of the best `top` docs for the query, best first."""
    if not docs:
        return []
    if not config.VOYAGE_API_KEY:
        qw = set(_words(query))
        score = [len(qw & set(_words(d))) / (1 + 0.1 * math.log(1 + len(d))) for d in docs]
        return sorted(range(len(docs)), key=lambda i: -score[i])[:top]
    r = httpx.post("https://api.voyageai.com/v1/rerank", timeout=30,
                   headers={"Authorization": f"Bearer {config.VOYAGE_API_KEY}"},
                   json={"query": query, "documents": docs, "model": config.RERANK_MODEL, "top_k": top})
    r.raise_for_status()
    return [d["index"] for d in r.json()["data"]]
