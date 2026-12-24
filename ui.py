import re
import socket
from datetime import datetime, time
from threading import Thread
from time import sleep
from zoneinfo import ZoneInfo, available_timezones

import httpx
import streamlit as st

from app.config import settings

WORK_MODES = {"any": "Any", "remote_only": "Remote only", "no_remote": "Office or hybrid only"}
DAYS = {"mon": "Mon", "tue": "Tue", "wed": "Wed", "thu": "Thu", "fri": "Fri", "sat": "Sat", "sun": "Sun"}
PARTS = {"skills": "Skills", "role": "Job title", "experience": "Experience", "meaning": "Text similarity"}
SOURCES = {
    "greenhouse": "Greenhouse",
    "lever": "Lever",
    "ashby": "Ashby",
    "smartrecruiters": "SmartRecruiters",
    "workable": "Workable",
    "recruitee": "Recruitee",
    "remotive": "Remotive",
    "remoteok": "Remote OK",
    "arbeitnow": "Arbeitnow",
    "jobicy": "Jobicy",
    "himalayas": "Himalayas",
    "weworkremotely": "We Work Remotely",
}
WORD_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class ApiError(Exception):
    pass


def start_api() -> str:
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is missing. Add it to .env, or to Secrets in the app settings on Streamlit Cloud, and start the app again.")
    import uvicorn

    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config("app.main:app", host="127.0.0.1", port=port, access_log=False))
    thread = Thread(target=server.run, name="api", daemon=True)
    thread.start()
    while thread.is_alive() and not server.started:
        sleep(0.1)
    if not server.started:
        raise RuntimeError("The app could not start. Most often DATABASE_URL is wrong or the database is not reachable. The exact reason is in the logs.")
    return f"http://127.0.0.1:{port}"


@st.cache_resource(show_spinner="Starting the app. This can take a minute.")
def http() -> httpx.Client:
    return httpx.Client(base_url=settings.api_url or start_api(), timeout=httpx.Timeout(600, connect=5))


def call(method: str, path: str, **options):
    try:
        response = http().request(method, path, **options)
    except RuntimeError as error:
        st.error(str(error))
        st.stop()
    except httpx.TransportError:
        st.error("The app's API is not answering. Start the app again. With Docker: docker compose up -d")
        st.stop()
    if response.is_success:
        return response.json()
    try:
        detail = response.json()["detail"]
    except (ValueError, KeyError):
        detail = f"The API failed with error {response.status_code}. The reason is in its terminal."
    if isinstance(detail, list):
        detail = " ".join(f"{str(item['loc'][-1]).replace('_', ' ').capitalize()}: {item['msg'].removeprefix('Value error, ')}." for item in detail)
    raise ApiError(detail)


def rerun_with(notice: str):
    st.session_state["notice"] = notice
    st.rerun()


def show_notice():
    if "notice" in st.session_state:
        st.success(st.session_state.pop("notice"))


def plain(text: str) -> str:
    return re.sub(r"([!-/:-@\[-`{-~])", r"\\\1", " ".join(text.split()))


def moment(value: str, zone: str) -> str:
    at = datetime.fromisoformat(value).astimezone(ZoneInfo(zone))
    return f"{at:%a} {at.day} {at:%b}, {at:%H:%M}"


def source_name(source: str) -> str:
    key = source.split(":")[0]
    return SOURCES.get(key, key)


@st.fragment(run_every=3)
def run_progress(run_id: int, zone: str):
    run = call("GET", f"/runs/{run_id}")
    if run["status"] != "running":
        st.rerun()
    st.info(f"Working now: {run['stage'] or 'starting'}. Started {moment(run['started_at'], zone)}. A full run takes a few minutes.", icon=":material/hourglass_top:")


def run_summary(run: dict, zone: str):
    when = moment(run["started_at"], zone)
    if run["status"] == "failed":
        st.error(f"The run on {when} failed: {plain(run['error'] or 'unknown reason')}")
        return
    stats = run["stats"]
    st.caption(f"Last run {when}: {stats['checked']:,} jobs fit your filters, {stats['above_minimum']:,} reached your minimum score, {stats['matched']} new matches.")


def change_list(changes: list[dict]):
    used = [change for change in changes if change["used"]]
    rejected = [change for change in changes if not change["used"]]
    with st.expander(f"What changed in this CV (reworded: {len(used)}, rejected: {len(rejected)})"):
        for change in used:
            st.markdown(f"**Your line:** {plain(change['before'])}  \n**In the CV:** {plain(change['after'])}")
        if rejected:
            st.markdown("**Rejected.** These are not in the CV.")
        for change in rejected:
            st.markdown(f"- {plain(change['after'])}  \n  Reason: {plain(change['reason'])}")


def match_card(match: dict, zone: str):
    api = http()
    with st.container(border=True):
        details, score = st.columns([5, 1])
        details.markdown(f"#### {plain(match['title'])}")
        facts = [match["company_name"], match["location"], match["salary"], f"posted {moment(match['posted_at'], zone)[4:-7]}" if match["posted_at"] else ""]
        details.markdown(" · ".join(plain(fact) for fact in facts if fact))
        score.markdown(f"#### {match['score']:.0f}/100")
        st.caption(" · ".join(f"{label} {match['parts'][key]['points']}/{match['parts'][key]['out_of']}" for key, label in PARTS.items()))
        if match["matched_skills"]:
            st.markdown(f"**You have:** {plain(', '.join(match['matched_skills']))}")
        if match["missing_skills"]:
            st.markdown(f"**Not in your resume:** {plain(', '.join(match['missing_skills']))}")
        if match["closed_at"]:
            st.warning("This job is no longer listed by the company.")
        if match["cv_error"]:
            st.warning(f"The CV could not be written: {plain(match['cv_error'])}")
        with st.container(horizontal=True):
            if match["url"].startswith(("https://", "http://")):
                st.link_button(f"Open job on {source_name(match['source'])}", match["url"], icon=":material/open_in_new:")
            if match["has_cv"]:
                st.download_button(
                    "Download CV",
                    data=lambda: api.get(f"/matches/{match['id']}/cv").raise_for_status().content,
                    file_name=match["cv_file"],
                    mime=WORD_TYPE,
                    type="primary",
                    icon=":material/download:",
                    key=f"cv-{match['id']}",
                    on_click="ignore",
                )
            rewrite = st.button("Write CV again" if match["has_cv"] else "Write CV", key=f"write-{match['id']}", icon=":material/refresh:")
        if rewrite:
            try:
                with st.spinner("Writing the CV. This can take a minute."):
                    call("POST", f"/matches/{match['id']}/cv")
            except ApiError as error:
                st.error(plain(str(error)))
            else:
                st.rerun()
        if match["changes"]:
            change_list(match["changes"])


def matches_page():
    status, zone = call("GET", "/status"), call("GET", "/schedule")["timezone"]
    last_run = status["last_run"]
    running = bool(last_run) and last_run["status"] == "running"
    ready = status["resume"] and status["requirements"]
    title, action = st.columns([3, 1], vertical_alignment="bottom")
    title.title("Matches")
    if action.button("Run now", type="primary", icon=":material/play_arrow:", disabled=running or not ready, width="stretch"):
        try:
            call("POST", "/runs")
        except ApiError as error:
            st.error(plain(str(error)))
        else:
            st.rerun()
    if not ready:
        missing = " and ".join(name for name, done in (("your resume", status["resume"]), ("your requirements", status["requirements"])) if not done)
        st.info(f"Add {missing} on the My profile page first.")
    if not status["llm"]["key_set"]:
        st.warning(f"No API key for {status['llm']['provider']} yet. Add it to .env, or to Secrets on Streamlit Cloud. Until then jobs are matched, but no CV can be written.")
    if running:
        run_progress(last_run["id"], zone)
    elif last_run:
        run_summary(last_run, zone)
    if status["next_run"]:
        st.caption(f"Next run: {moment(status['next_run'], zone)}")
    elif status["daily_job"]:
        st.caption("The daily job on GitHub runs every morning.")
    else:
        st.caption("The schedule is off. Turn it on from the Schedule page.")

    runs: dict[int, list[dict]] = {}
    for match in call("GET", "/matches"):
        runs.setdefault(match["run_id"], []).append(match)
    if not runs:
        if last_run and last_run["status"] == "done":
            st.info("No job reached your minimum score. Lower the score or add more job titles on the My profile page.")
        return
    chosen = next(iter(runs))
    if len(runs) > 1:
        chosen = st.selectbox("Matches from", runs, format_func=lambda run_id: f"{moment(runs[run_id][0]['created_at'], zone)} ({len(runs[run_id])} jobs)")
    if last_run and last_run["status"] == "done" and last_run["id"] not in runs:
        st.info("The last run found no new job above your minimum score. Jobs you have already seen are not repeated.")
    for match in runs[chosen]:
        match_card(match, zone)


def resume_section():
    st.subheader("Resume")
    file = st.file_uploader("PDF or Word file, up to 5 MB", type=["pdf", "docx"])
    if st.button("Save resume", type="primary", disabled=file is None):
        try:
            with st.spinner("Reading the resume"):
                call("POST", "/resume", files={"file": (file.name, file.getvalue())})
        except ApiError as error:
            st.error(plain(str(error)))
        else:
            st.success("Resume saved.")
    try:
        resume = call("GET", "/resume")
    except ApiError:
        return
    contact = resume["contact"]
    with st.container(border=True):
        st.markdown(f"**{plain(resume['filename'])}**")
        years = f"{resume['years']:g} years" if resume["years"] is not None else "not found"
        lines = {
            "Name": contact["name"],
            "Email": contact["email"],
            "Phone": contact["phone"],
            "Links": ", ".join(contact["links"]),
            "Experience": years,
            "Skills": ", ".join(resume["skills"]),
        }
        st.markdown("  \n".join(f"{label}: {plain(value or 'not found')}" for label, value in lines.items()))
        st.caption("The top of every CV uses this name, email, phone and links. If something is wrong, correct your resume file and save it again.")
        if resume["missed_lines"]:
            st.warning("These lines of your resume did not make it into the CV. Add them by hand if they matter.")
            st.markdown("\n".join(f"- {plain(line)}" for line in resume["missed_lines"]))


def requirements_section():
    st.subheader("Requirements")
    try:
        saved = call("GET", "/requirements")
    except ApiError:
        saved = {}
    skills = call("GET", "/skills")

    def words(label: str, key: str, note: str):
        values = saved.get(key, [])
        return st.multiselect(label, values, default=values, accept_new_options=True, placeholder="Type and press Enter", help=note)

    with st.form("requirements"):
        wanted = {"roles": words("Job titles", "roles", "For example Backend Engineer. Add every title you would accept.")}
        wanted["locations"] = words("Locations", "locations", "City or country. Leave empty for anywhere.")
        wanted["work_mode"] = st.radio("Work mode", list(WORK_MODES), index=list(WORK_MODES).index(saved.get("work_mode", "any")), format_func=WORK_MODES.get, horizontal=True)
        wanted["must_have_skills"] = st.multiselect("Must have skills", skills, default=saved.get("must_have_skills", []), help="A job without all of these is dropped.")
        left, right = st.columns(2)
        wanted["years_experience"] = left.number_input("Years of experience", 0.0, 50.0, saved.get("years_experience"), 0.5, placeholder="Taken from the resume")
        wanted["max_age_days"] = right.number_input("Oldest job, in days", 1, 365, saved.get("max_age_days", 30))
        wanted["exclude_companies"] = words("Skip these companies", "exclude_companies", "For example your current company.")
        wanted["exclude_words"] = words("Skip titles with these words", "exclude_words", "For example Manager or Intern.")
        wanted["min_score"] = st.slider("Minimum match score", 0, 100, saved.get("min_score", 60))
        wanted["top_n"] = st.slider("Jobs per run", 1, 20, saved.get("top_n", 5), help="A CV is written for each one.")
        submitted = st.form_submit_button("Save requirements", type="primary")
    if submitted and not wanted["roles"]:
        st.error("Add at least one job title.")
    elif submitted:
        try:
            call("PUT", "/requirements", json=wanted)
        except ApiError as error:
            st.error(plain(str(error)))
        else:
            rerun_with("Requirements saved. They apply from the next run.")
    show_notice()


def profile_page():
    st.title("My profile")
    resume_section()
    requirements_section()


def save_company_edits(key: str, ids: list[int]):
    edits = st.session_state[key]["edited_rows"]
    st.session_state["companies_version"] = st.session_state.get("companies_version", 0) + 1
    for place, change in edits.items():
        call("PATCH", f"/companies/{ids[int(place)]}", json={"active": change["active"]})


def companies_page():
    st.title("Companies")
    with st.form("add", clear_on_submit=True):
        query = st.text_input("Add a company", placeholder="Company name, or the link of its careers page")
        submitted = st.form_submit_button("Find and add")
    if submitted and query.strip():
        try:
            with st.spinner("Looking for its job board"):
                added = call("POST", "/companies", json={"query": query.strip()})
            st.success(f"{plain(added['name'])} added from {source_name(added['ats'])}. Its jobs come with the next run.")
        except ApiError as error:
            st.error(plain(str(error)))
    companies = call("GET", "/companies")
    search = st.text_input("Search", placeholder="Company, skill or city").strip().lower()
    shown = [company for company in companies if search in " ".join([company["name"], *company["top_skills"], *company["top_locations"]]).lower()]
    st.caption(f"{sum(company['active'] for company in companies)} of {len(companies)} companies are on. Untick a company to stop pulling its jobs.")
    key = f"companies-{search}-{st.session_state.get('companies_version', 0)}"
    st.data_editor(
        [company | {"board": source_name(company["ats"])} for company in shown],
        key=key,
        on_change=save_company_edits,
        args=(key, [company["id"] for company in shown]),
        height=560,
        hide_index=True,
        column_order=["active", "name", "open_jobs", "new_jobs_7d", "remote_jobs", "top_skills", "top_locations", "board", "careers_url", "last_error"],
        disabled=["name", "open_jobs", "new_jobs_7d", "remote_jobs", "top_skills", "top_locations", "board", "careers_url", "last_error"],
        column_config={
            "active": st.column_config.CheckboxColumn("On", width="small"),
            "name": st.column_config.TextColumn("Company", pinned=True),
            "open_jobs": "Open jobs",
            "new_jobs_7d": "New in 7 days",
            "remote_jobs": "Remote",
            "top_skills": st.column_config.ListColumn("Top skills"),
            "top_locations": st.column_config.ListColumn("Top locations"),
            "board": "Job board",
            "careers_url": st.column_config.LinkColumn("Careers page", display_text="Open"),
            "last_error": "Last problem",
        },
    )


def schedule_page():
    st.title("Schedule")
    saved = call("GET", "/schedule")
    if call("GET", "/status")["daily_job"]:
        st.info("The daily job on GitHub already runs every morning. Keep this schedule off, or you get two runs a day.")
    zones = sorted(available_timezones())
    with st.form("schedule"):
        enabled = st.toggle("Run on its own", saved["enabled"])
        left, right = st.columns(2)
        at = left.time_input("Time", time.fromisoformat(saved["time"]), step=300)
        zone = right.selectbox("Timezone", zones, zones.index(saved["timezone"]))
        days = st.pills("Days", list(DAYS), selection_mode="multi", default=saved["days"], format_func=DAYS.get)
        submitted = st.form_submit_button("Save schedule", type="primary")
    if submitted and not days:
        st.error("Pick at least one day, or turn the schedule off.")
    elif submitted:
        call("PUT", "/schedule", json={"enabled": enabled, "time": f"{at:%H:%M}", "days": days, "timezone": zone})
        rerun_with("Schedule saved.")
    show_notice()
    st.markdown(f"**Next run:** {moment(saved['next_run'], saved['timezone'])}" if saved["next_run"] else "**Next run:** none, the schedule is off.")
    st.caption("The API has to be running at that time. If it was off, that day's run starts as soon as you open it.")
    st.subheader("Past runs")
    runs = call("GET", "/runs")
    if not runs:
        st.caption("No run yet.")
        return

    def line(run: dict) -> dict:
        stats, pulled = run["stats"], run["stats"].get("pull", {})
        seconds = (datetime.fromisoformat(run["finished_at"]) - datetime.fromisoformat(run["started_at"])).seconds if run["finished_at"] else None
        problems = [run["error"] or "", f"No answer from: {', '.join(pulled['failed'])}" if pulled.get("failed") else ""]
        return {
            "Started": moment(run["started_at"], saved["timezone"]),
            "Started by": {"schedule": "Schedule", "daily": "GitHub"}.get(run["trigger"], "You"),
            "Result": {"done": "Done", "failed": "Failed", "running": "Running"}[run["status"]],
            "New jobs": pulled.get("new"),
            "Matches": stats.get("matched"),
            "CVs": stats.get("cvs", {}).get("written"),
            "Took": f"{seconds // 60} min {seconds % 60} s" if seconds is not None else "",
            "Problem": ". ".join(filter(None, problems)),
        }

    st.dataframe([line(run) for run in runs], hide_index=True)


st.set_page_config(page_title="Daily Job Matcher", page_icon=":material/work:")
st.navigation(
    [
        st.Page(matches_page, title="Matches", icon=":material/work:", default=True),
        st.Page(profile_page, title="My profile", icon=":material/person:", url_path="profile"),
        st.Page(companies_page, title="Companies", icon=":material/apartment:", url_path="companies"),
        st.Page(schedule_page, title="Schedule", icon=":material/schedule:", url_path="schedule"),
    ],
    position="top",
).run()
