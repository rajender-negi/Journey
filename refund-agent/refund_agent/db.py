"""Small Postgres helpers. One connection per call keeps the MCP servers simple and stateless."""
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from . import config


@contextmanager
def conn(autocommit: bool = True):
    c = psycopg.connect(config.DATABASE_URL, autocommit=autocommit, row_factory=dict_row)
    try:
        yield c
    finally:
        c.close()


def q(sql: str, *args) -> list[dict]:
    with conn() as c:
        cur = c.execute(sql, args)
        return cur.fetchall() if cur.description else []


def one(sql: str, *args) -> dict | None:
    rows = q(sql, *args)
    return rows[0] if rows else None
