from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from app.collectors.arbeitnow import ArbeitnowCollector
from app.collectors.ashby import AshbyCollector
from app.collectors.base import BaseCollector, CollectorError
from app.collectors.greenhouse import GreenhouseCollector
from app.collectors.himalayas import HimalayasCollector
from app.collectors.jobicy import JobicyCollector
from app.config.settings import Settings
from app.repositories.vacancy_repository import VacancyRepository
from app.services.collection import collect_vacancies

COLLECTORS = (ArbeitnowCollector, JobicyCollector, HimalayasCollector, AshbyCollector, GreenhouseCollector)


@pytest.mark.parametrize("collector_class", COLLECTORS)
def test_normalization(collector_class: type[BaseCollector],
                       additional_source_jobs: dict[str, dict[str, Any]]) -> None:
    collector = collector_class()
    raw = additional_source_jobs[collector.source]
    vacancy = collector.normalize_job(raw)
    assert vacancy.source == collector.source
    assert vacancy.title and vacancy.company and vacancy.source_url and vacancy.external_id
    assert "<p>" not in vacancy.description
    assert "Python" in vacancy.description
    assert vacancy.location_raw
    assert vacancy.published_at == datetime(2026, 10, 2, 10, tzinfo=UTC)


def test_source_specific_fields(additional_source_jobs: dict[str, dict[str, Any]]) -> None:
    ashby = AshbyCollector().normalize_job(additional_source_jobs["ashby"])
    assert ashby.external_id == "openai:job-123"
    assert ashby.company == "OpenAI"
    assert ashby.remote_type == "hybrid"
    assert ashby.location_raw == "San Francisco; New York"
    assert ashby.city == "San Francisco"
    assert ashby.country == "United States"
    assert ashby.employment_type == "full_time"
    greenhouse = GreenhouseCollector().normalize_job(additional_source_jobs["greenhouse"])
    assert greenhouse.external_id == "anthropic:123"
    assert greenhouse.description == "Work on LLMs with Python & Anthropic."
    assert greenhouse.remote_type == "on_site"
    assert greenhouse.language == "en"
    himalayas = HimalayasCollector().normalize_job(additional_source_jobs["himalayas"])
    assert himalayas.country == "Germany"
    assert (himalayas.salary_min, himalayas.salary_max) == (100000, 130000)
    jobicy = JobicyCollector().normalize_job(additional_source_jobs["jobicy"])
    assert jobicy.currency == "EUR"
    assert (jobicy.salary_min, jobicy.salary_max) == (90000, 120000)


@pytest.mark.parametrize("collector_class", COLLECTORS)
def test_missing_required_identity(collector_class: type[BaseCollector]) -> None:
    with pytest.raises(ValidationError):
        collector_class().normalize_job({"title": "AI Engineer", "_board": "example"})


@pytest.mark.parametrize("collector_class", COLLECTORS)
def test_optional_fields_and_invalid_dates(collector_class: type[BaseCollector],
                                          additional_source_jobs: dict[str, dict[str, Any]]) -> None:
    raw = additional_source_jobs[collector_class.source]
    for field in ("created_at", "pubDate", "publishedAt", "first_published"):
        if field in raw:
            raw[field] = "invalid"
    for field in ("tags", "job_types", "jobType", "jobIndustry", "locationRestrictions", "categories",
                  "parentCategories", "seniority", "metadata", "departments", "address", "secondaryLocations"):
        if field in raw:
            raw[field] = None
    vacancy = collector_class().normalize_job(raw)
    assert vacancy.published_at is None


@pytest.mark.parametrize("collector_class", COLLECTORS)
@pytest.mark.parametrize("response", [httpx.Response(503), httpx.Response(200, text="broken JSON"),
                                      httpx.Response(200, json={"wrong": []})])
def test_fetch_failures(collector_class: type[BaseCollector], response: httpx.Response) -> None:
    settings = Settings(collection_max_pages=1, himalayas_search_terms=("AI engineer",), ashby_boards=("openai",))
    with httpx.Client(transport=httpx.MockTransport(lambda request: response)) as client:
        with pytest.raises(CollectorError):
            collector_class(settings, client).fetch_jobs()


def test_arbeitnow_pagination_cap(additional_source_jobs: dict[str, dict[str, Any]]) -> None:
    calls: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        page = int(request.url.params.get("page", "1"))
        job = {**additional_source_jobs["arbeitnow"], "slug": str(page)}
        return httpx.Response(200, json={"data": [job], "links": {
            "next": ArbeitnowCollector.endpoint + f"?page={page + 1}"}})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        collector = ArbeitnowCollector(Settings(collection_max_pages=2), client)
        assert len(collector.fetch_jobs()) == 2
        assert collector.fetch_errors == 0
    assert len(calls) == 2


@pytest.mark.parametrize("next_url", [ArbeitnowCollector.endpoint, "https://other.example/jobs"])
def test_pagination_loops_and_off_host_urls_rejected(next_url: str,
                                                   additional_source_jobs: dict[str, dict[str, Any]]) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [additional_source_jobs["arbeitnow"]], "links": {"next": next_url}})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        collector = ArbeitnowCollector(client=client)
        assert len(collector.fetch_jobs()) == 1
        assert collector.fetch_errors == 1


def test_jobicy_cursor_encoding_and_partial_failure(additional_source_jobs: dict[str, dict[str, Any]]) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.params["count"] == "200"
        if "cursor" in request.url.params:
            assert request.url.params["cursor"] == "opaque/+ token"
            return httpx.Response(503)
        return httpx.Response(200, json={"jobs": [additional_source_jobs["jobicy"]],
                                       "nextCursor": "opaque/+ token", "hasMore": True})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        collector = JobicyCollector(client=client)
        assert len(collector.fetch_jobs()) == 1
        assert collector.fetch_errors == 1


def test_himalayas_search_pagination_and_overlap(additional_source_jobs: dict[str, dict[str, Any]],
                                                repository: VacancyRepository) -> None:
    pages: list[tuple[str, str]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        term, page = request.url.params["q"], request.url.params["page"]
        pages.append((term, page))
        jobs = [{**additional_source_jobs["himalayas"], "guid": f"job-{i}"} for i in range(20)] if page == "1" else []
        return httpx.Response(200, json={"jobs": jobs, "totalCount": 30})

    settings = Settings(himalayas_search_terms=("AI engineer", "LLM"), collection_max_pages=3)
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        collector = HimalayasCollector(settings, client)
        result = collect_vacancies([collector], repository)[0]
    assert pages == [("AI engineer", "1"), ("AI engineer", "2"), ("LLM", "1"), ("LLM", "2")]
    # Same company/title/location is still the secondary identity, even across queries.
    assert (result.fetched, result.added, result.duplicates, result.errors) == (40, 1, 39, 0)


@pytest.mark.parametrize("collector_class", [AshbyCollector, GreenhouseCollector])
def test_company_board_failure_isolation(collector_class: type[BaseCollector],
                                        additional_source_jobs: dict[str, dict[str, Any]]) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if "/broken" in request.url.path:
            return httpx.Response(404)
        job = dict(additional_source_jobs[collector_class.source])
        job.pop("_board")
        return httpx.Response(200, json={"jobs": [job]})

    settings = Settings(ashby_boards=("broken", "openai"), greenhouse_boards=("broken", "anthropic"))
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        collector = collector_class(settings, client)
        records = collector.fetch_jobs()
        assert len(records) == 1
        assert collector.fetch_errors == 1
        assert records[0]["_board"] in {"openai", "anthropic"}


def test_unlisted_ashby_jobs_skipped(additional_source_jobs: dict[str, dict[str, Any]]) -> None:
    sample = additional_source_jobs["ashby"]
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json={
        "jobs": [sample, {**sample, "id": "hidden", "isListed": False}]}))) as client:
        collector = AshbyCollector(Settings(ashby_boards=("openai",)), client)
        assert len(collector.fetch_jobs()) == 1


def test_company_board_ids_do_not_collide(additional_source_jobs: dict[str, dict[str, Any]]) -> None:
    raw = additional_source_jobs["ashby"]
    first = AshbyCollector().normalize_job(raw)
    second = AshbyCollector().normalize_job({**raw, "_board": "cohere"})
    assert first.external_id != second.external_id


def test_new_source_collection_twice(monkeypatch: pytest.MonkeyPatch, repository: VacancyRepository,
                                     additional_source_jobs: dict[str, dict[str, Any]]) -> None:
    for collector in COLLECTORS:
        monkeypatch.setattr(collector, "fetch_jobs", lambda self: [additional_source_jobs[self.source]])
    collectors = [collector() for collector in COLLECTORS]
    first = collect_vacancies(collectors, repository)
    second = collect_vacancies(collectors, repository)
    assert sum(result.added for result in first) == 5
    assert sum(result.duplicates for result in second) == 5
    assert repository.count() == repository.count_ai_related() == 5
