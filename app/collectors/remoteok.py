"""Remote OK's public JSON feed, including its initial metadata record."""

from typing import Any

from app.collectors.base import BaseCollector, CollectorError
from app.models.vacancy import Vacancy
from app.services.normalizer import clean_description, parse_date, salary_range, seniority_from_title, text


class RemoteOKCollector(BaseCollector):
    source = "remoteok"
    endpoint = "https://remoteok.com/api"

    def fetch_jobs(self) -> list[dict[str, Any]]:
        payload = self.fetch_json()
        if not isinstance(payload, list):
            raise CollectorError("remoteok: expected a JSON list")
        # Metadata includes legal/last_updated fields and no vacancy identity.
        return [record for record in payload if not (
            isinstance(record, dict) and not record.get("id")
            and not record.get("position") and not record.get("title")
            and ("legal" in record or "last_updated" in record)
        )]

    def normalize_job(self, raw_job: dict[str, Any]) -> Vacancy:
        title = text(raw_job.get("position")) or text(raw_job.get("title"))
        minimum, maximum = salary_range(raw_job.get("salary_min"), raw_job.get("salary_max"))
        raw_tags = raw_job.get("tags")
        tags = [text(tag) for tag in raw_tags if text(tag)] if isinstance(raw_tags, list) else []
        return Vacancy(
            external_id=text(raw_job.get("id")), source=self.source,
            source_url=text(raw_job.get("url")) or text(raw_job.get("apply_url")),
            application_url=text(raw_job.get("apply_url")) or text(raw_job.get("url")),
            title=title, company=text(raw_job.get("company")) or "Unknown",
            description=clean_description(raw_job.get("description")),
            location_raw=text(raw_job.get("location")) or None, remote_type="remote",
            employment_type=text(raw_job.get("job_type")) or None,
            seniority=seniority_from_title(title),
            salary_min=minimum, salary_max=maximum,
            currency=text(raw_job.get("salary_currency")) or None,
            tags=tags,
            published_at=parse_date(raw_job.get("date") or raw_job.get("epoch")),
        )
