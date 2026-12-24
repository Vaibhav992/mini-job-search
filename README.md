# Daily Job Matcher

Every morning this app pulls fresh openings from company careers pages and public job boards, ranks them against my resume, and writes a tailored CV for the top 5. It runs on my own computer in Docker or on Streamlit Community Cloud. The data lives in Neon Postgres.

## What it does

1. **Pulls jobs** from 191 company careers boards (Greenhouse, Ashby, Lever, SmartRecruiters, Recruitee) and 6 public feeds (Remotive, Remote OK, Arbeitnow, Jobicy, Himalayas, We Work Remotely).
2. **Grows its own company dataset.** When a feed mentions a company I don't have yet, the app looks for that company's careers board, checks the name on it, and adds it.
3. **Filters and scores** each job from 0 to 100 against my resume and my requirements, and shows where the points came from.
4. **Writes a CV** for the top 5 with DeepSeek or OpenRouter. Code then checks every changed line against the resume and throws out anything the resume doesn't say.
5. **Runs on a schedule I set** in the UI. If the computer was off at that time, the run starts when the app comes back up that day.

## Why I built it this way

- **Public careers boards and feeds.** They offer job data openly, and it comes straight from the employer. LinkedIn, Naukri and Indeed don't allow scraping, so I left them out.
- **A score I can explain.** Skills, job title and experience follow plain rules and make up 80 of the 100 points. Text similarity adds the other 20, because it can't tell that a job wants 8 years and I have 2.
- **The LLM only rewords.** Each new line is compared with the resume line it came from. If a number, skill or claim was added, the original line goes back in.
- **One database.** Postgres with pgvector holds the jobs, the vectors, the settings and the resume file, so there is no second service to keep in step.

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

1. Push this folder to GitHub.
2. On [share.streamlit.io](https://share.streamlit.io) choose "Create app", pick the repository, and set the main file to `ui.py`.
3. Open "Advanced settings", choose Python 3.12, and paste this under "Secrets" with your own values:

```toml
DATABASE_URL = "postgresql://..."
LLM_PROVIDER = "deepseek"
DEEPSEEK_API_KEY = "..."
```

For OpenRouter, set `LLM_PROVIDER = "openrouter"` and use `OPENROUTER_API_KEY`.

4. Press "Deploy".
5. Before uploading a resume, open the app's settings, go to "Sharing", and allow only specific people. The app has no login of its own, and an app from a public repository is open to everyone by default.

Good to know:

- An app with no visitors for 12 hours goes to sleep, and the schedule sleeps with it. The daily job below runs either way.
- After changing a secret or pushing new code, use "Reboot app" in the app menu.
- Run it in one place at a time. The cloud app and Docker share the database, and starting one marks a run of the other as stopped.

## Daily job on GitHub

`.github/workflows/daily.yml` does the full run every morning at 6:43 India time and saves the matches and CVs to the same database. The app shows them whenever it is opened.

Add the same values as repository secrets. Each command asks for the value:

```powershell
gh secret set DATABASE_URL
```

```powershell
gh secret set DEEPSEEK_API_KEY
```

To try it right away:

```powershell
gh workflow run daily.yml
```

- With OpenRouter, also set `LLM_PROVIDER` to `openrouter` and add `OPENROUTER_API_KEY`.
- To change the time, edit `cron` in the file. The first number is the minute, the second is the hour.
- Keep the schedule inside the app off, or there will be two runs a day.
- GitHub can start the job late when it is busy. In a public repository it also turns the schedule off after 60 days without a commit.
- The job's log shows only counts. No job, resume line or contact detail is printed, because logs of a public repository are public.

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
| `.github/workflows/daily.yml` | The morning run on GitHub |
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
