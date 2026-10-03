# Public source research

Checked live on **2026-10-03**. These endpoints returned public vacancy data
without authentication and were selected for VacancyLens. Counts change over
time; endpoint availability is not a guarantee of completeness or permission to
redistribute content beyond each provider's terms.

| Source | Verified endpoint | Why included |
| --- | --- | --- |
| Arbeitnow | https://www.arbeitnow.com/api/job-board-api | Broader European coverage, including non-remote roles; first response contained 325 jobs and a next-page link |
| Jobicy | https://jobicy.com/api/v2/remote-jobs?count=200 | Public remote feed; current API supports cursor pagination within its 7-day window |
| Himalayas | https://himalayas.app/jobs/api/search?q=AI%20engineer&page=1 | Searchable remote dataset; use AI-focused search rather than crawling the entire feed |
| Ashby / OpenAI | https://api.ashbyhq.com/posting-api/job-board/openai | Direct employer board; 829 postings in the research response |
| Ashby / Cohere | https://api.ashbyhq.com/posting-api/job-board/cohere | Direct employer board; 137 postings in the research response |
| Greenhouse / Anthropic | https://boards-api.greenhouse.io/v1/boards/anthropic/jobs?content=true | Direct employer board with full descriptions; 640 postings in the research response |

## First-party references

- [Arbeitnow free API announcement](https://www.arbeitnow.com/blog/job-board-api):
  no API key; response metadata documents hourly updates and `?page=` pagination.
- [Jobicy official API repository](https://github.com/Jobicy/remote-jobs-api):
  no key; 1–200 jobs per page, URL-encoded `nextCursor`, public 7-day window,
  source attribution, and automated synchronization no more than once per hour.
  Cursor requests may be sequential within one pass. Its shortened docs URL
  returned 403 during research; the official repository was accessible.
- [Himalayas API documentation](https://himalayas.app/api): public browse and
  search APIs. Browse uses cursors, while search uses `q` and `page`. Search
  responses are limited to 20 jobs per page. VacancyLens uses search, sorted by
  recent, and stops at its configured page cap. Both pages 1 and 2 were verified.
- [Ashby public Job Posting API](https://developers.ashbyhq.com/docs/public-job-posting-api):
  public per-board GET endpoint. Missing fields stay unknown; unlisted postings
  are skipped. Optional compensation tiers require a separate modeling decision
  and are not requested in this version.
- [Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html): GET
  endpoints need no authentication. `content=true` includes HTML descriptions.
  This collector does not use application submission endpoints.

## Choices and limits

VacancyLens collects the entire configured OpenAI, Cohere, and Anthropic boards,
including non-engineering roles. It applies the same existing title/description
AI rules to every source; company boilerplate can therefore create false
positives. No location preference was supplied, so on-site and hybrid roles are
included where a source exposes them. Regions and multi-location strings are
preserved rather than guessed.

Jobicy and Arbeitnow retain their canonical aggregator job URLs. Ashby and
Greenhouse retain the employer's job URLs. Source names remain distinct in the
database. Secondary fingerprints can merge identical company/title/location
records from multiple sources, and the earliest stored record wins.

The Ashby `huggingface` endpoint returned 404, and the tested Lever `mistral`
board returned an empty feed (`mistral-ai` returned 404). Those guessed board
slugs were not added as defaults. Credentials-based services and browser
scraping are outside this extension.
