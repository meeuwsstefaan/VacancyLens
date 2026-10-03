"""Collector contract and shared HTTP behavior."""

import logging
from abc import ABC, abstractmethod
from typing import Any

import httpx

from app.config.settings import Settings
from app.models.vacancy import Vacancy

logger = logging.getLogger(__name__)


class CollectorError(RuntimeError):
    """A feed could not be fetched or its top-level structure was invalid."""


class BaseCollector(ABC):
    source: str
    endpoint: str
    fetch_errors: int = 0
    authoritative_scopes: tuple[str, ...] = ()

    def __init__(self, settings: Settings | None = None, client: httpx.Client | None = None) -> None:
        self.settings = settings or Settings()
        self.client = client

    def fetch_json(self, url: str | None = None) -> Any:
        """Fetch JSON under the shared HTTP policy, including page/board URLs."""
        response = self._fetch_response(url or self.endpoint, "application/json")
        try:
            return response.json()
        except ValueError as exc:
            logger.error("Invalid JSON from %s: %s", self.source, exc)
            raise CollectorError(f"{self.source}: invalid JSON: {exc}") from exc

    def _fetch_response(self, url: str, accept: str) -> httpx.Response:
        """Shared request policy for JSON and RSS collectors."""
        logger.info("Starting collector %s", self.source)
        try:
            if self.client is not None:
                return self._request(self.client, url, accept)
            with httpx.Client(follow_redirects=True) as client:
                return self._request(client, url, accept)
        except httpx.HTTPError as exc:
            logger.error("Feed failure for %s (%s): %s", self.source, url, exc)
            raise CollectorError(f"{self.source}: {exc}") from exc

    def _request(self, client: httpx.Client, url: str, accept: str) -> httpx.Response:
        headers = {"User-Agent": self.settings.user_agent, "Accept": accept}
        response = client.get(url, headers=headers, timeout=self.settings.http_timeout)
        response.raise_for_status()
        return response

    @abstractmethod
    def fetch_jobs(self) -> list[dict[str, Any]]:
        """Return feed records; malformed individual records are logged by collection."""

    @abstractmethod
    def normalize_job(self, raw_job: dict[str, Any]) -> Vacancy:
        """Map a source record to a validated vacancy; reject missing identity/title."""
