"""Browser workflows use temporary SQLite data, never the local research database."""

import csv
from datetime import UTC, datetime
from io import StringIO
from urllib.parse import parse_qs, urlsplit

import pytest
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.database.db import create_database, session_factory
from app.database.models import VacancyObservation
from app.main import COLLECTORS, main
from app.models.vacancy import Vacancy
from app.repositories.vacancy_repository import VacancyRepository
from app.web import create_app, safe_url


@pytest.fixture
def web_workspace(tmp_path):
    path = tmp_path / "web.db"
    engine = create_database(f"sqlite:///{path.as_posix()}")
    with session_factory(engine)() as session:
        repo = VacancyRepository(session)
        repo.upsert(Vacancy(external_id="ai/1", source="remotive", title="AI Engineer", company="Example Labs",
                            description="Build RAG in Python. <script>alert('feed')</script>",
                            role="ai-engineer", is_ai_related=True, classifier_version="test-rules",
                            classification_reasons=["AI engineering title"], remote_type="remote",
                            location_raw="Europe", skills=["Python", "PostgreSQL"],
                            published_at=datetime(2026, 10, 2, 12, tzinfo=UTC),
                            application_url="https://example.org/apply", source_url="https://example.org/job"))
        repo.upsert(Vacancy(external_id="sales", source="jobicy", title="AI Sales", company="Other Company",
                            role="ai-related", is_ai_related=True, classifier_version="test-rules",
                            remote_type="hybrid", location_raw="London",
                            skills=["Python"], published_at=datetime(2026, 10, 1, 12, tzinfo=UTC)))
        repo.upsert(Vacancy(external_id="other", source="arbeitnow", title="Accountant", company="=SUM(1,1)",
                            role="other", classifier_version="test-rules", remote_type="on_site", location_raw="Berlin"))
        repo.upsert(Vacancy(external_id="closed", source="ashby", title="Expired AI Engineer", company="Closed Labs",
                            role="ai-engineer", is_ai_related=True, classifier_version="test-rules",
                            expires_at=datetime(2000, 1, 1, tzinfo=UTC)))
        run_id = repo.begin_run("remotive", {"processing_limit": 2})
        repo.finish_run(run_id, {"fetched": 2, "added": 1, "updated": 0, "duplicates": 1, "errors": 0})
    app = create_app(engine, tuple(COLLECTORS))
    app.config["TESTING"] = True
    yield app.test_client(), engine, path
    engine.dispose()


def cards(response):
    return [card.get_text(" ", strip=True) for card in BeautifulSoup(response.data, "html.parser").select(".job-card")]


def test_default_view_and_safe_detail(web_workspace):
    client, _, _ = web_workspace
    response = client.get("/")
    assert response.status_code == 200
    assert len(cards(response)) == 1
    assert "AI Engineer" in cards(response)[0]
    soup = BeautifulSoup(response.data, "html.parser")
    link = soup.select_one(".job-card h3 a")["href"]
    assert parse_qs(urlsplit(link).query)["external_id"] == ["ai/1"]
    detail = client.get(link)
    assert detail.status_code == 200
    assert b"AI engineering title" in detail.data
    assert b"test-rules" in detail.data
    assert b"&lt;script&gt;" in detail.data
    assert b"<script>" not in detail.data
    assert b"before-update" not in detail.data
    assert b"created" in detail.data
    assert b'https://example.org/apply' in detail.data


@pytest.mark.parametrize("query, titles", [
    ({"role": "all"}, ["AI Engineer", "AI Sales", "Accountant"]),
    ({"role": "any-ai"}, ["AI Engineer", "AI Sales"]),
    ({"role": "ai-related"}, ["AI Sales"]),
    ({"role": "other"}, ["Accountant"]),
    ({"status": "expired"}, ["Expired AI Engineer"]),
    ({"role": "all", "status": "all"}, ["AI Engineer", "AI Sales", "Accountant", "Expired AI Engineer"]),
    ({"role": "all", "source": "jobicy"}, ["AI Sales"]),
    ({"role": "all", "work_arrangement": "hybrid"}, ["AI Sales"]),
    ({"role": "all", "work_arrangement": "on-site"}, ["Accountant"]),
    ({"role": "all", "location": "eUrOpE"}, ["AI Engineer"]),
    ({"role": "all", "skill": "postgres"}, ["AI Engineer"]),
    ({"role": "all", "since": "2026-10-02", "until": "2026-10-02"}, ["AI Engineer"]),
    ({"role": "all", "q": "other company"}, ["AI Sales"]),
    ({"q": "rag"}, ["AI Engineer"]),
    ({"q": "unknown phrase"}, []),
])
def test_filters_search_and_export_match(web_workspace, query, titles):
    client, _, _ = web_workspace
    response = client.get("/", query_string=query)
    assert response.status_code == 200
    actual = [card.h3.get_text(strip=True) for card in BeautifulSoup(response.data, "html.parser").select(".job-card")]
    assert set(actual) == set(titles)
    export = client.get("/export.csv", query_string=query)
    assert export.status_code == 200
    assert export.data.startswith(b"\xef\xbb\xbf")
    assert "attachment" in export.headers["Content-Disposition"]
    rows = list(csv.DictReader(StringIO(export.data.decode("utf-8-sig"))))
    assert {row["title"] for row in rows} == set(titles)
    if "Accountant" in titles:
        assert next(row for row in rows if row["title"] == "Accountant")["company"].startswith("'=SUM")


@pytest.mark.parametrize("query", [
    {"role": "invalid"}, {"source": "fake"}, {"status": "deleted"},
    {"work_arrangement": "anywhere"}, {"since": "yesterday"}, {"until": "2026-02-30"},
    {"since": "2026-10-02", "until": "2026-10-01"},
    {"until": "9999-12-31"},
    {"page": "0"}, {"page": "word"}, {"page_size": "500"}, {"q": "a" * 201},
])
def test_invalid_filters_are_reviewable_errors(web_workspace, query):
    client, _, _ = web_workspace
    for route in ("/", "/export.csv"):
        response = client.get(route, query_string=query)
        assert response.status_code == 400
        assert b"Check your filters" in response.data


def test_pagination_keeps_filters_and_export_includes_every_page(web_workspace):
    client, engine, _ = web_workspace
    with session_factory(engine)() as session:
        repo = VacancyRepository(session)
        for index in range(30):
            repo.upsert(Vacancy(external_id=f"more-{index}", source="remotive", title=f"Engineer {index:02}",
                                company="Page Labs", role="ai-engineer", is_ai_related=True,
                                skills=["Python"], location_raw="Europe"))
    query = {"source": "remotive", "skill": "python", "location": "europe", "page_size": "25"}
    response = client.get("/", query_string=query)
    assert len(cards(response)) == 25
    soup = BeautifulSoup(response.data, "html.parser")
    next_link = soup.find("a", string="Next →")["href"]
    next_query = parse_qs(urlsplit(next_link).query)
    assert next_query["source"] == ["remotive"]
    assert next_query["page"] == ["2"]
    assert len(cards(client.get(next_link))) == 6
    assert len(cards(client.get("/", query_string={**query, "page": "999"}))) == 6
    export = client.get("/export.csv", query_string={**query, "page": "2"})
    assert len(list(csv.DictReader(StringIO(export.data.decode("utf-8-sig"))))) == 31


def test_insights_activity_and_missing_pages(web_workspace):
    client, _, _ = web_workspace
    insights = client.get("/insights")
    assert insights.status_code == 200
    assert b"PostgreSQL" in insights.data
    activity = client.get("/activity")
    assert activity.status_code == 200
    assert b"limited" in activity.data
    for route in ("/missing", "/vacancy", "/vacancy?source=remotive&external_id=unknown"):
        assert client.get(route).status_code == 404


def test_browser_does_not_mutate_stored_data(web_workspace):
    client, engine, path = web_workspace
    before = path.read_bytes()
    with session_factory(engine)() as session:
        observations = list(session.scalars(select(VacancyObservation.id)))
    for route in ("/", "/insights", "/activity", "/export.csv", "/vacancy?source=remotive&external_id=ai/1"):
        assert client.get(route).status_code == 200
    assert path.read_bytes() == before
    with session_factory(engine)() as session:
        assert list(session.scalars(select(VacancyObservation.id))) == observations


def test_alias_detail_resolves_canonical_content_and_history(web_workspace):
    client, engine, _ = web_workspace
    with session_factory(engine)() as session:
        repo = VacancyRepository(session)
        canonical = repo.get_by_identity("remotive", "ai/1")
        assert canonical is not None
        repo.upsert(canonical.model_copy(update={"source": "remoteok", "external_id": "alias"}))
    response = client.get("/vacancy?source=remoteok&external_id=alias")
    assert response.status_code == 200
    assert b"AI Engineer" in response.data
    assert b"remoteok" in response.data


def test_empty_database(tmp_path):
    engine = create_database(f"sqlite:///{(tmp_path / 'empty.db').as_posix()}")
    try:
        client = create_app(engine, tuple(COLLECTORS)).test_client()
        assert b"No vacancies collected yet" in client.get("/").data
        assert b"No collection runs recorded" in client.get("/activity").data
        assert client.get("/insights").status_code == 200
        export = client.get("/export.csv")
        assert list(csv.DictReader(StringIO(export.data.decode("utf-8-sig")))) == []
    finally:
        engine.dispose()


@pytest.mark.parametrize("value", ["javascript:alert(1)", "data:text/html,hello", "//example.org", "file:///secret", "https://user:password@example.org", "https://[bad"])
def test_unsafe_feed_urls(value):
    assert safe_url(value) is None


def test_unsafe_url_not_linked_and_local_host_restriction(web_workspace):
    client, engine, _ = web_workspace
    with session_factory(engine)() as session:
        repo = VacancyRepository(session)
        job = repo.get_by_identity("remotive", "ai/1")
        assert job is not None
        repo.upsert(job.model_copy(update={"application_url": "javascript:alert(1)"}))
    response = client.get("/vacancy?source=remotive&external_id=ai/1")
    assert b'href="javascript:' not in response.data
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "script-src 'none'" in response.headers["Content-Security-Policy"]
    assert client.get("/", headers={"Host": "untrusted.example"}).status_code == 400
    assert client.post("/").status_code == 405


def test_database_failure_has_friendly_page(web_workspace, monkeypatch):
    client, _, _ = web_workspace
    def fail(*args, **kwargs):
        raise OperationalError("SELECT", {}, Exception("private database details"))
    monkeypatch.setattr(VacancyRepository, "query", fail)
    response = client.get("/")
    assert response.status_code == 503
    assert b"Database unavailable" in response.data
    assert b"private database details" not in response.data


def test_serve_cli_uses_localhost_and_does_not_apply_expiry(web_workspace, monkeypatch):
    _, _, path = web_workspace
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{path.as_posix()}")
    calls = []
    monkeypatch.setattr("flask.Flask.run", lambda self, **kwargs: calls.append(kwargs))
    def forbidden_expiry(self):
        raise AssertionError("Web startup must not update existing records")
    monkeypatch.setattr(VacancyRepository, "expire_due", forbidden_expiry)
    before = path.read_bytes()
    assert main(["serve", "--port", "8123"]) == 0
    assert path.read_bytes() == before
    assert calls == [{"host": "127.0.0.1", "port": 8123, "debug": False, "use_reloader": False}]


def test_reopening_current_database_does_not_rewrite_file(web_workspace):
    _, _, path = web_workspace
    before = path.read_bytes()
    reopened = create_database(f"sqlite:///{path.as_posix()}")
    reopened.dispose()
    assert path.read_bytes() == before


@pytest.mark.parametrize("port", ["0", "65536", "invalid"])
def test_invalid_web_port(port):
    with pytest.raises(SystemExit) as error:
        main(["serve", "--port", port])
    assert error.value.code == 2
