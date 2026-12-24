import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from threading import Thread
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import companies, db
from app.config import settings
from app.cv_docx import file_name, render
from app.pipeline import close_stopped_runs, execute, start_run, write_cvs
from app.ranking import WEIGHTS
from app.requirements import Requirements, load_requirements, save_requirements
from app.resume import MAX_FILE_BYTES, active_resume, save_resume
from app.schedule import Clock, Schedule
from app.skills import ALIASES
from app.sources import client

log = logging.getLogger("uvicorn.error")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "api"}
WORD_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MATCHES = """select m.id, m.run_id, m.resume_id, m.rank, m.score, m.components, m.analysis, m.cv, m.cv_error, m.created_at,
                    j.title, j.company_name, j.location, j.remote, j.url, j.source, j.salary, j.posted_at, j.closed_at
             from matches m join jobs j on j.id = m.job_id"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.open_pool()
    companies.load_seed()
    close_stopped_runs(app_restarted=True)
    app.state.clock = Clock()
    yield
    app.state.clock.stop()
    close_stopped_runs(app_restarted=True)
    db.close_pool()


app = FastAPI(title="Daily Job Matcher", lifespan=lifespan)


@app.middleware("http")
async def local_only(request: Request, call_next):
    origin = request.headers.get("origin")
    if not {request.url.hostname, urlsplit(origin).hostname if origin else "localhost"} <= LOCAL_HOSTS:
        return JSONResponse({"detail": "This API only answers to this computer."}, 403)
    return await call_next(request)


def found(item, name: str):
    if not item:
        raise HTTPException(404, f"{name} not found.")
    return item


def resume_view(resume: dict) -> dict:
    copy = resume["profile"].get("copy", {})
    return {
        "id": resume["id"],
        "filename": resume["filename"],
        "saved_at": resume["created_at"],
        "contact": resume["contact"],
        "skills": resume["profile"]["skills"],
        "years": resume["profile"]["years"],
        "missed_lines": copy.get("missed", []),
    }


def match_view(match: dict) -> dict:
    cv, parts = match.pop("cv"), match.pop("components")
    match["parts"] = {name: {"points": round(WEIGHTS[name] * value), "out_of": WEIGHTS[name]} for name, value in parts.items()}
    match |= match.pop("analysis")
    name = file_name(match["rank"], match["company_name"], match["title"])
    return match | {"has_cv": cv is not None, "cv_file": name, "changes": cv["changes"] if cv else []}


@app.get("/status")
def status(request: Request):
    clock = request.app.state.clock
    close_stopped_runs()
    return {
        "resume": active_resume() is not None,
        "requirements": load_requirements() is not None,
        "llm": {"provider": settings.llm_provider, "model": settings.model, "key_set": bool(settings.llm_key)},
        "next_run": clock.schedule.next_run(datetime.now(timezone.utc)),
        "last_run": db.row("select * from runs order by id desc limit 1"),
        "daily_job": db.row("select exists (select 1 from runs where trigger = 'daily' and started_at > now() - interval '2 days') as active")["active"],
        "open_jobs": db.row("select count(*) as total from jobs where closed_at is null")["total"],
        "companies": db.row("select count(*) as total from companies where active")["total"],
    }


@app.get("/resume")
def get_resume():
    return resume_view(found(active_resume(), "Resume"))


@app.post("/resume")
def upload_resume(file: UploadFile):
    try:
        return resume_view(save_resume(file.filename or "resume", file.file.read(MAX_FILE_BYTES + 1)))
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@app.get("/requirements")
def get_requirements():
    return found(load_requirements(), "Requirements")


@app.put("/requirements")
def put_requirements(requirements: Requirements):
    save_requirements(requirements)
    return requirements


@app.get("/skills")
def list_skills():
    return sorted(set(ALIASES.values()) | {"Go"}, key=str.lower)


@app.get("/schedule")
def get_schedule(request: Request):
    clock = request.app.state.clock
    return clock.schedule.model_dump() | {"next_run": clock.schedule.next_run(datetime.now(timezone.utc))}


@app.put("/schedule")
def put_schedule(schedule: Schedule, request: Request):
    request.app.state.clock.save(schedule)
    return get_schedule(request)


def run_in_background(run_id: int):
    try:
        execute(run_id)
    except Exception:
        log.exception("Run %s failed", run_id)


@app.post("/runs", status_code=202)
def run_now():
    if not active_resume() or not load_requirements():
        raise HTTPException(409, "Save a resume and requirements first.")
    try:
        run_id = start_run("manual")
    except RuntimeError as error:
        raise HTTPException(409, str(error)) from error
    Thread(target=run_in_background, args=(run_id,), daemon=True).start()
    return {"id": run_id}


@app.get("/runs")
def list_runs(limit: int = 20):
    return db.rows("select * from runs order by id desc limit %s", (min(max(limit, 1), 100),))


@app.get("/runs/{run_id}")
def get_run(run_id: int):
    return found(db.row("select * from runs where id = %s", (run_id,)), "Run")


@app.get("/matches")
def list_matches(days: int = 30):
    rows = db.rows(f"{MATCHES} where m.created_at > now() - make_interval(days => %s) order by m.run_id desc, m.rank", (min(max(days, 1), 365),))
    return [match_view(match) for match in rows]


@app.get("/matches/{match_id}/cv")
def download_cv(match_id: int):
    match = found(db.row(f"{MATCHES} where m.id = %s", (match_id,)), "Match")
    cv = found(match["cv"], "CV")
    contact = db.row("select contact from resumes where id = %s", (match["resume_id"],))["contact"]
    name = file_name(match["rank"], match["company_name"], match["title"])
    return Response(render(cv, contact), media_type=WORD_TYPE, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.post("/matches/{match_id}/cv")
def rewrite_cv(match_id: int):
    match = found(db.row("select resume_id from matches where id = %s", (match_id,)), "Match")
    result = write_cvs(db.row("select * from resumes where id = %s", (match["resume_id"],)), match_id)
    if result["failed"]:
        raise HTTPException(502, db.row("select cv_error from matches where id = %s", (match_id,))["cv_error"])
    return match_view(db.row(f"{MATCHES} where m.id = %s", (match_id,)))


class NewCompany(BaseModel):
    query: str = Field(min_length=2, max_length=300)


class CompanyChange(BaseModel):
    active: bool


@app.get("/companies")
def list_companies():
    return db.rows("select * from companies order by lower(name)")


@app.post("/companies")
def add_company(company: NewCompany):
    async def add():
        async with client() as http:
            return await companies.add_company(http, company.query)

    try:
        return asyncio.run(add())
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    except httpx.HTTPError as error:
        raise HTTPException(502, f"Could not open that page ({type(error).__name__}).") from error


@app.patch("/companies/{company_id}")
def change_company(company_id: int, change: CompanyChange):
    return found(db.row("update companies set active = %s where id = %s returning *", (change.active, company_id)), "Company")
