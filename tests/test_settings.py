from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy.engine import make_url

from app.config.settings import DEFAULT_WWR_RSS_FEED, PROJECT_ROOT, Settings


def test_default_database_is_project_relative(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    database = make_url(Settings().database_url).database
    assert database is not None
    assert Path(database) == PROJECT_ROOT / "data" / "vacancylens.db"


def test_environment_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setenv("HTTP_TIMEOUT", "7.5")
    monkeypatch.setenv("LOG_LEVEL", "warning")
    settings = Settings.from_env()
    assert settings.database_url == "sqlite:///:memory:"
    assert settings.http_timeout == 7.5
    assert settings.log_level == "WARNING"


@pytest.mark.parametrize("value", [0, -1, float("inf"), float("nan")])
def test_invalid_timeouts(value: float) -> None:
    with pytest.raises(ValidationError):
        Settings(http_timeout=value)


def test_non_sqlite_database_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(database_url="postgresql://localhost/jobs")


def test_configured_wwr_feeds(monkeypatch: pytest.MonkeyPatch) -> None:
    category = "https://weworkremotely.com/categories/remote-programming-jobs.rss"
    monkeypatch.setenv("WWR_RSS_FEEDS", f" {DEFAULT_WWR_RSS_FEED}, {category}, {DEFAULT_WWR_RSS_FEED} ")
    assert Settings.from_env().wwr_rss_feeds == (DEFAULT_WWR_RSS_FEED, category)


@pytest.mark.parametrize("feeds", [(), ("",), ("not a url",), ("https://example.com/feed.rss",)])
def test_invalid_wwr_feed_configuration(feeds: tuple[str, ...]) -> None:
    with pytest.raises(ValidationError):
        Settings(wwr_rss_feeds=feeds)


def test_additional_source_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLLECTION_MAX_PAGES", "5")
    monkeypatch.setenv("HIMALAYAS_SEARCH_TERMS", "LLM, AI engineer,LLM")
    monkeypatch.setenv("ASHBY_BOARDS", "openai,cohere,openai")
    monkeypatch.setenv("GREENHOUSE_BOARDS", "anthropic")
    settings = Settings.from_env()
    assert settings.collection_max_pages == 5
    assert settings.himalayas_search_terms == ("LLM", "AI engineer")
    assert settings.ashby_boards == ("openai", "cohere")


@pytest.mark.parametrize("values", [
    {"collection_max_pages": 0}, {"collection_max_pages": 51}, {"himalayas_search_terms": ()},
    {"ashby_boards": ("../../other",)}, {"greenhouse_boards": ()},
])
def test_invalid_additional_source_configuration(values: dict) -> None:
    with pytest.raises(ValidationError):
        Settings(**values)
