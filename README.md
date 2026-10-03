# VacancyLens 0.1

VacancyLens is a local Python application for collecting job vacancies and
analyzing AI engineering opportunities. It fetches **Remotive**, **Remote OK**,
**We Work Remotely RSS**, **Arbeitnow**, **Jobicy**, **Himalayas**, and selected
company boards on **Ashby** and **Greenhouse**,
normalizes their feeds, stores vacancies in SQLite, and extracts skills and AI
relevance using inspectable rules. No API key, paid service, GUI, or web server is
required. All vacancies are stored; analytics and job listings focus on AI roles.

## Requirements and installation

Use Python **3.12+** on Windows 11. Open the project root in PyCharm Professional
and select the project `.venv` as its interpreter. In the PyCharm terminal:

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

If the environment already exists, skip the creation command. In PowerShell,
`.\.venv\Scripts\Activate.ps1` is the explicit activation equivalent. If your
machine's policy prevents activation, use `.\.venv\Scripts\python.exe` in place
of `python` and `.\.venv\Scripts\python.exe -m pip` in place of `pip`.

Optional configuration:

```powershell
Copy-Item .env.example .env
```

Without `.env`, defaults are:

```dotenv
DATABASE_URL=sqlite:///data/vacancylens.db
HTTP_TIMEOUT=20
LOG_LEVEL=INFO
WWR_RSS_FEEDS=https://weworkremotely.com/remote-jobs.rss
COLLECTION_MAX_PAGES=3
HIMALAYAS_SEARCH_TERMS=AI engineer,machine learning,LLM
ASHBY_BOARDS=openai,cohere
GREENHOUSE_BOARDS=anthropic
```

Environment variables override `.env`. Relative database paths resolve against
the project root. The parent directory and tables are created automatically.
Dates are UTC; SQLite stores naive UTC and the domain model restores the timezone.
Database files and `.env` are ignored by Git. This version supports SQLite only.

## Usage

Run from the project root:

```powershell
python -m app.main collect
python -m app.main stats
python -m app.main skills
python -m app.main jobs
```

Collection prints **Fetched**, **Added**, **Duplicates**, and **Errors** for each
source plus totals. A feed failure does not stop the other source; a malformed
record does not stop its batch. A collection with any errors returns exit code 1,
while retaining successfully committed records. Logs go to stderr and tables to
stdout. Missing optional values become unknown; missing ID or title is an error.

Useful options:

```powershell
python -m app.main collect --source remotive
python -m app.main collect --source weworkremotely
python -m app.main collect --source himalayas
python -m app.main collect --source ashby
python -m app.main collect --limit 5
python -m app.main jobs --limit 25
python -m app.main jobs --source remoteok --skill Python
python -m app.main jobs --source weworkremotely --limit 25
python -m app.main jobs --source greenhouse --limit 100
python -m app.main jobs --skill postgres
python -m app.main skills --limit 30
python -m app.main --help
python -m app.main jobs --help
```

`collect --limit` caps processed records **per source**, but fetches that source's
configured feeds/pages before applying the cap. Fetched is the number of selected records after removing metadata and
applying that cap. Each failed feed contributes one error and zero fetched records.
Jobs default to 25 AI vacancies, newest publication first; unknown dates follow
dated jobs. Skill filters accept canonical names or aliases, case-insensitively.
Analytics counts each skill once per vacancy and uses alphabetical tie-breaking.
Stats reports totals and source counts for all stored jobs, then companies and
locations for AI jobs. Skills ranks skills among AI jobs only.

Collection is intended for occasional manual runs. Follow the current feeds'
terms and rate limits: [Remotive API documentation](https://github.com/remotive-com/remote-jobs-api)
the [Remote OK feed](https://remoteok.com/api), and the
[We Work Remotely RSS feed](https://weworkremotely.com/remote-jobs.rss).
Keep source URLs for attribution;
review each source's terms before redistributing its content. Feed listings may
be delayed, incomplete, or expired. There are no automatic retries or polling.

### More sources and collection coverage

`collect` now runs **eight collectors**. The additional sources are:

| CLI source | Coverage | Default collection |
| --- | --- | --- |
| `arbeitnow` | European jobs; remote and other work arrangements | Up to 3 API pages |
| `jobicy` | Remote jobs published in its public 7-day window | Up to 3 cursor pages of 200 jobs |
| `himalayas` | Targeted remote AI searches | AI engineer, machine learning, LLM; up to 3 pages of 20 per term |
| `ashby` | Direct employer boards; remote, hybrid, and on-site roles | OpenAI and Cohere boards |
| `greenhouse` | Direct employer boards; remote, hybrid, and on-site roles | Anthropic board |

No keys or extra dependencies are needed. `COLLECTION_MAX_PAGES` controls the
pagination cap (1–50) for Arbeitnow, Jobicy, and each Himalayas search. It does not
restrict the number of records returned by one unpaginated company board. Raise
it thoughtfully if you need more coverage, e.g. `COLLECTION_MAX_PAGES=5` in `.env`.
Himalayas searches overlap; the repository handles their duplicates. Page or
board failures are counted without discarding earlier successes. Pagination
loops and unexpected next-page hosts are rejected.

`ASHBY_BOARDS` and `GREENHOUSE_BOARDS` are comma-separated **board URL slugs**, not
arbitrary company names. For example, the `openai` slug comes from
`https://jobs.ashbyhq.com/openai`. You can add other known public board slugs to
those settings. IDs are prefixed by board slug so two employers cannot collide.
`HIMALAYAS_SEARCH_TERMS` controls the comma-separated remote search phrases.
All these optional settings work with defaults even if your older `.env` does
not contain them.

To expand collection, run `python -m app.main collect` **without `--limit`**.
`jobs` still shows only AI-related records and defaults to 25 rows; use
`python -m app.main jobs --limit 100` to display more. `stats` shows all stored
vacancies and the AI subset separately. Increasing display limits does not fetch
new vacancies.

See [source research and API references](docs/sources.md) for the verified
endpoints and current coverage limits. Preserve source attribution and canonical
job URLs. Jobicy requests sequential cursor pages within a pass, and recommends
starting automated synchronization passes no more than once per hour. There is
no scheduler in VacancyLens.

### We Work Remotely RSS feeds

The default all-jobs RSS feed includes every category. It runs alongside Remotive
and Remote OK when using `collect`; use `--source weworkremotely` to collect it
alone. RSS is parsed with Python's standard library, so no extra dependency is
needed. Company and role are split at the first colon in the feed's
`Company: Role` title. Region, explicit country, category, employment type,
source skills/tags, GUID/link, and RSS publication date are retained when present.
Headquarters text is kept in the description and is not treated as job location.
Missing salary and location fields remain unknown.

To collect selected category feeds instead, set a comma-separated list in `.env`:

```dotenv
WWR_RSS_FEEDS=https://weworkremotely.com/categories/remote-programming-jobs.rss,https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss
```

Repeated URLs are requested once. Overlapping job records are skipped by the
existing duplicate rules. If one RSS feed fails, its error is counted and the
remaining feeds are still collected; a partial failure returns exit code 1 while
retaining successful inserts. `--limit` applies across the combined RSS records
for this source. An empty but valid feed is successful, with zero fetched jobs.

## Architecture

```text
app/
  main.py                     argparse and Rich rendering
  collectors/                 BaseCollector and eight source adapters;
                              helpers.py for JSON pages and company boards
  models/vacancy.py           validated Pydantic Vacancy
  database/                   engine initialization and SQLAlchemy schema
  repositories/               queries, commits, and uniqueness enforcement
  services/
    normalizer.py             HTML, date, salary, and text helpers
    deduplicator.py           normalized SHA-256 fingerprint
    skill_extractor.py        canonical skills and regex aliases
    classifier.py            deterministic AI rules
    collection.py            failure-isolated collection pipeline
    analytics.py             summaries independent of presentation
  config/settings.py          dotenv and validated settings
data/                         local SQLite database (not committed)
tests/                        fixtures and offline pytest tests
```

The flow is **fetch → normalize → extract skills → classify → deduplicate →
commit**. Each accepted job is committed independently. Duplicate prevention
uses both `(source, external_id)` and a SHA-256 fingerprint of normalized company,
title, and raw location. Both are enforced by database uniqueness constraints,
including insertion races. Fingerprints lowercase, trim, collapse whitespace,
and remove punctuation. Re-running collection skips duplicates rather than
updating existing rows.

The model includes the requested location, employment, salary, date, skill, and
AI fields, plus optional source category and tags. Category and tags are retained
as feed metadata; skills and AI relevance use **title + cleaned description**.
Locations remain source text rather than guessed city/country values. Description
HTML and script/style content are removed and whitespace is collapsed.

Skill rules live in `app/services/skill_extractor.py`; aliases such as `postgres`,
`sklearn`, and `large language model` return canonical names. Results are unique
and alphabetically ordered. `REST API` also matches `REST` since both skills are
explicitly tracked. AI classification accepts a strong title phrase or at least
one listed AI skill signal. Python, SQL, and Docker alone do not classify a job as
AI-related. Rules are easy to modify but do not understand context or negation.

To add a source, implement `BaseCollector.fetch_jobs()` and `normalize_job()`,
register the class in `COLLECTORS` in `app/main.py`, and add fixture-based tests.
No analytics or repository changes are required.

## Tests and validation

```powershell
pytest
python -m pytest -q
python -m compileall -q app tests
python -m pip check
```

Tests use local source dictionaries, temporary SQLite databases, and
`httpx.MockTransport`; they never call live APIs. They cover skills and aliases,
AI positive/negative cases, normalization, HTML, optional/malformed fields,
HTTP/JSON/XML/timeout failures, RSS metadata and dates, paginated JSON sources,
escaped Greenhouse HTML, board identities, overlapping feeds,
partial feed failures, two collection runs, persistence after reopening,
database constraints, analytics, filtering, and CLI commands. A small optional
live smoke check is `python -m app.main collect --limit 5`.

## Current limitations

- Coverage is limited to these public feeds and configured employer boards;
  this is a research tool, not an exhaustive market census. Public availability
  and schemas can change. Jobicy's public window is 7 days; pagination and search
  defaults deliberately bound request volume.
- Simple deterministic classification can produce false positives (incidental
  AI mentions) and false negatives. Company boilerplate at AI employers can also
  classify non-engineering roles as AI-related. There is no LLM or learned classifier.
- Salary parsing accepts simple numeric amounts/ranges and `k` suffixes. It does
  not normalize annual/monthly/hourly periods, exchange rates, or complex offers.
  Bare `$` currency stays unknown; Remote OK currency is only set when supplied.
- Country, city, and language stay unknown unless an adapter provides them.
- Fingerprints can merge distinct openings sharing company/title/location,
  including reposts. Equivalent location wording may still leave cross-source
  duplicates. The first record wins; duplicates are not refreshed or linked.
- No expired-job tracking, historical updates, migrations, scheduling, or exports.
  Greenhouse `updated_at` is not substituted for a missing publication date.
  Company-board compensation tiers are not normalized; missing salaries remain unknown.
  Analytics loads AI rows in memory, suitable
  for a first local dataset. If changing the schema later, introduce migrations
  rather than expecting `create_all()` to modify existing tables.

## Roadmap

**Recommended 0.2:** add explainable classification reasons and a labeled review
dataset to measure AI precision/recall, then improve rules with that evidence.
Add CSV export and stronger filters for inspecting results. Subsequent work can
introduce update/expiry tracking, source-link preservation for duplicates,
schema migrations, better geographic/salary normalization, and additional public
sources. A UI or web API can follow once the collection and analytics are stable.
