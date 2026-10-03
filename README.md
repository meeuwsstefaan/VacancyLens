![VacancyLens web interface](VacancyLens.png)

# VacancyLens 0.2

VacancyLens collects public job vacancies, stores them locally in SQLite, and
helps you find AI engineering opportunities. Version 0.2 adds explainable role
classification, shared filters, application URLs, CSV shortlists, evaluation of
reviewed labels, and update/expiry history. A simple local web interface now
provides browser-based exploration alongside the Python CLI. No paid API or LLM
calls are required.

## Install on Windows 11 / PyCharm Professional

Use Python **3.12+** and open the project root in PyCharm. If `.venv` already
exists, skip its creation; select it as the project interpreter.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

In PowerShell, `.\.venv\Scripts\Activate.ps1` is the explicit activation form.
If activation is blocked, use `.\.venv\Scripts\python.exe` instead of `python`
and `.\.venv\Scripts\python.exe -m pip` instead of `pip`.

Optional configuration:

```powershell
Copy-Item .env.example .env
```

Do not overwrite an existing `.env`. Defaults work without it; environment
variables override `.env`. Existing 0.1 `.env` files remain compatible.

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

Relative database paths resolve against the project root. Exports resolve
against the terminal's current directory. Run the commands below from the root.

## Upgrading from 0.1

Database initialization automatically upgrades the old schema. Before adding
columns to an existing database it creates a consistent SQLite backup in
`data/backups/vacancylens.pre-0.2.<timestamp>.db`. Keep that backup.

All vacancies remain stored. Existing descriptions, IDs, URLs, locations,
publication dates, and first-discovery dates are preserved. The old record,
including its previous AI flag, is retained as a migration history snapshot;
role and AI relevance are recomputed using the new rules. New collection-run
history begins with 0.2. Older skipped duplicates and past collection dates
cannot be reconstructed: migrated `last_seen_at` starts at first discovery.

The migration is additive and retryable. A failed upgrade should be diagnosed
before continuing; do not delete your database. To inspect the untouched 0.1
state, open the backup separately. SQLite is the only supported database.

## Collect and inspect

### Local web interface

After installing the requirements, start the interface from the project root:

```powershell
.\.venv\Scripts\python.exe -m app.main serve
```

Open **http://127.0.0.1:8000** in your browser. Use `serve --port 8123` to choose
another port. Stop the server with **Ctrl+C**. It binds to the local loopback
interface with debug mode and the reloader disabled. The built-in Flask server
is intended for local use, not public deployment.

- **Vacancies:** active AI engineering roles by default; search title, company,
  and description; filter role, source, work arrangement, location, skill,
  publication dates, and stored status. Results are paginated and newest first.
- **Details:** full description, application/source links, detected skills,
  classification evidence, and the latest 50 observations with saved snapshots.
- **Download CSV:** every matching vacancy across all pages, using the CLI CSV
  format, UTF-8 BOM, and spreadsheet-formula protection. Downloads are generated
  in memory; no existing CSV or review file is overwritten.
- **Insights / Activity:** existing analytics and the latest 50 collection runs.

Browser requests read the existing database without collecting, reclassifying,
applying expiry, changing review labels, or submitting applications. Startup uses
the same backed-up schema initialization as the CLI. For an existing 0.2 database,
no new schema migration is needed. To refresh sources or apply explicit expiry,
run the existing CLI commands and reload the browser. Status reflects stored
source signals, and missing publication dates do not match date filters. Date
boundaries are inclusive UTC dates, matching CLI behavior. Skill aliases also
match the CLI; location and search are case-insensitive. Source filters resolve
aliases while cards show the canonical source. Classification is still heuristic;
human-reviewed accuracy has not yet been measured.

### CLI

```powershell
python -m app.main collect
python -m app.main collect --source ashby
python -m app.main collect --limit 5
python -m app.main stats
python -m app.main skills
python -m app.main jobs
python -m app.main jobs --limit 100 --explain
```

Collection reports Fetched, Added, **Updated**, Duplicates, and Errors. A known
source identity is refreshed when its content changes; an unchanged identity
updates last-seen time and gets a history observation. Either duplicate identity
still prevents a second canonical row. Each accepted job commits separately.
Errors return exit code 1 while retaining successful records. Logs use stderr.

`jobs` now defaults to **active AI engineering** roles, 25 rows. It shows canonical
and application URLs, skills, work arrangement, role, and status; `--explain`
shows the evidence. `stats` separates active role counts and active/expired
status counts. Its company/location tables and `skills` describe the active AI
subset (engineering plus general AI-related roles).

### Classification

- `ai-engineer`: an AI engineering/developer/architect title, or an engineering
  title with nearby AI responsibility evidence in its description.
- `ai-related`: substantive AI evidence or an adjacent AI title, without enough
  engineering evidence. AI sales roles and Data Scientists belong here by default.
- `other`: no qualifying evidence. Mentioning OpenAI/Anthropic alone does not
  qualify, and Python alone is not an AI signal.

Rules are deterministic and versioned. They are heuristics, not proof that a
role fits your goals. Company boilerplate, negation, unusual titles, and vague
descriptions can still cause mistakes. See [classification and review](docs/classification.md).

### Filters

`jobs`, `export`, and `review-export` share these filters:

```powershell
python -m app.main jobs --role ai-engineer --remote --days 30
python -m app.main jobs --role ai-related --location Europe
python -m app.main jobs --role any-ai --hybrid --source ashby
python -m app.main jobs --all --on-site --since 2026-09-01 --until 2026-10-03
python -m app.main jobs --skill postgres --location Germany
python -m app.main jobs --all --status expired
```

`--role any-ai` includes both AI categories; `--all` includes every category.
Work options are `--remote`, `--hybrid`, `--on-site`, or
`--work-arrangement remote|hybrid|on-site`. Unknown work arrangements do not match
these filters. Location is a Unicode case-insensitive substring of raw location,
country, or city; it is not a geographic eligibility inference. Skills accept
aliases and are matched exactly after canonicalization.

Date filters use **publication time in UTC**, not discovery time. `--since` and
`--until` include their calendar dates; `--days` uses a rolling UTC window. If
combined, all boundaries apply. Jobs with unknown publication dates are excluded
from date filters. Filtering happens before the result limit.

### Shortlist CSV

```powershell
python -m app.main export --role ai-engineer --remote --days 30 --output data/shortlist.csv
python -m app.main export --all --status all --output data/all-vacancies.csv
```

CSV exports all matching records unless `--limit` is supplied. It includes source
identity, roles/reasons, URLs, skills, salaries, work arrangement, status, and
dates. Encoding is UTF-8 with BOM for Windows/Excel. Formula-like text cells get
an apostrophe prefix. Existing output files are protected; supply `--overwrite`
explicitly when replacing a generated file. Exporting does not change vacancies.

## Review and evaluate classification

Create a stratified real-vacancy review CSV, sampling across role/source groups:

```powershell
python -m app.main review-export --limit 60 --output data/classification_review.csv
```

Read each title and full description, independently assign `expected_role`
(`ai-engineer`, `ai-related`, or `other`), and fill `reviewed_by` and `reviewed_at`.
Do not copy the predicted label without reviewing it. The export leaves all
three review fields blank. Preserve title and description when labeling.

```powershell
python -m app.main evaluate --dataset data/classification_review.csv --output data/classification_metrics.json
```

Evaluation accepts JSON or CSV and uses only explicitly reviewed examples. It
reports per-role precision, recall, F1, support, false positives, false negatives,
an accuracy score, a confusion matrix, and the misclassified examples. Unreviewed
rows are counted and skipped. No reviewed rows is an error, not a fabricated
score. Zero-support roles have zero metrics. JSON reports retain the rule version.

`datasets/classification_baseline.json` contains six synthetic suggested labels
for a small baseline. Until a human confirms those labels, review fields remain
blank and the default `evaluate` refuses to score them. Even after review, six
synthetic examples cannot establish production accuracy. Use real representative
vacancies for a meaningful benchmark, and keep a separate held-out review set
when tuning rules.

## Update and expiry history

```powershell
python -m app.main runs --limit 10
python -m app.main history --source ashby --external-id openai:JOB-ID
python -m app.main history --source ashby --external-id openai:JOB-ID --output data/job-history.json
python -m app.main reclassify
python -m app.main expire
```

Use the exact source/external-ID pair printed below each listed job. History
retains original records, before/after update snapshots, every seen observation,
source-specific expiry events, reactivation, and rule-change decisions. Rows are
not deleted. Collection runs record counts, collection settings, and
completed/limited/partial/failed status.

Expiry uses only:

1. Explicit `expires_at` / `expiryDate` supplied by WWR/Himalayas.
2. Absence from a complete, successful Ashby/Greenhouse company-board snapshot.

Missing records in paginated, search, rolling-window, or RSS feeds do **not**
mean expiry. Failed/partial/error-containing or `--limit` runs never infer expiry
from absence. Every source alias is tracked: a canonical vacancy remains active
while another source identity is not known to have expired. Active means “not
known expired,” rather than a guarantee that an application is still accepted.
Reappearing identities reactivate
without losing history. Explicit date expiry is applied after collection and
before listing/analytics; `expire` applies it without fetching.

An expired source record means closed/unlisted according to those signals; it
does not prove the role was filled. Source timestamps can be wrong. No age-based
expiry guessing, vacancy deletion, or application submission is performed.

## Sources and bounded coverage

| CLI source | Coverage / default |
| --- | --- |
| `remotive` | Public remote jobs JSON |
| `remoteok` | Public remote jobs JSON; metadata ignored |
| `weworkremotely` | All-jobs RSS; configurable `WWR_RSS_FEEDS` |
| `arbeitnow` | European jobs; up to 3 pages |
| `jobicy` | Public remote 7-day window; up to 3 cursor pages of 200 |
| `himalayas` | AI engineer, machine learning, LLM searches; up to 3 pages of 20 per phrase |
| `ashby` | OpenAI and Cohere public company boards |
| `greenhouse` | Anthropic public company board |

`COLLECTION_MAX_PAGES` (1–50) controls the paginated sources and each Himalayas
search. `--limit` caps **processed records per source**, after its configured
pages/boards are fetched. Collect without it for broader coverage. Board settings
are comma-separated URL slugs, not arbitrary company names. WWR category feeds
can be selected instead of the all-jobs feed:

```dotenv
WWR_RSS_FEEDS=https://weworkremotely.com/categories/remote-programming-jobs.rss,https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss
```

Overlapping records are deduplicated. Public availability, schemas, terms, and
counts can change. See [source research and API references](docs/sources.md).
Retain source attribution and canonical URLs. Use occasional manual collection;
Jobicy recommends automated synchronization no more than once per hour. There
are no automatic retries or scheduler.

## Architecture and testing

```text
app/main.py                    CLI orchestration
app/cli_options.py             Shared filters and date validation
app/rendering.py               Rich presentation
app/web/                      Flask pages, templates, and local styles
app/collectors/                Eight adapters plus HTTP/pagination helpers
app/models/                    Pydantic Vacancy and filter parameters
app/database/                  SQLAlchemy schema and backed-up SQLite migration
app/repositories/              Upserts, aliases, snapshots, runs, and queries
app/services/                  Cleaning, skills, classification, analytics,
                               CSV/JSON export, and label evaluation
datasets/                      Small baseline awaiting human review
docs/                          Source and classification methodology
tests/                         Offline fixtures and migration/lifecycle tests
data/                          Local database, backups, and generated artifacts
```

```powershell
pytest
python -m pytest -q
python -m compileall -q app tests
python -m pip check
python -m app.main --help
```

Tests use local dictionaries, `httpx.MockTransport`, and temporary databases.
They do not call live APIs. They cover normalization, skills and aliases, role
rules/reasons, filters/date boundaries, exports, reviewed-label metrics, schema
migration/backups, updates, alias expiry, complete-board safety, reactivation,
deduplication, failure isolation, CLI workflows, and web browsing/filtering,
pagination, CSV downloads, escaped content, and read-only behavior.

## Limits and next milestone

Location and salary normalization remain conservative; salary periods, exchange
rates, complex compensation tiers, and country eligibility are not inferred.
Fingerprints may merge distinct openings with identical company/title/location.
The first source owns canonical content; other aliases retain their observations
and links without overwriting it. Fingerprint conflicts on an update preserve the
canonical row and archive the incoming payload for diagnosis.

Analytics and some Unicode/skill filtering load records in memory, appropriate
for this local dataset. Historical observations grow with each run. Human review
and a larger held-out dataset are needed before making accuracy claims. Future
work can add review-driven rule improvements, saved shortlists, and application
tracking. The current web interface is for browsing and does not add those workflows.
