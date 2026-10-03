"""Environment configuration with paths relative to the project root."""

import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.engine import make_url

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WWR_RSS_FEED = "https://weworkremotely.com/remote-jobs.rss"


class Settings(BaseModel):
    model_config = ConfigDict(validate_default=True)

    database_url: str = "sqlite:///data/vacancylens.db"
    http_timeout: float = Field(default=20, gt=0, allow_inf_nan=False)
    log_level: str = "INFO"
    user_agent: str = "VacancyLens/0.2 (local vacancy research; Python httpx)"
    wwr_rss_feeds: tuple[str, ...] = (DEFAULT_WWR_RSS_FEED,)
    collection_max_pages: int = Field(default=3, ge=1, le=50)
    himalayas_search_terms: tuple[str, ...] = ("AI engineer", "machine learning", "LLM")
    ashby_boards: tuple[str, ...] = ("openai", "cohere")
    greenhouse_boards: tuple[str, ...] = ("anthropic",)

    @field_validator("ashby_boards", "greenhouse_boards")
    @classmethod
    def validate_board_slugs(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        boards = tuple(dict.fromkeys(value.strip() for value in values if value.strip()))
        if not boards or any(not re.fullmatch(r"[A-Za-z0-9_-]+", board) for board in boards):
            raise ValueError("Company boards must be a nonempty list of board URL slugs")
        return boards

    @field_validator("himalayas_search_terms")
    @classmethod
    def validate_search_terms(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        terms = tuple(dict.fromkeys(value.strip() for value in values if value.strip()))
        if not terms:
            raise ValueError("HIMALAYAS_SEARCH_TERMS must contain at least one search term")
        return terms

    @field_validator("wwr_rss_feeds")
    @classmethod
    def validate_wwr_feeds(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        feeds = tuple(dict.fromkeys(value.strip() for value in values if value.strip()))
        if not feeds:
            raise ValueError("WWR_RSS_FEEDS must contain at least one RSS feed URL")
        for feed in feeds:
            url = urlsplit(feed)
            if url.scheme != "https" or url.hostname not in {"weworkremotely.com", "www.weworkremotely.com"}:
                raise ValueError("WWR_RSS_FEEDS must contain HTTPS We Work Remotely feed URLs")
            if not url.path.endswith(".rss") or url.username or url.password:
                raise ValueError("Invalid We Work Remotely RSS feed URL")
        return feeds

    @field_validator("database_url")
    @classmethod
    def resolve_sqlite_path(cls, value: str) -> str:
        url = make_url(value)
        if url.get_backend_name() != "sqlite":
            raise ValueError("VacancyLens 0.1 supports SQLite only")
        database = url.database
        if not database or database == ":memory:":
            return value
        path = Path(database)
        if not path.is_absolute():
            url = url.set(database=str(PROJECT_ROOT / path))
        return url.render_as_string(hide_password=False)

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        value = value.upper()
        if value not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("Invalid LOG_LEVEL")
        return value

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv(PROJECT_ROOT / ".env", override=False)
        return cls(
            database_url=os.getenv("DATABASE_URL", "sqlite:///data/vacancylens.db"),
            http_timeout=float(os.getenv("HTTP_TIMEOUT", "20")),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
            wwr_rss_feeds=tuple(os.getenv("WWR_RSS_FEEDS", DEFAULT_WWR_RSS_FEED).split(",")),
            collection_max_pages=int(os.getenv("COLLECTION_MAX_PAGES", "3")),
            himalayas_search_terms=tuple(os.getenv("HIMALAYAS_SEARCH_TERMS", "AI engineer,machine learning,LLM").split(",")),
            ashby_boards=tuple(os.getenv("ASHBY_BOARDS", "openai,cohere").split(",")),
            greenhouse_boards=tuple(os.getenv("GREENHOUSE_BOARDS", "anthropic").split(",")),
        )
