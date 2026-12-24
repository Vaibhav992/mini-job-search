import re
import sys
from pathlib import Path

from app import db
from app.embeddings import embed, embed_jobs
from app.requirements import Requirements, load_requirements, save_requirements
from app.resume import active_resume
from app.text import compact, normalize

WEIGHTS = {"skills": 35, "role": 25, "experience": 20, "meaning": 20}
SHORTLIST = 300
SIMILARITY_RANGE = (0.5, 0.8)

INDIA = (
    "india|bengaluru|bangalore|hyderabad|pune|gurugram|gurgaon|noida|mumbai|chennai|delhi|kolkata|ahmedabad|jaipur|kochi|indore|coimbatore|chandigarh"
).split("|")
SAME_CITY = {"bengaluru": "bangalore", "bangalore": "bengaluru", "gurugram": "gurgaon", "gurgaon": "gurugram", "delhi": "ncr"}
ANYWHERE = r"^\W*((fully|100%)?\W*remote)?\W*$|\manywhere\M(?! in (?!the world))|\m(worldwide|global|globally)\M"
ABROAD = r"\m(US|USA|U\.S|United States|Canada|UK|United Kingdom|Europe|European Union|EU|EMEA|Latin America|LATAM|North America|Eastern|Central [Tt]ime|Pacific|EST|PST|CET)\M"
ABROAD_ONLY = (
    r"([Mm]ust (be|reside|live|have)|[Rr]eside|[Aa]uthori[sz]ed|[Ee]ligible|[Cc]andidates|[Aa]pplicants|[Oo]nly|[Hh]iring in|[Hh]eadquarters: Remote)[^.\n]{0,60}"
    + ABROAD + r"|" + ABROAD + r"[^\n]{0,3} ?([Cc]itizen|[Oo]nly|[Rr]esident|[Bb]ased (candidates|applicants))"
)

SAME_WORDS = {
    "developer": "engineer", "programmer": "engineer", "dev": "engineer", "engineering": "engineer", "sde": "software engineer",
    "swe": "software engineer", "back end": "backend", "front end": "frontend", "full stack": "fullstack", "ml": "machine learning",
}
COMMON_WORDS = {"engineer", "software", "specialist", "analyst", "consultant"}
IGNORED_WORDS = {"senior", "sr", "junior", "jr", "lead", "staff", "principal", "intern", "and", "of", "the", "i", "ii", "iii"}


def any_word(words) -> str:
    return r"\m(" + "|".join(re.escape(word) for word in words) + r")\M"


def location_patterns(wanted: list[str]) -> tuple[str, str] | None:
    if not wanted:
        return None
    places, regions = [], []
    for place in (value.lower() for value in wanted):
        places += INDIA if place == "india" else [place, *([SAME_CITY[place]] if place in SAME_CITY else [])]
        regions += ["india", "apac", "asia"] if place in INDIA else [place]
    return any_word(places), any_word(places + regions)


def find_candidates(resume_id: int, wanted: Requirements) -> list[dict]:
    where = [
        "j.closed_at is null",
        "coalesce(j.posted_at, j.first_seen_at) > now() - make_interval(days => %(days)s)",
        "not exists (select 1 from matches m join jobs seen on seen.id = m.job_id where m.resume_id = %(resume)s and seen.fingerprint = j.fingerprint)",
        """(j.company_id is not null or not exists (
               select 1 from companies c where c.active
               and regexp_replace(lower(c.name), '[^a-z0-9]', '', 'g') = regexp_replace(lower(j.company_name), '[^a-z0-9]', '', 'g')))""",
    ]
    params = {"days": wanted.max_age_days, "resume": resume_id}
    places = location_patterns(wanted.locations)
    if places:
        where.append(
            """(j.location ~* %(place)s or j.remote and (j.location ~* %(region)s or j.location ~* %(anywhere)s
                and (j.description !~ %(abroad)s or j.description ~* %(place)s)))"""
        )
        params |= {"place": places[0], "region": places[1], "anywhere": ANYWHERE, "abroad": ABROAD_ONLY}
    if wanted.work_mode != "any":
        where.append("j.remote" if wanted.work_mode == "remote_only" else "not j.remote")
    if wanted.must_have_skills:
        where.append("j.skills @> %(must)s::text[]")
        params["must"] = wanted.must_have_skills
    if wanted.exclude_companies:
        where.append("regexp_replace(lower(j.company_name), '[^a-z0-9]', '', 'g') <> all(%(companies)s)")
        params["companies"] = [compact(name) for name in wanted.exclude_companies]
    if wanted.exclude_words:
        where.append("j.title !~* %(words)s")
        params["words"] = any_word(wanted.exclude_words)
    return db.rows(
        f"""select distinct on (j.fingerprint) j.id, j.title, j.company_name, j.location, j.remote, j.url, j.source, j.salary,
                   j.skills, j.min_years, j.max_years, coalesce(j.posted_at, j.first_seen_at) as posted
            from jobs j where {' and '.join(where)}
            order by j.fingerprint, j.company_id nulls last, posted desc""",
        params,
    )


def skill_score(job_skills: list[str], mine: set[str]) -> float:
    matched = len(mine.intersection(job_skills))
    return min(1.0, matched / min(max(len(job_skills), 4), 10))


def title_words(value: str) -> set[str]:
    text = f" {normalize(value)} "
    for word, same in SAME_WORDS.items():
        text = text.replace(f" {word} ", f" {same} ")
    return set(text.split()) - IGNORED_WORDS


def role_score(title: str, roles: list[str]) -> float:
    found = title_words(title)
    best = 0.0
    for role in roles:
        weights = {word: 1 if word in COMMON_WORDS else 2 for word in title_words(role)}
        if weights:
            best = max(best, sum(weight for word, weight in weights.items() if word in found) / sum(weights.values()))
    return best


def experience_score(low: int | None, high: int | None, years: float | None) -> float:
    if low is None or years is None:
        return 0.7
    if years < low:
        return max(0.0, 1 - (low - years) / 3)
    limit = high if high is not None else low + 5
    return 1.0 if years <= limit + 1 else max(0.2, 1 - (years - limit - 1) / 4)


def meaning_score(similarity: float) -> float:
    low, high = SIMILARITY_RANGE
    return min(1.0, max(0.0, (similarity - low) / (high - low)))


def total(parts: dict[str, float]) -> float:
    return round(100 * sum(WEIGHTS[name] * value for name, value in parts.items()) / sum(WEIGHTS[name] for name in parts), 1)


def resume_text(profile: dict, wanted: Requirements) -> str:
    sections = profile["sections"]
    story = " ".join(sections.get(name, "") for name in ("summary", "experience", "projects")) or sections.get("header", "")
    return f"{', '.join(wanted.roles)}. {', '.join(profile['skills'])}. {story[:1500]}"


def rank(resume: dict, wanted: Requirements) -> dict:
    profile = resume["profile"]
    mine = set(profile["skills"])
    years = wanted.years_experience if wanted.years_experience is not None else profile["years"]
    jobs = find_candidates(resume["id"], wanted)
    for job in jobs:
        job["parts"] = {
            "skills": skill_score(job["skills"], mine),
            "role": role_score(job["title"], wanted.roles),
            "experience": experience_score(job["min_years"], job["max_years"], years),
        }
    reachable = [job for job in jobs if job["parts"]["experience"] > 0]
    shortlist = sorted(reachable, key=lambda job: total(job["parts"]), reverse=True)[:SHORTLIST]
    ids = [job["id"] for job in shortlist]
    embed_jobs(ids)
    query = embed([resume_text(profile, wanted)])[0]
    similar = {r["id"]: r["similarity"] for r in db.rows("select id, 1 - (embedding <=> %s) as similarity from jobs where id = any(%s)", (query, ids))}
    for job in shortlist:
        job["similarity"] = similar[job["id"]]
        job["parts"]["meaning"] = meaning_score(similar[job["id"]])
        job["score"] = total(job["parts"])
        job["matched_skills"] = sorted(mine.intersection(job["skills"]))
        job["missing_skills"] = sorted(set(job["skills"]) - mine)
    good = [job for job in shortlist if job["score"] >= wanted.min_score]
    good.sort(key=lambda job: (job["score"], job["posted"]), reverse=True)
    return {"checked": len(jobs), "above_minimum": len(good), "years": years, "top": good[: wanted.top_n]}


if __name__ == "__main__":
    db.open_pool()
    if len(sys.argv) > 1:
        save_requirements(Requirements.model_validate_json(Path(sys.argv[1]).read_text(encoding="utf-8")))
    resume, wanted = active_resume(), load_requirements()
    if not resume or not wanted:
        sys.exit("Save a resume first (python -m app.resume my_resume.pdf) and pass a requirements file.")
    result = rank(resume, wanted)
    print(f"{result['checked']} jobs fit your filters, {result['above_minimum']} scored {wanted.min_score} or more\n")
    for place, job in enumerate(result["top"], 1):
        parts = ", ".join(f"{name} {round(WEIGHTS[name] * value)}/{WEIGHTS[name]}" for name, value in job["parts"].items())
        print(f"{place}. {job['score']}  {job['title']} at {job['company_name']} ({job['location'] or 'Remote'})")
        print(f"   {parts}")
        print(f"   have: {', '.join(job['matched_skills']) or '-'}  |  missing: {', '.join(job['missing_skills']) or '-'}")
        print(f"   {job['url']}\n")
    db.close_pool()
