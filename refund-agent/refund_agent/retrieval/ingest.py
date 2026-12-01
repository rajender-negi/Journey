"""1·10 Retrieval, ingestion: chunk the policy documents by section, add context, embed, store.

Contextual Retrieval (Anthropic): each chunk carries a line saying where it sits, so a chunk like
"within 15 days" is found for "electronics return policy" even though the chunk never repeats the title.
Here the context is built from the document and section titles; an LLM-written context can replace it.
"""
import pathlib
import re

from .. import db
from .embed import embed

POLICY = pathlib.Path(__file__).resolve().parents[2] / "seed" / "policy"


def chunks():
    for p in sorted(POLICY.glob("*.md")):
        text = p.read_text()
        title = re.search(r"^# (.+)$", text, re.M).group(1).strip()
        for sec in re.split(r"^## ", text, flags=re.M)[1:]:
            head, _, body = sec.partition("\n")
            yield dict(doc=title, section=head.strip(), context=f"From the {title}, section \"{head.strip()}\".", content=body.strip())


def ingest() -> int:
    cs = list(chunks())
    vecs = embed([c["context"] + " " + c["content"] for c in cs], kind="document")
    with db.conn(autocommit=False) as c:
        c.execute("TRUNCATE policy_chunks")
        for ch, v in zip(cs, vecs):
            c.execute("INSERT INTO policy_chunks(doc,section,context,content,embedding) VALUES (%s,%s,%s,%s,%s::vector)",
                      (ch["doc"], ch["section"], ch["context"], ch["content"], str(v)))
        c.commit()
    return len(cs)
