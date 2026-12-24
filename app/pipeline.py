import asyncio
import sys
from concurrent.futures import ThreadPoolExecutor

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from app import companies, db, ingest
from app.config import ROOT
from app.cv_docx import file_name, render
from app.llm import LLMError
from app.ranking import rank
from app.requirements import load_requirements
from app.resume import active_resume
from app.tailor import read_resume, tailor


INTERRUPTED = "Stopped before it finished"


def close_stopped_runs(app_restarted: bool = False):
    db.execute(
        """update runs set status = 'failed', error = %s, finished_at = now()
           where status = 'running' and (started_at < now() - interval '1 hour' or %s and trigger <> 'daily')""",
        (INTERRUPTED, app_restarted),
    )


def start_run(trigger: str) -> int:
    close_stopped_runs()
    try:
        return db.row("insert into runs (trigger) values (%s) returning id", (trigger,))["id"]
    except UniqueViolation:
        raise RuntimeError("A run is already in progress.") from None


def set_stage(run_id: int, stage: str):
    db.execute("update runs set stage = %s where id = %s", (stage, run_id))


def finish_run(run_id: int, status: str, stats: dict, error: str | None = None):
    db.execute(
        "update runs set status = %s, stage = 'finished', stats = %s, error = %s, finished_at = now() where id = %s",
        (status, Jsonb(stats), error, run_id),
    )


def save_matches(run_id: int, resume_id: int, result: dict):
    with db.connection() as conn:
        for place, job in enumerate(result["top"], 1):
            analysis = {key: job[key] for key in ("matched_skills", "missing_skills", "similarity")} | {"years": result["years"]}
            conn.execute(
                """insert into matches (run_id, resume_id, job_id, rank, score, components, analysis)
                   values (%s, %s, %s, %s, %s, %s, %s) on conflict (resume_id, job_id) do nothing""",
                (run_id, resume_id, job["id"], place, job["score"], Jsonb(job["parts"]), Jsonb(analysis)),
            )


def write_cvs(resume: dict, match_id: int | None = None) -> dict:
    pending = db.rows(
        """select m.id, m.analysis, j.title, j.company_name, j.description from matches m join jobs j on j.id = m.job_id
           where m.resume_id = %(resume)s and case when %(match)s::bigint is null
               then m.cv is null and m.created_at > now() - interval '7 days' else m.id = %(match)s end
           order by m.id""",
        {"resume": resume["id"], "match": match_id},
    )
    if not pending:
        return {"written": 0, "failed": 0}
    try:
        if "copy" not in resume["profile"]:
            resume["profile"]["copy"] = read_resume(resume)
            db.execute("update resumes set profile = %s where id = %s", (Jsonb(resume["profile"]), resume["id"]))
    except LLMError as error:
        db.execute("update matches set cv_error = %s where id = any(%s)", (str(error), [job["id"] for job in pending]))
        return {"written": 0, "failed": len(pending)}

    def write(job):
        try:
            cv = tailor(resume, resume["profile"]["copy"]["data"], job, job["analysis"]["years"])
            db.execute("update matches set cv = %s, cv_error = null where id = %s", (Jsonb(cv), job["id"]))
            return True
        except LLMError as error:
            db.execute("update matches set cv_error = %s where id = %s", (str(error), job["id"]))
            return False

    with ThreadPoolExecutor(3) as workers:
        written = sum(workers.map(write, pending))
    return {"written": written, "failed": len(pending) - written}


def execute(run_id: int, pull: bool = True):
    stats = {}
    try:
        resume, wanted = active_resume(), load_requirements()
        if not resume or not wanted:
            raise RuntimeError("Save a resume and requirements first.")
        if pull:
            set_stage(run_id, "pulling jobs")
            companies.load_seed()
            stats["pull"] = asyncio.run(ingest.pull())
        set_stage(run_id, "ranking jobs")
        result = rank(resume, wanted)
        stats |= {"checked": result["checked"], "above_minimum": result["above_minimum"], "matched": len(result["top"])}
        save_matches(run_id, resume["id"], result)
        set_stage(run_id, "writing CVs")
        stats["cvs"] = write_cvs(resume)
    except BaseException as error:
        finish_run(run_id, "failed", stats, (str(error) or type(error).__name__)[:500])
        raise
    finish_run(run_id, "done", stats)


if __name__ == "__main__":
    daily = "--daily" in sys.argv
    try:
        db.open_pool()
        run_id = start_run("daily" if daily else "manual")
        execute(run_id, pull=daily or "--pull" in sys.argv)
    except RuntimeError as error:
        sys.exit(str(error))
    except Exception as error:
        if not daily:
            raise
        sys.exit(f"The run failed: {type(error).__name__}. The reason is on the Schedule page, or the database could not be reached.")
    stats = db.row("select stats from runs where id = %s", (run_id,))["stats"]
    print(f"Run {run_id}: {stats}\n")
    if daily:
        db.close_pool()
        sys.exit(f"CVs that could not be written: {stats['cvs']['failed']}. The reason is on the Matches page." if stats["cvs"]["failed"] else None)
    folder = ROOT / "output"
    folder.mkdir(exist_ok=True)
    resume = active_resume()
    warnings = resume["profile"].get("copy", {})
    for label, key in (("Left out of the CV, not found word for word in your resume", "removed"), ("Lines of your resume missing from the CV", "missed")):
        if warnings.get(key):
            print(f"{label}: {warnings[key]}\n")
    for match in db.rows(
        """select m.*, j.title, j.company_name, j.url from matches m join jobs j on j.id = m.job_id
           where m.resume_id = %s and m.created_at > now() - interval '7 days' order by m.run_id desc, m.rank limit 20""",
        (resume["id"],),
    ):
        print(f"{match['rank']}. {match['score']}  {match['title']} at {match['company_name']}\n   {match['url']}")
        if match["cv"]:
            path = folder / file_name(match["rank"], match["company_name"], match["title"])
            path.write_bytes(render(match["cv"], resume["contact"]))
            used = sum(change["used"] for change in match["cv"]["changes"])
            print(f"   CV: {path.relative_to(ROOT)} ({used} lines reworded, {len(match['cv']['changes']) - used} rejected)")
            for change in match["cv"]["changes"]:
                if not change["used"]:
                    print(f"   rejected: {change['after'][:90]} [{change['reason']}]")
        else:
            print(f"   No CV: {match['cv_error']}")
        print()
    db.close_pool()
