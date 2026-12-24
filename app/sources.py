import asyncio
import html
import re
import xml.etree.ElementTree as ET
from datetime import datetime

import httpx
from pydantic import BaseModel

from app.text import compact, digest, html_to_text, normalize, parse_date

HEADERS = {"User-Agent": "daily-job-matcher/1.0 (personal job search)", "Accept": "application/json, text/xml, */*"}
MAX_DESCRIPTION = 12000
FLAG = re.compile("[\U0001F1E6-\U0001F1FF]")


class JobPost(BaseModel):
    source: str
    external_id: str
    company_name: str
    title: str
    url: str
    department: str = ""
    location: str = ""
    remote: bool = False
    raw_description: str = ""
    salary: str = ""
    posted_at: datetime | None = None
    detail_url: str = ""

    @property
    def content_hash(self) -> str:
        body = f"{self.detail_url} {self.posted_at}" if self.detail_url else self.raw_description
        return digest(self.title, self.location, self.remote, self.salary, self.url, body)

    @property
    def fingerprint(self) -> str:
        return digest(compact(self.company_name), normalize(self.title))

    @property
    def description(self) -> str:
        return html_to_text(self.raw_description)[:MAX_DESCRIPTION]


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(headers=HEADERS, timeout=30, follow_redirects=True)


async def fetch(http: httpx.AsyncClient, url: str) -> httpx.Response:
    for attempt in range(3):
        try:
            response = await http.get(url)
        except httpx.TransportError:
            if attempt == 2:
                raise
            await asyncio.sleep(2**attempt)
            continue
        if response.status_code != 429 and response.status_code < 500 or attempt == 2:
            break
        wait = response.headers.get("Retry-After", "")
        await asyncio.sleep(min(int(wait), 20) if wait.isdigit() else 2 ** (attempt + 1))
    response.raise_for_status()
    return response


def join(*parts, sep=", ") -> str:
    return sep.join(dict.fromkeys(str(part).strip() for part in parts if part))


async def greenhouse(http, slug, name) -> list[JobPost]:
    data = (await fetch(http, f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")).json()
    posts = []
    for job in data["jobs"]:
        location = (job.get("location") or {}).get("name") or ""
        posts.append(
            JobPost(
                source=f"greenhouse:{slug}",
                external_id=str(job["id"]),
                company_name=name,
                title=job["title"],
                url=job["absolute_url"],
                department=join(*(d.get("name") for d in job.get("departments") or [])),
                location=location,
                remote="remote" in location.lower(),
                raw_description=html.unescape(job.get("content") or ""),
                posted_at=parse_date(job.get("first_published") or job.get("updated_at")),
            )
        )
    return posts


async def lever(http, slug, name) -> list[JobPost]:
    data = (await fetch(http, f"https://api.lever.co/v0/postings/{slug}?mode=json")).json()
    posts = []
    for job in data:
        categories = job.get("categories") or {}
        sections = "".join(f"<h3>{part['text']}</h3>{part['content']}" for part in job.get("lists") or [])
        location = join(*(categories.get("allLocations") or [categories.get("location")]), sep="; ")
        pay = job.get("salaryRange") or {}
        posts.append(
            JobPost(
                source=f"lever:{slug}",
                external_id=job["id"],
                company_name=name,
                title=job["text"],
                url=job["hostedUrl"],
                department=join(categories.get("department"), categories.get("team")),
                location=location,
                remote=job.get("workplaceType") == "remote" or "remote" in location.lower(),
                raw_description=(job.get("description") or "") + sections + (job.get("additional") or ""),
                salary=f"{pay['currency']} {pay['min']}-{pay['max']}" if pay.get("min") and pay.get("max") else "",
                posted_at=parse_date(job.get("createdAt")),
            )
        )
    return posts


async def ashby(http, slug, name) -> list[JobPost]:
    url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true"
    data = (await fetch(http, url)).json()
    posts = []
    for job in data["jobs"]:
        if not job.get("isListed", True):
            continue
        others = (place.get("location") for place in job.get("secondaryLocations") or [])
        posts.append(
            JobPost(
                source=f"ashby:{slug}",
                external_id=job["id"],
                company_name=name,
                title=job["title"],
                url=job["jobUrl"],
                department=join(job.get("department"), job.get("team")),
                location=join(job.get("location"), *others, sep="; "),
                remote=bool(job.get("isRemote")),
                raw_description=job.get("descriptionHtml") or "",
                salary=(job.get("compensation") or {}).get("compensationTierSummary") or "",
                posted_at=parse_date(job.get("publishedAt")),
            )
        )
    return posts


async def workable(http, slug, name) -> list[JobPost]:
    url = f"https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true"
    data = (await fetch(http, url)).json()
    return [
        JobPost(
            source=f"workable:{slug}",
            external_id=job["shortcode"],
            company_name=name,
            title=job["title"],
            url=job["url"],
            department=job.get("department") or "",
            location=join(job.get("city"), job.get("state"), job.get("country")),
            remote=bool(job.get("telecommuting")),
            raw_description=job.get("description") or "",
            posted_at=parse_date(job.get("published_on") or job.get("created_at")),
        )
        for job in data["jobs"]
    ]


async def recruitee(http, slug, name) -> list[JobPost]:
    data = (await fetch(http, f"https://{slug}.recruitee.com/api/offers/")).json()
    return [
        JobPost(
            source=f"recruitee:{slug}",
            external_id=str(job["id"]),
            company_name=name,
            title=job["title"],
            url=job["careers_url"],
            department=job.get("department") or "",
            location=job.get("location") or "",
            remote=bool(job.get("remote")),
            raw_description=(job.get("description") or "") + (job.get("requirements") or ""),
            posted_at=parse_date(job.get("published_at")),
        )
        for job in data["offers"]
    ]


async def smartrecruiters(http, slug, name) -> list[JobPost]:
    url = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings"
    posts, offset, total = [], 0, 1
    while offset < total:
        data = (await fetch(http, f"{url}?limit=100&offset={offset}")).json()
        total = data["totalFound"]
        offset += 100
        for job in data["content"]:
            place = job.get("location") or {}
            posts.append(
                JobPost(
                    source=f"smartrecruiters:{slug}",
                    external_id=job["id"],
                    company_name=name,
                    title=job["name"],
                    url=f"https://jobs.smartrecruiters.com/{slug}/{job['id']}",
                    department=(job.get("department") or {}).get("label") or "",
                    location=join(*(part.strip() for part in (place.get("fullLocation") or place.get("country") or "").split(","))),
                    remote=bool(place.get("remote")),
                    posted_at=parse_date(job.get("releasedDate")),
                    detail_url=f"{url}/{job['id']}",
                )
            )
    return posts


async def add_details(http, post: JobPost):
    sections = (await fetch(http, post.detail_url)).json()["jobAd"]["sections"]
    parts = (sections.get(key) or {} for key in ("jobDescription", "qualifications", "additionalInformation"))
    post.raw_description = "".join(f"<h3>{part.get('title') or ''}</h3>{part['text']}" for part in parts if part.get("text"))


async def remotive(http) -> list[JobPost]:
    data = (await fetch(http, "https://remotive.com/api/remote-jobs?category=software-dev")).json()
    return [
        JobPost(
            source="remotive",
            external_id=str(job["id"]),
            company_name=job["company_name"],
            title=job["title"],
            url=job["url"],
            department=job.get("category") or "",
            location=job.get("candidate_required_location") or "",
            remote=True,
            raw_description=job.get("description") or "",
            salary=job.get("salary") or "",
            posted_at=parse_date(job.get("publication_date")),
        )
        for job in data["jobs"]
    ]


async def remoteok(http) -> list[JobPost]:
    data = (await fetch(http, "https://remoteok.com/api")).json()
    return [
        JobPost(
            source="remoteok",
            external_id=str(job["id"]),
            company_name=job.get("company") or "Unknown",
            title=job["position"],
            url=job["url"],
            location=job.get("location") or "",
            remote=True,
            raw_description=job.get("description") or "",
            salary=f"USD {job['salary_min']}-{job['salary_max']}" if job.get("salary_min") and job.get("salary_max") else "",
            posted_at=parse_date(job.get("date")),
        )
        for job in data
        if job.get("id") and job.get("position")
    ]


async def arbeitnow(http) -> list[JobPost]:
    data = (await fetch(http, "https://www.arbeitnow.com/api/job-board-api")).json()
    return [
        JobPost(
            source="arbeitnow",
            external_id=job["slug"],
            company_name=job["company_name"],
            title=job["title"],
            url=job["url"],
            department=join(*(job.get("tags") or [])),
            location=job.get("location") or "",
            remote=bool(job.get("remote")),
            raw_description=job.get("description") or "",
            posted_at=parse_date(job.get("created_at")),
        )
        for job in data["data"]
    ]


async def jobicy(http) -> list[JobPost]:
    data = (await fetch(http, "https://jobicy.com/api/v2/remote-jobs?count=100")).json()
    return [
        JobPost(
            source="jobicy",
            external_id=str(job["id"]),
            company_name=job["companyName"],
            title=html.unescape(job["jobTitle"]),
            url=job["url"],
            department=html.unescape(join(*(job.get("jobIndustry") or []))),
            location=job.get("jobGeo") or "",
            remote=True,
            raw_description=job.get("jobDescription") or "",
            posted_at=parse_date(job.get("pubDate")),
        )
        for job in data["jobs"]
    ]


async def himalayas(http) -> list[JobPost]:
    posts = []
    for offset in range(0, 200, 20):
        data = (await fetch(http, f"https://himalayas.app/jobs/api?limit=20&offset={offset}")).json()
        for job in data["jobs"]:
            posts.append(
                JobPost(
                    source="himalayas",
                    external_id=job["guid"],
                    company_name=job["companyName"],
                    title=job["title"],
                    url=job["guid"],
                    department=join(*(job.get("parentCategories") or [])),
                    location=join(*(job.get("locationRestrictions") or [])),
                    remote=True,
                    raw_description=job.get("description") or "",
                    salary=f"{job.get('currency') or ''} {job['minSalary']}-{job['maxSalary']}".strip()
                    if job.get("minSalary") and job.get("maxSalary")
                    else "",
                    posted_at=parse_date(job.get("pubDate")),
                )
            )
    return posts


async def weworkremotely(http) -> list[JobPost]:
    posts = {}
    for category in ("back-end", "full-stack", "front-end"):
        url = f"https://weworkremotely.com/categories/remote-{category}-programming-jobs.rss"
        for item in ET.fromstring((await fetch(http, url)).content).iter("item"):
            company, _, title = item.findtext("title", "").partition(":")
            link = item.findtext("link", "")
            posts[link] = JobPost(
                source="weworkremotely",
                external_id=link,
                company_name=company.strip(),
                title=title.strip() or company.strip(),
                url=link,
                department=item.findtext("category", ""),
                location=(FLAG.sub("", item.findtext("country") or "") or item.findtext("region", "")).strip(),
                remote=True,
                raw_description=item.findtext("description", ""),
                posted_at=parse_date(item.findtext("pubDate")),
            )
    return list(posts.values())


ATS = {
    "greenhouse": greenhouse,
    "lever": lever,
    "ashby": ashby,
    "smartrecruiters": smartrecruiters,
    "workable": workable,
    "recruitee": recruitee,
}

FEEDS = {
    "remotive": remotive,
    "remoteok": remoteok,
    "arbeitnow": arbeitnow,
    "jobicy": jobicy,
    "himalayas": himalayas,
    "weworkremotely": weworkremotely,
}
