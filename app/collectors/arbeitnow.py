"""Arbeitnow's free public European job board API."""

from typing import Any

from app.collectors.base import BaseCollector
from app.collectors.helpers import employment_type, fetch_json_pages, string_list
from app.models.vacancy import Vacancy
from app.services.normalizer import clean_description, parse_date, seniority_from_title, text


class ArbeitnowCollector(BaseCollector):
    source = "arbeitnow"
    endpoint = "https://www.arbeitnow.com/api/job-board-api"

    def fetch_jobs(self) -> list[dict[str, Any]]:
        self.fetch_errors = 0

        def next_url(payload: dict[str, Any], _page: int) -> str | None:
            links = payload.get("links")
            if not isinstance(links, dict):
                return None
            return text(links.get("next")) or None

        return fetch_json_pages(self, self.endpoint, "data", next_url)

    def normalize_job(self, raw_job: dict[str, Any]) -> Vacancy:
        title = text(raw_job.get("title"))
        types = string_list(raw_job.get("job_types"))
        return Vacancy(
            external_id=text(raw_job.get("slug")), source=self.source,
            source_url=text(raw_job.get("url")), title=title,
            company=text(raw_job.get("company_name")) or "Unknown",
            description=clean_description(raw_job.get("description")),
            location_raw=text(raw_job.get("location")) or None,
            remote_type="remote" if raw_job.get("remote") is True else None,
            employment_type=employment_type(types[0]) if types else None,
            seniority=seniority_from_title(title), tags=string_list(raw_job.get("tags")),
            published_at=parse_date(raw_job.get("created_at")),
        )
