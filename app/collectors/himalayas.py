"""Targeted AI searches using Himalayas' public remote jobs search API."""

import logging
from typing import Any
from urllib.parse import urlencode

from app.collectors.base import BaseCollector, CollectorError
from app.collectors.helpers import employment_type, fetch_json_pages, string_list
from app.models.vacancy import Vacancy
from app.services.normalizer import clean_description, parse_date, salary_range, text

logger = logging.getLogger(__name__)


class HimalayasCollector(BaseCollector):
    source = "himalayas"
    endpoint = "https://himalayas.app/jobs/api/search"

    def fetch_jobs(self) -> list[dict[str, Any]]:
        self.fetch_errors = 0
        records: list[dict[str, Any]] = []
        successes = 0
        for term in self.settings.himalayas_search_terms:
            def page_url(page: int) -> str:
                return self.endpoint + "?" + urlencode({"q": term, "sort": "recent", "page": page})

            def next_url(payload: dict[str, Any], page: int) -> str | None:
                total = payload.get("totalCount")
                if isinstance(total, int) and page * 20 >= total:
                    return None
                if len(payload["jobs"]) < 20:
                    return None
                return page_url(page + 1)

            try:
                records.extend(fetch_json_pages(self, page_url(1), "jobs", next_url))
                successes += 1
            except CollectorError:
                logger.exception("Himalayas search failed: %s", term)
        if not successes:
            raise CollectorError("himalayas: all configured searches failed")
        return records

    def normalize_job(self, raw_job: dict[str, Any]) -> Vacancy:
        locations = string_list(raw_job.get("locationRestrictions"))
        categories = string_list(raw_job.get("categories"))
        seniority = string_list(raw_job.get("seniority"))
        minimum, maximum = salary_range(raw_job.get("minSalary"), raw_job.get("maxSalary"))
        return Vacancy(
            external_id=text(raw_job.get("guid")) or text(raw_job.get("applicationLink")), source=self.source,
            source_url=text(raw_job.get("applicationLink")) or text(raw_job.get("guid")),
            title=text(raw_job.get("title")), company=text(raw_job.get("companyName")) or "Unknown",
            description=clean_description(raw_job.get("description")),
            location_raw=", ".join(locations) or None,
            country=locations[0] if len(locations) == 1 else None, remote_type="remote",
            employment_type=employment_type(text(raw_job.get("employmentType"))),
            seniority=", ".join(seniority) or None,
            category=", ".join(string_list(raw_job.get("parentCategories"))) or None,
            tags=categories, salary_min=minimum, salary_max=maximum,
            currency=text(raw_job.get("currency")) or None, published_at=parse_date(raw_job.get("pubDate")),
            expires_at=parse_date(raw_job.get("expiryDate")),
        )
