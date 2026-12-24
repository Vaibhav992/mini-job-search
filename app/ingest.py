import asyncio

import httpx

from app import companies, db
from app.experience import required_years
from app.skills import find_skills
from app.sources import ATS, FEEDS, JobPost, add_details, client
from app.text import compact

DETAILS_PER_RUN = 300
ERRORS = (httpx.HTTPError, KeyError, ValueError, TypeError)


async def fill_details(http, posts: list[JobPost]) -> list[JobPost]:
    newest = sorted(posts, key=lambda post: post.posted_at.timestamp() if post.posted_at else 0, reverse=True)[:DETAILS_PER_RUN]
    limit = asyncio.Semaphore(5)

    async def fill(post):
        async with limit:
            await add_details(http, post)
            return post

    results = await asyncio.gather(*(fill(post) for post in newest), return_exceptions=True)
    return [post for post in results if isinstance(post, JobPost)]


async def store(http, source: str, posts: list[JobPost], company_id: int | None = None) -> int:
    posts = list({post.external_id: post for post in posts}.values())
    known = {r["external_id"]: r["content_hash"] for r in db.rows("select external_id, content_hash from jobs where source = %s", (source,))}
    changed = [post for post in posts if known.get(post.external_id) != post.content_hash]
    if any(post.detail_url for post in changed):
        changed = await fill_details(http, changed)
    records = []
    for post in changed:
        description = post.description
        skills = {skill for skill in find_skills(f"{post.title}\n{description}") if compact(skill) != compact(post.company_name)}
        records.append(
            (
                source, post.external_id, company_id, post.company_name, post.title, post.department, post.location, post.remote,
                post.url, description, post.salary, sorted(skills), *required_years(post.title, description), post.fingerprint,
                post.content_hash, post.posted_at,
            )
        )
    with db.connection() as conn:
        conn.execute(
            "update jobs set last_seen_at = now(), closed_at = null where source = %s and external_id = any(%s)",
            (source, [post.external_id for post in posts]),
        )
        conn.cursor().executemany(
            """insert into jobs (source, external_id, company_id, company_name, title, department, location, remote,
                                 url, description, salary, skills, min_years, max_years, fingerprint, content_hash, posted_at)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               on conflict (source, external_id) do update set
                   company_id = excluded.company_id, company_name = excluded.company_name, title = excluded.title,
                   department = excluded.department, location = excluded.location, remote = excluded.remote,
                   url = excluded.url, description = excluded.description, salary = excluded.salary,
                   skills = excluded.skills, min_years = excluded.min_years, max_years = excluded.max_years, fingerprint = excluded.fingerprint, content_hash = excluded.content_hash,
                   posted_at = excluded.posted_at, embedding = null, last_seen_at = now(), closed_at = null""",
            records,
        )
        if company_id:
            conn.execute(
                "update jobs set closed_at = now() where source = %s and closed_at is null and external_id <> all(%s)",
                (source, [post.external_id for post in posts]),
            )
    return sum(post.external_id not in known for post in changed)


async def pull() -> dict:
    boards = db.rows("select id, name, ats, slug from companies where active order by id")
    stats = {"companies": len(boards), "openings": 0, "new": 0, "failed": []}
    limits = {ats: asyncio.Semaphore(6) for ats in ATS}
    feed_posts = []

    async with client() as http:

        async def pull_board(board):
            try:
                async with limits[board["ats"]]:
                    posts = await ATS[board["ats"]](http, board["slug"], board["name"])
                    added = await store(http, f"{board['ats']}:{board['slug']}", posts, board["id"])
                stats["openings"] += len(posts)
                stats["new"] += added
                error = None
            except ERRORS as failure:
                error = f"{type(failure).__name__}: {failure}"[:300]
                stats["failed"].append(board["name"])
            db.execute("update companies set last_checked_at = now(), last_error = %s where id = %s", (error, board["id"]))

        async def pull_feed(name):
            try:
                posts = await FEEDS[name](http)
                added = await store(http, name, posts)
                stats["openings"] += len(posts)
                stats["new"] += added
                feed_posts.extend(posts)
            except ERRORS:
                stats["failed"].append(name)

        await asyncio.gather(*(pull_board(board) for board in boards), *(pull_feed(name) for name in FEEDS))
        stats["discovered"] = await companies.discover(http, feed_posts)

    db.execute(
        "update jobs set closed_at = now() where company_id is null and closed_at is null and last_seen_at < now() - interval '7 days'"
    )
    companies.refresh_stats()
    return stats


if __name__ == "__main__":
    db.open_pool()
    companies.load_seed()
    print(asyncio.run(pull()))
    db.close_pool()
