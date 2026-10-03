from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from app.collectors.base import CollectorError
from app.collectors.remotive import RemotiveCollector
from app.collectors.weworkremotely import WeWorkRemotelyCollector, parse_rss, parse_rss_date
from app.config.settings import DEFAULT_WWR_RSS_FEED, Settings
from app.repositories.vacancy_repository import VacancyRepository
from app.services.collection import collect_vacancies

CATEGORY_FEED = "https://weworkremotely.com/categories/remote-programming-jobs.rss"


def test_fetch_rss(wwr_feed: bytes) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url == DEFAULT_WWR_RSS_FEED
        assert "VacancyLens" in request.headers["User-Agent"]
        assert "application/rss+xml" in request.headers["Accept"]
        return httpx.Response(200, content=wwr_feed)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        records = WeWorkRemotelyCollector(client=client).fetch_jobs()
    assert len(records) == 2
    assert records[0]["id"] == records[0]["guid"]


def test_normalize_rss_record(wwr_job: dict[str, Any]) -> None:
    vacancy = WeWorkRemotelyCollector().normalize_job(wwr_job)
    assert vacancy.source == "weworkremotely"
    assert vacancy.external_id == wwr_job["guid"]
    assert vacancy.source_url == wwr_job["link"]
    assert vacancy.company == "Example & Co"
    assert vacancy.title == "Senior AI Engineer: Platform"
    assert vacancy.description == "Headquarters: Berlin Build RAG with Python & OpenAI."
    assert vacancy.location_raw == "Europe"
    assert vacancy.country == "Germany"
    assert vacancy.city is None
    assert vacancy.remote_type == "remote"
    assert vacancy.employment_type == "full_time"
    assert vacancy.category == "Programming"
    assert vacancy.tags == ["Python", "RAG"]
    assert vacancy.published_at == datetime(2026, 10, 2, 10, 30, tzinfo=UTC)
    assert vacancy.salary_min is None


def test_optional_fields_and_link_identity(wwr_feed: bytes) -> None:
    raw = parse_rss(wwr_feed)[1]
    vacancy = WeWorkRemotelyCollector().normalize_job(raw)
    assert vacancy.external_id == raw["link"]
    assert vacancy.company == "Other Company"
    assert vacancy.description == "Python and PostgreSQL backend services."
    assert vacancy.location_raw is None
    assert vacancy.published_at is None


def test_no_company_prefix_and_opaque_guid() -> None:
    vacancy = WeWorkRemotelyCollector().normalize_job({"title": "Engineer", "guid": "opaque-id"})
    assert vacancy.title == "Engineer"
    assert vacancy.company == "Unknown"
    assert vacancy.external_id == "opaque-id"
    assert vacancy.source_url == ""


def test_relative_links_and_explicit_company() -> None:
    vacancy = WeWorkRemotelyCollector().normalize_job({
        "title": "Engineer: Platform", "company": "Example", "link": "/remote-jobs/example",
    })
    assert vacancy.title == "Engineer: Platform"
    assert vacancy.company == "Example"
    assert vacancy.external_id == "https://weworkremotely.com/remote-jobs/example"


@pytest.mark.parametrize("raw", [{}, {"title": "Example: Engineer"}, {"guid": "1"},
                                 {"guid": "1", "title": "Example: "}])
def test_invalid_items_are_rejected(raw: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        WeWorkRemotelyCollector().normalize_job(raw)


@pytest.mark.parametrize("content", [
    b"not XML", b"<html><body>Access denied</body></html>", b"<rss/>",
    b'<!DOCTYPE rss [<!ENTITY a "abc">]><rss><channel/></rss>',
])
def test_invalid_rss(content: bytes) -> None:
    with pytest.raises(CollectorError):
        parse_rss(content)


def test_empty_feed_and_namespaced_rss() -> None:
    assert parse_rss(b"<rss><channel><title>Feed</title></channel></rss>") == []
    records = parse_rss(b'<rss xmlns="urn:example"><channel><item><title>Role</title><guid>1</guid></item></channel></rss>')
    assert records == [{"title": "Role", "guid": "1", "id": "1"}]


def test_nested_description_markup() -> None:
    records = parse_rss(b"<rss><channel><item><description><p>Python</p><p>RAG</p></description></item></channel></rss>")
    vacancy = WeWorkRemotelyCollector().normalize_job({**records[0], "title": "Role", "guid": "1"})
    assert vacancy.description == "Python RAG"


def test_rss_dates() -> None:
    assert parse_rss_date("2026-10-02T12:30:00+02:00") == datetime(2026, 10, 2, 10, 30, tzinfo=UTC)
    assert parse_rss_date("Fri, 02 Oct 2026 10:30:00") == datetime(2026, 10, 2, 10, 30, tzinfo=UTC)
    assert parse_rss_date("invalid") is None
    assert parse_rss_date(None) is None


@pytest.mark.parametrize("status", [403, 429, 503])
def test_http_failure(status: int) -> None:
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(status))) as client:
        collector = WeWorkRemotelyCollector(client=client)
        with pytest.raises(CollectorError):
            collector.fetch_jobs()
        assert collector.fetch_errors == 1


def test_timeout() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("simulated timeout", request=request)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(CollectorError):
            WeWorkRemotelyCollector(client=client).fetch_jobs()


def test_overlapping_feeds_and_repeated_collection(wwr_feed: bytes, repository: VacancyRepository) -> None:
    settings = Settings(wwr_rss_feeds=(DEFAULT_WWR_RSS_FEED, CATEGORY_FEED))
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=wwr_feed))) as client:
        collector = WeWorkRemotelyCollector(settings, client)
        first = collect_vacancies([collector], repository)[0]
        second = collect_vacancies([collector], repository)[0]
    assert (first.fetched, first.added, first.duplicates, first.errors) == (4, 2, 2, 0)
    assert (second.added, second.duplicates, second.errors) == (0, 4, 0)
    assert repository.count() == 2
    assert repository.count_ai_related() == 1
    assert "OpenAI" in repository.get_ai_related()[0].skills


def test_partial_feed_failure_is_counted(wwr_feed: bytes, repository: VacancyRepository) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503) if str(request.url) == CATEGORY_FEED else httpx.Response(200, content=wwr_feed)

    settings = Settings(wwr_rss_feeds=(CATEGORY_FEED, DEFAULT_WWR_RSS_FEED))
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        collector = WeWorkRemotelyCollector(settings, client)
        result = collect_vacancies([collector], repository)[0]
        assert (result.added, result.errors) == (2, 1)
        # Error counts reset when the same collector is fetched again.
        assert collect_vacancies([collector], repository)[0].errors == 1


def test_all_feed_failures_do_not_block_other_sources(repository: VacancyRepository,
                                                     remotive_job: dict[str, Any],
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(wwr_rss_feeds=(DEFAULT_WWR_RSS_FEED, CATEGORY_FEED))
    monkeypatch.setattr(RemotiveCollector, "fetch_jobs", lambda self: [remotive_job])
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(503))) as client:
        results = collect_vacancies([WeWorkRemotelyCollector(settings, client), RemotiveCollector()], repository)
    assert results[0].errors == 2
    assert results[1].added == 1


def test_malformed_item_does_not_block_valid_items(wwr_feed: bytes, repository: VacancyRepository) -> None:
    malformed = wwr_feed.replace(b"</channel>", b"<item><title>Missing identity</title></item></channel>")
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=malformed))) as client:
        result = collect_vacancies([WeWorkRemotelyCollector(client=client)], repository)[0]
    assert (result.fetched, result.added, result.errors) == (3, 2, 1)
