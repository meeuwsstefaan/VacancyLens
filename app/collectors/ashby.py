"""Public Ashby company boards; defaults to OpenAI and Cohere."""

from typing import Any

from app.collectors.base import BaseCollector
from app.collectors.helpers import company_board_identity, employment_type, fetch_company_boards
from app.models.vacancy import Vacancy
from app.services.normalizer import clean_description, parse_date, seniority_from_title, text

COMPANY_NAMES = {"openai": "OpenAI", "cohere": "Cohere"}


class AshbyCollector(BaseCollector):
    source = "ashby"
    endpoint = "https://api.ashbyhq.com/posting-api/job-board"

    def fetch_jobs(self) -> list[dict[str, Any]]:
        records = fetch_company_boards(self, self.settings.ashby_boards, self.endpoint + "/{board}")
        return [record for record in records if not isinstance(record, dict) or record.get("isListed") is not False]

    def normalize_job(self, raw_job: dict[str, Any]) -> Vacancy:
        board = text(raw_job.get("_board"))
        title = text(raw_job.get("title"))
        address = raw_job.get("address")
        postal = address.get("postalAddress") if isinstance(address, dict) else None
        postal = postal if isinstance(postal, dict) else {}
        location = text(raw_job.get("location"))
        secondary = raw_job.get("secondaryLocations")
        if isinstance(secondary, list):
            alternatives = [text(item.get("location")) for item in secondary if isinstance(item, dict)]
            location = "; ".join(dict.fromkeys(value for value in [location, *alternatives] if value))
        workplace = text(raw_job.get("workplaceType")).casefold()
        remote_type = {"remote": "remote", "hybrid": "hybrid", "onsite": "on_site", "on-site": "on_site"}.get(workplace)
        if remote_type is None and raw_job.get("isRemote") is True:
            remote_type = "remote"
        return Vacancy(
            external_id=company_board_identity(raw_job), source=self.source,
            source_scope=board, application_url=text(raw_job.get("applyUrl")) or text(raw_job.get("jobUrl")),
            source_url=text(raw_job.get("jobUrl")), title=title,
            company=COMPANY_NAMES.get(board, board or "Unknown"),
            description=clean_description(raw_job.get("descriptionHtml") or raw_job.get("descriptionPlain")),
            location_raw=location or None, country=text(postal.get("addressCountry")) or None,
            city=text(postal.get("addressLocality")) or None, remote_type=remote_type,
            employment_type=employment_type(text(raw_job.get("employmentType"))),
            category=text(raw_job.get("department")) or None,
            seniority=seniority_from_title(title), published_at=parse_date(raw_job.get("publishedAt")),
        )
