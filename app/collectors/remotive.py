"""Remotive's public jobs API."""

from typing import Any

from app.collectors.base import BaseCollector, CollectorError
from app.models.vacancy import Vacancy
from app.services.normalizer import clean_description, parse_date, parse_salary, seniority_from_title, text


class RemotiveCollector(BaseCollector):
    source = "remotive"
    endpoint = "https://remotive.com/api/remote-jobs"

    def fetch_jobs(self) -> list[dict[str, Any]]:
        payload = self.fetch_json()
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise CollectorError("remotive: expected a JSON object containing a jobs list")
        return payload["jobs"]

    def normalize_job(self, raw_job: dict[str, Any]) -> Vacancy:
        title = text(raw_job.get("title"))
        minimum, maximum, currency = parse_salary(raw_job.get("salary"))
        # Category is source taxonomy, not a technical skill or an AI verdict.
        return Vacancy(
            external_id=text(raw_job.get("id")), source=self.source,
            source_url=text(raw_job.get("url")), title=title,
            company=text(raw_job.get("company_name")) or "Unknown",
            description=clean_description(raw_job.get("description")),
            location_raw=text(raw_job.get("candidate_required_location")) or None,
            remote_type="remote", employment_type=text(raw_job.get("job_type")) or None,
            category=text(raw_job.get("category")) or None,
            seniority=seniority_from_title(title), published_at=parse_date(raw_job.get("publication_date")),
            salary_min=minimum, salary_max=maximum, currency=currency,
        )
