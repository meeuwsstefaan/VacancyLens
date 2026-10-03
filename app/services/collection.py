"""Batch collection with source and record failure isolation."""

import logging
from collections.abc import Iterable
from dataclasses import dataclass

from app.collectors.base import BaseCollector
from app.repositories.vacancy_repository import VacancyRepository
from app.services.classifier import classify_vacancy
from app.services.skill_extractor import extract_skills

logger = logging.getLogger(__name__)


@dataclass
class CollectionResult:
    source: str
    fetched: int = 0
    added: int = 0
    updated: int = 0
    duplicates: int = 0
    errors: int = 0


def collect_vacancies(collectors: Iterable[BaseCollector], repository: VacancyRepository,
                      limit: int | None = None) -> list[CollectionResult]:
    """A limit caps processed records per source, not the HTTP feed download."""
    results: list[CollectionResult] = []
    for collector in collectors:
        result = CollectionResult(source=collector.source)
        results.append(result)
        configuration = collector.settings.model_dump(mode="json", include={
            "collection_max_pages", "himalayas_search_terms", "ashby_boards", "greenhouse_boards", "wwr_rss_feeds"})
        run_id = repository.begin_run(collector.source, {**configuration, "processing_limit": limit})
        observed_ids: set[str] = set()
        try:
            records = collector.fetch_jobs()
        except Exception:
            # Source plugins must never stop the remaining sources.
            result.errors += max(1, collector.fetch_errors)
            logger.exception("Collector %s failed", collector.source)
            repository.finish_run(run_id, {"fetched": 0, "added": 0, "updated": 0, "duplicates": 0, "errors": result.errors})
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
                decision = classify_vacancy(vacancy.title, vacancy.description)
                vacancy.is_ai_related = decision.is_ai_related
                vacancy.role = decision.role
                vacancy.classification_reasons = decision.reasons
                vacancy.classifier_version = decision.version
                outcome = repository.upsert(vacancy, run_id)
                observed_ids.add(vacancy.external_id)
                if outcome == "added":
                    result.added += 1
                elif outcome == "updated":
                    result.updated += 1
                else:
                    result.duplicates += 1
            except Exception:
                # Log identity/position and traceback, never silently discard records.
                repository.rollback()
                result.errors += 1
                logger.exception("Normalization/storage failure for %s record %d (id=%s)",
                                 collector.source, index, identity)
        if limit is None and result.errors == 0:
            repository.reconcile_scopes(collector.source, collector.authoritative_scopes, observed_ids, run_id)
        repository.finish_run(run_id, {name: getattr(result, name) for name in
                                      ("fetched", "added", "updated", "duplicates", "errors")})
        logger.info("%s complete: fetched=%d added=%d updated=%d duplicates=%d errors=%d",
                    result.source, result.fetched, result.added, result.updated, result.duplicates, result.errors)
    repository.expire_due()
    logger.info("Collection completed: %d sources", len(results))
    return results
