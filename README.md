# Daily Job Matcher

Every morning this app pulls fresh openings from company careers pages and public job boards, ranks them against my resume, and writes a tailored CV for the top 5. It runs on my own computer in Docker. The data lives in Neon Postgres.

The reasons behind the choices are in [APPROACH.md](APPROACH.md). [LEARNING.md](LEARNING.md) explains how each part works, phase by phase, in Hindi and English.

## What it does

1. **Pulls jobs** from 191 company careers boards (Greenhouse, Ashby, Lever, SmartRecruiters, Recruitee) and 6 public feeds (Remotive, Remote OK, Arbeitnow, Jobicy, Himalayas, We Work Remotely).
2. **Grows its own company dataset.** When a feed mentions a company I don't have yet, the app looks for that company's careers board, checks the name on it, and adds it.
3. **Filters and scores** each job from 0 to 100 against my resume and my requirements, and shows where the points came from.
4. **Writes a CV** for the top 5 with DeepSeek or OpenRouter. Code then checks every changed line against the resume and throws out anything the resume doesn't say.
5. **Runs on a schedule I set** in the UI. If the computer was off at that time, the run starts when the app comes back up that day.

## Run it

You need Docker Desktop, a [Neon](https://neon.com) database, and an API key from [DeepSeek](https://platform.deepseek.com) or [OpenRouter](https://openrouter.ai).

Create the settings file and fill it in:

```powershell
Copy-Item .env.example .env; notepad .env
```

| Setting | Value |
|---|---|
| `DATABASE_URL` | Neon connection string, the pooled one |
| `LLM_PROVIDER` | `deepseek` or `openrouter` |
| `DEEPSEEK_API_KEY` or `OPENROUTER_API_KEY` | The key for that provider |
| `LLM_MODEL` | Optional. Leave it empty for the default model |

Start it:

```powershell
docker compose up -d --build
```

Open http://localhost:8501 and then:

1. **My profile:** upload the resume, check what was read from it, and save your requirements.
2. **Matches:** press "Run now". The first run takes a few minutes because every job is new.
3. **Schedule:** set the time and days, and turn it on.

The API docs are at http://localhost:8010/docs.

Stop it:

```powershell
docker compose down
```

The containers start again with Docker Desktop, so the schedule keeps working after a restart as long as Docker Desktop opens at login.

### Without Docker

Python 3.12. The UI starts the API by itself:

```powershell
py -3.12 -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt
```

```powershell
.\.venv\Scripts\python -m streamlit run ui.py --server.address 127.0.0.1
```

## Put it on Streamlit Community Cloud

The cloud runs one command, so the UI starts the API inside the same app. The API is reachable only from there.

1. Push this folder to a **private** GitHub repository. An app from a private repository is private by default, and it has to stay that way because the app has no login of its own.
2. On [share.streamlit.io](https://share.streamlit.io) choose "Create app", pick the repository, and set the main file to `ui.py`.
3. Open "Advanced settings", choose Python 3.12, and paste this under "Secrets" with your own values:

```toml
DATABASE_URL = "postgresql://..."
LLM_PROVIDER = "deepseek"
DEEPSEEK_API_KEY = "..."
```

For OpenRouter, set `LLM_PROVIDER = "openrouter"` and use `OPENROUTER_API_KEY`.

4. Press "Deploy". Other people can be let in by email from the Share menu.

Good to know:

- An app with no visitors for 12 hours goes to sleep, and the schedule sleeps with it. The missed run starts when the app is opened again that day.
- After changing a secret or pushing new code, use "Reboot app" in the app menu.
- Run it in one place at a time. The cloud app and Docker share the database, and starting one marks a run of the other as stopped.

## How it fits together

```
careers boards + job feeds
          |
          v
      ingest  ------>  Neon Postgres + pgvector  <------  resume, requirements
                              |
                              v
                    filter -> score -> top 5
                              |
                              v
                LLM rewrites lines -> code checks facts
                              |
                              v
           FastAPI (routes, schedule)  <------  Streamlit UI
                              |
                              v
                          Word CV
```

| Path | What is in it |
|---|---|
| `app/sources.py` | One reader per job platform |
| `app/companies.py` | Finding and verifying company boards |
| `app/ingest.py` | Saving new, changed and removed jobs |
| `app/resume.py`, `app/experience.py`, `app/skills.py` | Reading the resume and the job text |
| `app/ranking.py` | Filters and score |
| `app/llm.py`, `app/tailor.py`, `app/cv_docx.py` | Writing, checking and rendering the CV |
| `app/pipeline.py`, `app/schedule.py` | The daily run and its schedule |
| `app/main.py`, `ui.py` | API and UI |
| `data/companies.csv` | The company dataset |
| `data/candidates.txt` | Company names to check when rebuilding the dataset |

## Add companies

The quickest way is the Companies page: type a name or paste a careers page link.

To rebuild the whole dataset, add names to `data/candidates.txt` and run:

```powershell
.\.venv\Scripts\python scripts\build_companies.py
```

## Privacy

- The name, email, phone number and links are removed before any text goes to the LLM. They are put back when the app makes the Word file.
- The rest of the resume (jobs, projects, education) does go to the LLM provider.
- There is no login. In Docker both ports are open to this computer only. On Streamlit Cloud the app has to be private, because anyone who can open it sees the resume and the phone number.

## Limits

- LinkedIn, Naukri and Indeed are not included. They have no public jobs API and their terms don't allow scraping.
- A company is covered only if its careers page runs on one of the supported platforms.
- The resume has to be a PDF or DOCX with real text. A scanned page won't work.
- The fact check catches new numbers, skills, names and claims. It can miss a small change in tone, so read each CV before sending it.
