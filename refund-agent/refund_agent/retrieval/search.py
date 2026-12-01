"""1·10 Retrieval, query time: search wide and cheap, then narrow.

1. Embedding search (meaning) and full-text search (exact words) each return up to RETRIEVE_CANDIDATES chunks.
2. Reciprocal rank fusion merges the two lists.
3. A reranker scores the merged candidates against the question; only the best RERANK_TOP reach the model.
"""
from .. import config, db
from .embed import embed, rerank


def search(query: str, k: int | None = None) -> list[dict]:
    k = k or config.RERANK_TOP
    n = config.RETRIEVE_CANDIDATES
    qv = str(embed([query], kind="query")[0])
    vec = db.q("SELECT id FROM policy_chunks ORDER BY embedding <=> %s::vector LIMIT %s", qv, n)
    txt = db.q("SELECT id FROM policy_chunks, websearch_to_tsquery('english', %s) q WHERE tsv @@ q "
               "ORDER BY ts_rank_cd(tsv, q) DESC LIMIT %s", query, n)
    fused: dict[int, float] = {}
    for lst in (vec, txt):
        for rank, r in enumerate(lst):
            fused[r["id"]] = fused.get(r["id"], 0.0) + 1.0 / (60 + rank)
    ids = sorted(fused, key=lambda i: -fused[i])[: max(k * 4, 20)]
    if not ids:
        return []
    rows = {r["id"]: r for r in db.q("SELECT id, doc, section, context, content FROM policy_chunks WHERE id = ANY(%s)", ids)}
    cand = [rows[i] for i in ids]
    best = rerank(query, [c["context"] + " " + c["content"] for c in cand], k)
    return [dict(source=f"{cand[i]['doc']} › {cand[i]['section']}", text=cand[i]["content"]) for i in best]
