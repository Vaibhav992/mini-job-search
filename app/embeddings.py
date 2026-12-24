import os
import re
from functools import lru_cache

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

from fastembed import TextEmbedding

from app import db
from app.config import ROOT

MODEL = "BAAI/bge-small-en-v1.5"
ROLE_START = re.compile(r"^.{0,40}\b(responsibilit|requirement|qualification|what you|you will|about the role|the role|your role|job description)", re.I | re.M)


@lru_cache
def model() -> TextEmbedding:
    return TextEmbedding(MODEL, cache_dir=str(ROOT / ".cache" / "fastembed"))


def embed(texts: list[str]) -> list:
    return list(model().embed(texts, batch_size=16))


def job_text(job: dict) -> str:
    start = ROLE_START.search(job["description"])
    body = job["description"][start.start() if start else 0 :][:1200]
    return f"{job['title']}. {', '.join(job['skills'])}. {body}"


def embed_jobs(job_ids: list[int]) -> int:
    pending = db.rows("select id, title, skills, description from jobs where id = any(%s) and embedding is null", (job_ids,))
    pending.sort(key=lambda job: len(job["description"]))
    for start in range(0, len(pending), 64):
        batch = pending[start : start + 64]
        vectors = embed([job_text(job) for job in batch])
        with db.connection() as conn:
            conn.cursor().executemany(
                "update jobs set embedding = %s where id = %s", [(vector, job["id"]) for vector, job in zip(vectors, batch)]
            )
    return len(pending)
