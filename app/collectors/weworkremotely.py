"""We Work Remotely RSS 2.0 feeds using the standard-library XML parser."""

import logging
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urljoin
from xml.etree import ElementTree as ET

from app.collectors.base import BaseCollector, CollectorError
from app.config.settings import DEFAULT_WWR_RSS_FEED
from app.models.vacancy import Vacancy
from app.services.normalizer import clean_description, parse_date, seniority_from_title, text

logger = logging.getLogger(__name__)


def parse_rss_date(value: Any) -> datetime | None:
    value = text(value)
    if not value:
        return None
    try:
        date = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        # Some RSS producers supply ISO dates rather than RFC 2822.
        return parse_date(value)
    return date.replace(tzinfo=UTC) if date.tzinfo is None else date.astimezone(UTC)


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_rss(content: bytes) -> list[dict[str, Any]]:
    """Reject non-RSS responses; leave item validation to batch normalization."""
    if b"<!DOCTYPE" in content.upper() or b"<!ENTITY" in content.upper():
        raise CollectorError("weworkremotely: XML document declarations are not supported")
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise CollectorError(f"weworkremotely: malformed RSS XML: {exc}") from exc
    if local_name(root.tag) != "rss":
        raise CollectorError("weworkremotely: expected an RSS document")
    channel = next((child for child in root if local_name(child.tag) == "channel"), None)
    if channel is None:
        raise CollectorError("weworkremotely: RSS channel is missing")
    records: list[dict[str, Any]] = []
    for item in channel:
        if local_name(item.tag) != "item":
            continue
        record: dict[str, Any] = {}
        for child in item:
            name = local_name(child.tag)
            if name in {"description", "encoded"}:
                # Support CDATA/escaped HTML as well as actual XML child markup.
                value = (child.text or "") + "".join(ET.tostring(node, encoding="unicode") for node in child)
            else:
                value = "".join(child.itertext())
            record[name] = value.strip()
        record["id"] = record.get("guid") or record.get("link") or ""
        records.append(record)
    return records


class WeWorkRemotelyCollector(BaseCollector):
    source = "weworkremotely"
    endpoint = DEFAULT_WWR_RSS_FEED

    def fetch_jobs(self) -> list[dict[str, Any]]:
        self.fetch_errors = 0
        records: list[dict[str, Any]] = []
        successful_feeds = 0
        for url in self.settings.wwr_rss_feeds:
            try:
                response = self._fetch_response(url, "application/rss+xml, application/xml, text/xml")
                records.extend(parse_rss(response.content))
                successful_feeds += 1
            except CollectorError:
                self.fetch_errors += 1
                logger.exception("We Work Remotely RSS feed failed: %s", url)
        if not successful_feeds:
            raise CollectorError("weworkremotely: all configured RSS feeds failed")
        # Overlapping category feeds are deduplicated by the shared repository.
        return records

    def normalize_job(self, raw_job: dict[str, Any]) -> Vacancy:
        title = clean_description(raw_job.get("title"))
        company = text(raw_job.get("company"))
        if not company and ":" in title:
            company, _, title = title.partition(":")
        link = text(raw_job.get("link"))
        guid = text(raw_job.get("guid"))
        source_url = urljoin(self.endpoint, link) if link else ""
        if not source_url and guid.startswith(("https://", "http://", "/")):
            source_url = urljoin(self.endpoint, guid)
        external_id = guid or source_url
        if external_id.startswith("/"):
            external_id = urljoin(self.endpoint, external_id)
        job_type = text(raw_job.get("type"))
        employment_types = {"full-time": "full_time", "part-time": "part_time", "contract": "contract"}
        return Vacancy(
            external_id=external_id, source=self.source, source_url=source_url,
            title=title.strip(), company=company.strip() or "Unknown",
            description=clean_description(raw_job.get("description") or raw_job.get("encoded")),
            location_raw=text(raw_job.get("region")) or None,
            country=text(raw_job.get("country")) or None,
            remote_type="remote", employment_type=employment_types.get(job_type.lower(), job_type or None),
            category=text(raw_job.get("category")) or None,
            tags=[tag.strip() for tag in text(raw_job.get("skills")).split(",") if tag.strip()],
            seniority=seniority_from_title(title), published_at=parse_rss_date(raw_job.get("pubDate")),
            expires_at=parse_rss_date(raw_job.get("expires_at")),
        )
