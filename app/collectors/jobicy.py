"""Jobicy's public remote jobs feed with cursor pagination."""

from typing import Any
from urllib.parse import urlencode

from app.collectors.base import BaseCollector
from app.collectors.helpers import employment_type, fetch_json_pages, string_list
from app.models.vacancy import Vacancy
from app.services.normalizer import clean_description, parse_date, salary_range, text


class JobicyCollector(BaseCollector):
    source = "jobicy"
    endpoint = "https://jobicy.com/api/v2/remote-jobs"

    def fetch_jobs(self) -> list[dict[str, Any]]:
        self.fetch_errors = 0

        def next_url(payload: dict[str, Any], _page: int) -> str | None:
            cursor = text(payload.get("nextCursor"))
            if not cursor or payload.get("hasMore") is False:
                return None
            return self.endpoint + "?" + urlencode({"count": 200, "cursor": cursor})

        return fetch_json_pages(self, self.endpoint + "?count=200", "jobs", next_url)

    def normalize_job(self, raw_job: dict[str, Any]) -> Vacancy:
        types = string_list(raw_job.get("jobType"))
        industries = string_list(raw_job.get("jobIndustry"))
        minimum, maximum = salary_range(raw_job.get("salaryMin"), raw_job.get("salaryMax"))
        return Vacancy(
            external_id=text(raw_job.get("id")), source=self.source,
            source_url=text(raw_job.get("url")), title=clean_description(raw_job.get("jobTitle")),
            company=text(raw_job.get("companyName")) or "Unknown",
            description=clean_description(raw_job.get("jobDescription")),
            location_raw=text(raw_job.get("jobGeo")) or None, remote_type="remote",
            employment_type=employment_type(types[0]) if types else None,
            seniority=text(raw_job.get("jobLevel")) or None,
            category=", ".join(industries) or None, tags=industries,
            salary_min=minimum, salary_max=maximum, currency=text(raw_job.get("salaryCurrency")) or None,
            published_at=parse_date(raw_job.get("pubDate")),
        )
