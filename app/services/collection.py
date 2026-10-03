"""Batch collection with source and record failure isolation."""

import logging
from collections.abc import Iterable
from dataclasses import dataclass

from app.collectors.base import BaseCollector
from app.repositories.vacancy_repository import VacancyRepository
from app.services.classifier import is_ai_related
from app.services.skill_extractor import extract_skills

logger = logging.getLogger(__name__)


@dataclass
class CollectionResult:
    source: str
    fetched: int = 0
    added: int = 0
    duplicates: int = 0
    errors: int = 0


def collect_vacancies(collectors: Iterable[BaseCollector], repository: VacancyRepository,
                      limit: int | None = None) -> list[CollectionResult]:
    """A limit caps processed records per source, not the HTTP feed download."""
    results: list[CollectionResult] = []
    for collector in collectors:
        result = CollectionResult(source=collector.source)
        results.append(result)
        try:
            records = collector.fetch_jobs()
        except Exception:
            # Source plugins must never stop the remaining sources.
            result.errors += max(1, collector.fetch_errors)
            logger.exception("Collector %s failed", collector.source)
            continue
        result.errors += collector.fetch_errors
        records = records if limit is None else records[:limit]
        result.fetched = len(records)
        logger.info("%s: processing %d feed records", collector.source, result.fetched)
        for index, raw_job in enumerate(records):
            identity = raw_job.get("id", "unknown") if isinstance(raw_job, dict) else "unknown"
            try:
                if not isinstance(raw_job, dict):
                    raise ValueError("Expected a dictionary vacancy record")
                vacancy = collector.normalize_job(raw_job)
                vacancy.skills = extract_skills(vacancy.title, vacancy.description)
                vacancy.is_ai_related = is_ai_related(vacancy.title, vacancy.description, vacancy.skills)
                if repository.add(vacancy):
                    result.added += 1
                else:
                    result.duplicates += 1
            except Exception:
                # Log identity/position and traceback, never silently discard records.
                repository.rollback()
                result.errors += 1
                logger.exception("Normalization/storage failure for %s record %d (id=%s)",
                                 collector.source, index, identity)
        logger.info("%s complete: fetched=%d added=%d duplicates=%d errors=%d",
                    result.source, result.fetched, result.added, result.duplicates, result.errors)
    logger.info("Collection completed: %d sources", len(results))
    return results
