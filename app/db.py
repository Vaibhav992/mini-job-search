from contextlib import contextmanager
from pathlib import Path

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import settings

pool: ConnectionPool | None = None


def open_pool():
    global pool
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is empty. Add your Neon connection string to .env, or to the secrets of the place it runs in.")
    with psycopg.connect(settings.database_url, prepare_threshold=None, connect_timeout=10) as conn:
        conn.execute("create extension if not exists vector")
        conn.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
    pool = ConnectionPool(
        settings.database_url,
        min_size=0,
        max_size=5,
        max_idle=60,
        kwargs={"row_factory": dict_row, "prepare_threshold": None, "connect_timeout": 10},
        configure=configure,
        check=ConnectionPool.check_connection,
        open=True,
    )


def configure(conn):
    register_vector(conn)
    conn.commit()


def close_pool():
    if pool:
        pool.close()


@contextmanager
def connection():
    with pool.connection() as conn:
        yield conn


def rows(sql, params=None):
    with connection() as conn:
        return conn.execute(sql, params).fetchall()


def row(sql, params=None):
    with connection() as conn:
        return conn.execute(sql, params).fetchone()


def execute(sql, params=None):
    with connection() as conn:
        return conn.execute(sql, params).rowcount
