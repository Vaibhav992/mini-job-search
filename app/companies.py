import asyncio
import csv
import html
import re

import httpx

from app import db
from app.config import DATA
from app.sources import ATS, JobPost, fetch
from app.text import compact, normalize

BOARD_URLS = {
    "greenhouse": "https://job-boards.greenhouse.io/{}",
    "lever": "https://jobs.lever.co/{}",
    "ashby": "https://jobs.ashbyhq.com/{}",
    "smartrecruiters": "https://careers.smartrecruiters.com/{}",
    "workable": "https://apply.workable.com/{}",
    "recruitee": "https://{}.recruitee.com",
}

BOARD_LINKS = [
    ("greenhouse", re.compile(r"greenhouse\.io/(?:v1/boards/|embed/job_board(?:/js)?\?for=|embed/job_app\?for=)([\w-]+)", re.I)),
    ("greenhouse", re.compile(r"(?:job-boards|boards)(?:\.eu)?\.greenhouse\.io/(?!embed)([\w-]+)", re.I)),
    ("lever", re.compile(r"jobs\.lever\.co/([\w-]+)", re.I)),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([\w.%-]+)", re.I)),
    ("smartrecruiters", re.compile(r"(?:careers|jobs)\.smartrecruiters\.com/([\w-]+)", re.I)),
    ("workable", re.compile(r"apply\.workable\.com/(?!api|j/)([\w-]+)", re.I)),
    ("recruitee", re.compile(r"https?://(?!www\.|docs\.|api\.)([\w-]+)\.recruitee\.com", re.I)),
]

GUESSABLE = ("greenhouse", "lever", "ashby", "smartrecruiters")
LEGAL = {"inc", "ltd", "limited", "llc", "gmbh", "corp", "corporation", "co", "pvt", "private", "ag", "bv", "plc"}
TITLE_EXTRAS = {"technologies", "software", "io", "com", "hq", "job", "board", "careers"}
MAX_DISCOVERIES = 40


def load_seed():
    with open(DATA / "companies.csv", encoding="utf-8", newline="") as file:
        seeds = [(r["name"], r["ats"], r["slug"], r["careers_url"]) for r in csv.DictReader(file)]
    with db.connection() as conn:
        conn.execute(
            """insert into companies (name, ats, slug, careers_url)
               select * from unnest(%s::text[], %s::text[], %s::text[], %s::text[])
               on conflict (ats, slug) do nothing""",
            [list(column) for column in zip(*seeds)],
        )


def save(name, ats, slug, origin):
    return db.row(
        """insert into companies (name, ats, slug, careers_url, origin) values (%s, %s, %s, %s, %s)
           on conflict (ats, slug) do update set active = true
           returning *""",
        (name, ats, slug, BOARD_URLS[ats].format(slug), origin),
    )


def find_board(text: str) -> tuple[str, str] | None:
    for ats, pattern in BOARD_LINKS:
        found = pattern.search(text)
        if found:
            return ats, found.group(1)
    return None


def core_words(name: str) -> list[str]:
    words = normalize(name).split()
    return [word for word in words if word not in LEGAL] or words


def same_name(title: str, wanted: str) -> bool:
    found, words = core_words(title), core_words(wanted)
    if "".join(found) == "".join(words):
        return True
    return found[: len(words)] == words and set(found[len(words) :]) <= TITLE_EXTRAS


def slug_guesses(name: str) -> list[str]:
    words = core_words(name.replace("+", "").replace("#", ""))
    return list(dict.fromkeys(guess for guess in ("".join(words), "-".join(words)) if len(guess) > 1))


async def board_name(http: httpx.AsyncClient, ats: str, slug: str) -> str:
    if ats == "greenhouse":
        return (await fetch(http, f"https://boards-api.greenhouse.io/v1/boards/{slug}")).json()["name"]
    if ats == "smartrecruiters":
        postings = (await fetch(http, f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=1")).json()["content"]
        return postings[0]["company"]["name"] if postings else slug
    if ats == "workable":
        return (await fetch(http, f"https://apply.workable.com/api/v1/widget/accounts/{slug}")).json()["name"]
    if ats == "recruitee":
        offers = (await fetch(http, f"https://{slug}.recruitee.com/api/offers/")).json()["offers"]
        return offers[0]["company_name"] if offers else slug
    page = (await fetch(http, BOARD_URLS[ats].format(slug))).text
    title = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
    name = html.unescape(title.group(1)).strip() if title else slug
    return re.sub(r"\s*(?:-\s*)?\bjobs\b\s*$", "", name, flags=re.I).strip() or slug


async def probe(http, ats, slug) -> list[JobPost]:
    try:
        return await ATS[ats](http, slug, slug)
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 404:
            return []
        raise


async def find_by_name(http, name: str) -> tuple[str, str, str, list[JobPost]] | None:
    for slug in slug_guesses(name):
        boards = await asyncio.gather(*(probe(http, ats, slug) for ats in GUESSABLE))
        ranked = sorted(zip(GUESSABLE, boards), key=lambda pair: len(pair[1]), reverse=True)
        for ats, posts in ranked:
            if not posts:
                break
            try:
                title = await board_name(http, ats, slug)
            except (httpx.HTTPError, KeyError, ValueError):
                continue
            if same_name(title, name):
                return ats, slug, title, posts
    return None


async def add_company(http, query: str) -> dict:
    query = query.strip()
    if re.match(r"https?://", query, re.I):
        board = find_board(query) or find_board((await fetch(http, query)).text)
        if not board:
            raise LookupError("No supported job board (Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee) is linked from that page.")
        ats, slug = board
        await fetch(http, BOARD_URLS[ats].format(slug))
        return save(await board_name(http, ats, slug), ats, slug, "manual")
    match = await find_by_name(http, query)
    if not match:
        raise LookupError(f"No public job board found for {query}. Try pasting the careers page URL.")
    ats, slug, title, _ = match
    return save(title, ats, slug, "manual")


async def discover(http, posts: list[JobPost]) -> int:
    known = {compact(r["name"]) for r in db.rows("select name from companies")}
    known |= {r["name_key"] for r in db.rows("select name_key from discovery_attempts where tried_at > now() - interval '30 days'")}
    unknown: dict[str, list[JobPost]] = {}
    for post in posts:
        key = compact(post.company_name)
        if key and key not in known:
            unknown.setdefault(key, []).append(post)
    limit = asyncio.Semaphore(6)

    async def attempt(company_posts):
        name = company_posts[0].company_name
        async with limit:
            board = find_board(" ".join(f"{p.url} {p.raw_description}" for p in company_posts))
            if board and await probe(http, *board):
                title = await board_name(http, *board)
                return (*board, name) if same_name(title, name) else None
            match = await find_by_name(http, name)
        if not match:
            return None
        ats, slug, _, board_posts = match
        listed = {normalize(p.title) for p in board_posts}
        return (ats, slug, name) if any(normalize(p.title) in listed for p in company_posts) else None

    batch = list(unknown.items())[:MAX_DISCOVERIES]
    results = await asyncio.gather(*(attempt(company_posts) for _, company_posts in batch), return_exceptions=True)
    found = 0
    for (key, company_posts), result in zip(batch, results):
        if isinstance(result, tuple):
            ats, slug, title = result
            save(title, ats, slug, "discovered")
            found += 1
        if not isinstance(result, BaseException):
            db.execute(
                """insert into discovery_attempts (name_key, company_name, found) values (%s, %s, %s)
                   on conflict (name_key) do update set found = excluded.found, tried_at = now()""",
                (key, company_posts[0].company_name, isinstance(result, tuple)),
            )
    return found


def refresh_stats():
    db.execute(
        """with open as (select * from jobs where closed_at is null and company_id is not null),
           totals as (
               select company_id, count(*) as open_jobs,
                      count(*) filter (where coalesce(posted_at, first_seen_at) > now() - interval '7 days') as new_jobs,
                      count(*) filter (where remote) as remote_jobs
               from open group by company_id
           ),
           skill_rank as (
               select company_id, skill, row_number() over (partition by company_id order by count(*) desc, skill) as place
               from open, unnest(skills) as skill group by company_id, skill
           ),
           location_rank as (
               select company_id, location, row_number() over (partition by company_id order by count(*) desc, location) as place
               from open where location <> '' group by company_id, location
           )
           update companies c set
               open_jobs = coalesce(t.open_jobs, 0),
               new_jobs_7d = coalesce(t.new_jobs, 0),
               remote_jobs = coalesce(t.remote_jobs, 0),
               top_skills = coalesce((select array_agg(skill order by place) from skill_rank s where s.company_id = c.id and place <= 8), '{}'),
               top_locations = coalesce((select array_agg(location order by place) from location_rank l where l.company_id = c.id and place <= 3), '{}')
           from companies base left join totals t on t.company_id = base.id
           where base.id = c.id"""
    )
