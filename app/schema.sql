create table if not exists companies (
    id bigint generated always as identity primary key,
    name text not null,
    ats text not null,
    slug text not null,
    careers_url text not null,
    origin text not null default 'seed',
    active boolean not null default true,
    open_jobs int not null default 0,
    new_jobs_7d int not null default 0,
    remote_jobs int not null default 0,
    top_skills text[] not null default '{}',
    top_locations text[] not null default '{}',
    last_checked_at timestamptz,
    last_error text,
    created_at timestamptz not null default now(),
    unique (ats, slug)
);

create table if not exists discovery_attempts (
    name_key text primary key,
    company_name text not null,
    found boolean not null,
    tried_at timestamptz not null default now()
);

create table if not exists jobs (
    id bigint generated always as identity primary key,
    source text not null,
    external_id text not null,
    company_id bigint references companies (id) on delete set null,
    company_name text not null,
    title text not null,
    department text not null default '',
    location text not null default '',
    remote boolean not null default false,
    url text not null,
    description text not null default '',
    salary text not null default '',
    skills text[] not null default '{}',
    min_years smallint,
    max_years smallint,
    fingerprint text not null,
    content_hash text not null,
    embedding vector(384),
    posted_at timestamptz,
    first_seen_at timestamptz not null default now(),
    last_seen_at timestamptz not null default now(),
    closed_at timestamptz,
    unique (source, external_id)
);

create index if not exists jobs_open_fresh on jobs ((coalesce(posted_at, first_seen_at)) desc) where closed_at is null;
create index if not exists jobs_company on jobs (company_id) where closed_at is null;

create table if not exists resumes (
    id bigint generated always as identity primary key,
    filename text not null,
    raw_text text not null,
    contact jsonb not null,
    profile jsonb not null,
    active boolean not null default true,
    created_at timestamptz not null default now()
);

alter table resumes add column if not exists file bytea;

create unique index if not exists resumes_one_active on resumes (active) where active;

create table if not exists settings (
    key text primary key,
    value jsonb not null,
    updated_at timestamptz not null default now()
);

create table if not exists runs (
    id bigint generated always as identity primary key,
    trigger text not null,
    status text not null default 'running',
    stage text not null default 'starting',
    stats jsonb not null default '{}',
    error text,
    started_at timestamptz not null default now(),
    finished_at timestamptz
);

create unique index if not exists runs_one_running on runs (status) where status = 'running';

create table if not exists matches (
    id bigint generated always as identity primary key,
    run_id bigint not null references runs (id) on delete cascade,
    resume_id bigint not null references resumes (id) on delete cascade,
    job_id bigint not null references jobs (id) on delete cascade,
    rank int not null,
    score numeric(5, 1) not null,
    components jsonb not null,
    analysis jsonb not null,
    cv jsonb,
    cv_error text,
    created_at timestamptz not null default now(),
    unique (resume_id, job_id)
);

create index if not exists matches_run on matches (run_id, rank);
