"""Greenhouse's public Job Board GET API; defaults to Anthropic."""

from html import unescape
from typing import Any

from app.collectors.base import BaseCollector
from app.collectors.helpers import company_board_identity, fetch_company_boards
from app.models.vacancy import Vacancy
from app.services.normalizer import clean_description, parse_date, seniority_from_title, text


class GreenhouseCollector(BaseCollector):
    source = "greenhouse"
    endpoint = "https://boards-api.greenhouse.io/v1/boards"

    def fetch_jobs(self) -> list[dict[str, Any]]:
        return fetch_company_boards(self, self.settings.greenhouse_boards, self.endpoint + "/{board}/jobs?content=true")

    def normalize_job(self, raw_job: dict[str, Any]) -> Vacancy:
        title = text(raw_job.get("title"))
        board = text(raw_job.get("_board"))
        location = raw_job.get("location")
        location = text(location.get("name")) if isinstance(location, dict) else ""
        departments = raw_job.get("departments")
        categories = [text(item.get("name")) for item in departments if isinstance(item, dict)] if isinstance(departments, list) else []
        metadata = raw_job.get("metadata")
        remote_type = None
        if isinstance(metadata, list):
            for item in metadata:
                if isinstance(item, dict) and text(item.get("name")).casefold() == "location type":
                    remote_type = {"remote": "remote", "hybrid": "hybrid", "on-site": "on_site",
                                   "onsite": "on_site"}.get(text(item.get("value")).casefold())
        return Vacancy(
            external_id=company_board_identity(raw_job), source=self.source,
            source_scope=board,
            source_url=text(raw_job.get("absolute_url")), title=title,
            company=text(raw_job.get("company_name")) or ("Anthropic" if board == "anthropic" else board) or "Unknown",
            # Greenhouse content is HTML-escaped HTML; decode before stripping tags.
            description=clean_description(unescape(text(raw_job.get("content")))),
            location_raw=location or None, remote_type=remote_type,
            category=", ".join(value for value in categories if value) or None,
            language=text(raw_job.get("language")) or None, seniority=seniority_from_title(title),
            # updated_at is not a publication date and must not be substituted.
            published_at=parse_date(raw_job.get("first_published")),
        )
