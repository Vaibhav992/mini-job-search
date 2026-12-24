# Approach

This file explains what I chose for each part of the project, what I decided against, and why.

## The problem

Good openings are spread across hundreds of careers pages. Reading them every morning takes too long, and sending the same CV everywhere works badly. I wanted something that does the reading, shows me a short list I can trust, and prepares a CV for each job without making anything up.

Three rules came out of that:

1. A score has to be explainable. If a job gets 85, I should see why.
2. A CV may never say something my resume doesn't say.
3. Company and job data should come from places that allow it.

## Where the jobs come from

**Choice: careers platforms and public feeds.** Most tech companies host their careers page on Greenhouse, Lever, Ashby, SmartRecruiters, Workable or Recruitee. All six publish openings as public JSON with no login. One reader per platform covers hundreds of companies, and the data comes straight from the employer.

**Against: reading each careers page's HTML.** Every site needs its own code and it breaks with each redesign. I tried crawling careers pages to find boards automatically. It was slow and unreliable, so I dropped it.

**Against: LinkedIn, Naukri, Indeed.** No public jobs API, and scraping breaks their terms.

**Against: Workday.** 2 of the 3 companies I tried blocked the requests. That is a weak base for something that runs every day.

## The company dataset

I started with a list of company names. A script guesses the board ID, opens the board, and keeps it only if the name on the board matches. That last check matters: a guess for "Pine Labs" found a board that belongs to a different company called Pine.

The result is 191 verified companies in `data/companies.csv`. It keeps growing, because the daily run looks up new companies it sees in the feeds. For each company the database also tracks open jobs, new jobs this week, remote jobs, top skills and top locations.

## Storage

**Choice: Neon Postgres with pgvector.** Jobs, vectors, settings and the resume file sit in one database. A filter like "India, last 30 days" and a similarity search run in the same query.

**Against: a separate vector database.** It means one more service, one more key, and two copies of the data to keep in step.

**Against: object storage for the resume.** Neon has it, but one small file fits in a table column and needs no extra setup.

There is no vector index yet. After the filters only a few hundred jobs are left, so an exact search is fast enough and never misses a result.

## Ranking

The score has four parts:

| Part | Points | What it looks at |
|---|---|---|
| Skills | 35 | How many of the job's skills are in my resume |
| Job title | 25 | How close the title is to the roles I asked for |
| Experience | 20 | Years the job asks for against years I have |
| Meaning | 20 | Embedding similarity between the resume and the job text |

**Against: ranking by embeddings alone.** An embedding knows two texts are about backend work. It doesn't know that the job asks for 8 years and the resume shows 2. That is why it gets only 20 points and plain rules decide the other 80.

**Against: asking the LLM to score every job.** Thousands of calls a day cost money, the numbers shift between runs, and I couldn't explain them.

Hard filters run first: location, job age, skipped companies, skipped words, must-have skills. "Remote" needed extra care, because many remote jobs are open only to people in the US. The filter reads the text for that. Jobs that need 3 or more years beyond what I have are dropped.

The embedding model (`bge-small-en-v1.5`) runs on my computer, so it costs nothing and job text isn't sent anywhere for ranking.

A job I have already been shown is not shown again.

## Writing the CV

An LLM is good at wording and bad at restraint, so the work is split:

1. **Copy.** The LLM turns the resume into structured data. Code checks that every value appears word for word in the resume and deletes the rest.
2. **Rewrite.** For each job, the LLM may reword bullets and change the order. Each bullet has to name the resume line it came from.
3. **Check.** Code compares each new line with that one source line. A new number, skill, name or claim such as "led" sends the original line back into the CV.

Company names, titles and dates are never taken from the LLM's rewrite. In the worst case, I get my own resume back.

The UI lists every change and every rejected line with the reason, so I can see what happened before I send anything. Skills the job wants and I don't have are shown to me and stay out of the CV.

**Against: only telling the model not to lie.** A prompt is a request. The check is what I rely on.

**DeepSeek or OpenRouter.** Both accept the same kind of request, so one small client covers both. The provider is a line in `.env`.

**Word output.** The CV is a single-column Word file with normal headings. Hiring systems read that well, and I can still edit it.

## Schedule

The schedule is stored in the database, so I can change it from the UI with no restart. A thread checks one rule every 20 seconds: today is a chosen day, the time has passed, and no scheduled run has started since then.

That one rule also handles a laptop that was closed at 7 am. The run starts when it opens. I first planned to use a scheduler library and removed it, because the rule was shorter than the setup.

The database allows only one run at a time, so "Run now" and the schedule can't collide.

## FastAPI, Streamlit and Docker

The API does the work and the UI only shows it. The schedule keeps running with the browser closed, and the UI container has no database or LLM key.

Docker Compose starts both from one image, with the embedding model already inside. The database stays on Neon, so removing the containers loses nothing. The health check doesn't touch the database, which lets Neon go to sleep between runs and saves free compute time.

**Streamlit Community Cloud** runs a single command, so there the UI starts the API inside its own process. I kept the API as a separate layer all the same: the screens and rules are identical in both places, and only the way of starting differs. The cloud app sleeps after 12 hours without a visitor, so Docker is the better home for a fixed 7 am run.

## What I would do next

- Mark a job as applied, and keep a history.
- Send the morning list by email.
- Learn the score weights from the jobs I apply to.
- Add a login, so the app doesn't depend on the host to keep it private.
