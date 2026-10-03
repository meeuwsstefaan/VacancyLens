"""Small shared helpers for public JSON pages and company boards."""

import logging
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from app.collectors.base import BaseCollector, CollectorError
from app.services.normalizer import text

logger = logging.getLogger(__name__)


def string_list(value: Any) -> list[str]:
    return [item.strip() for item in value if isinstance(item, str) and item.strip()] if isinstance(value, list) else []


def employment_type(value: str) -> str | None:
    key = value.casefold().replace("-", "").replace("_", "").replace(" ", "")
    return {"fulltime": "full_time", "parttime": "part_time", "contract": "contract",
            "freelance": "freelance", "internship": "internship"}.get(key, value or None)


def require_jobs(payload: Any, key: str, source: str) -> list[dict[str, Any]]:
    if not isinstance(payload, dict) or not isinstance(payload.get(key), list):
        raise CollectorError(f"{source}: expected a JSON object with a {key} list")
    return payload[key]


def fetch_json_pages(collector: BaseCollector, initial_url: str, key: str,
                     next_url: Callable[[dict[str, Any], int], str | None]) -> list[dict[str, Any]]:
    """Bound requests; preserve earlier pages on failure and reject pagination loops."""
    records: list[dict[str, Any]] = []
    url: str | None = initial_url
    visited: set[str] = set()
    initial = urlsplit(initial_url)
    for page in range(1, collector.settings.collection_max_pages + 1):
        if not url:
            break
        try:
            target = urlsplit(url)
            if url in visited or (target.scheme, target.netloc) != (initial.scheme, initial.netloc):
                raise CollectorError(f"{collector.source}: invalid or repeated pagination URL")
            visited.add(url)
            payload = collector.fetch_json(url)
            jobs = require_jobs(payload, key, collector.source)
            records.extend(jobs)
            if not jobs:
                break
            url = next_url(payload, page)
        except CollectorError:
            collector.fetch_errors += 1
            logger.exception("%s failed on page %d (%s)", collector.source, page, url)
            if page == 1:
                raise
            break
    else:
        if url:
            logger.info("%s reached COLLECTION_MAX_PAGES=%d; more records may be available",
                        collector.source, collector.settings.collection_max_pages)
    return records


def fetch_company_boards(collector: BaseCollector, boards: tuple[str, ...],
                         url_template: str) -> list[dict[str, Any]]:
    collector.fetch_errors = 0
    records: list[dict[str, Any]] = []
    successes = 0
    complete_boards: list[str] = []
    collector.authoritative_scopes = ()
    for board in boards:
        try:
            payload = collector.fetch_json(url_template.format(board=board))
            jobs = require_jobs(payload, "jobs", collector.source)
            records.extend({**record, "_board": board} if isinstance(record, dict) else record for record in jobs)
            successes += 1
            complete_boards.append(board)
        except CollectorError:
            collector.fetch_errors += 1
            logger.exception("%s company board failed: %s", collector.source, board)
    if not successes:
        raise CollectorError(f"{collector.source}: all configured company boards failed")
    collector.authoritative_scopes = tuple(complete_boards)
    return records


def company_board_identity(raw_job: dict[str, Any]) -> str:
    board, identifier = text(raw_job.get("_board")), text(raw_job.get("id"))
    # Never turn an absent job ID into a seemingly valid board-only identity.
    return f"{board}:{identifier}" if board and identifier else identifier
