"""Current records, all source identities, append-only observations, and run history."""

import json
import logging
from datetime import UTC, datetime
from typing import Any, Literal, cast

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import CollectionRun, VacancyObservation, VacancyRecord, VacancySource
from app.models.filters import VacancyFilters
from app.models.vacancy import Vacancy
from app.services.classifier import classify_vacancy
from app.services.deduplicator import vacancy_fingerprint

logger = logging.getLogger(__name__)
StoreResult = Literal["added", "updated", "duplicate"]
JSON_FIELDS = {"skills": "skills_json", "tags": "tags_json", "classification_reasons": "classification_reasons_json"}
MANAGED_FIELDS = {"discovered_at", "last_seen_at", "updated_at", "status", "expired_at"}


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class VacancyRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def rollback(self) -> None:
        self.session.rollback()

    def _source(self, source: str, external_id: str) -> VacancySource | None:
        return self.session.scalar(select(VacancySource).where(
            VacancySource.source == source, VacancySource.external_id == external_id))

    def exists_by_source_id(self, source: str, external_id: str) -> bool:
        if self._source(source, external_id) is not None:
            return True
        return self.session.scalar(select(VacancyRecord.id).where(
            VacancyRecord.source == source, VacancyRecord.external_id == external_id).limit(1)) is not None

    def exists_by_fingerprint(self, fingerprint: str) -> bool:
        return self.session.scalar(select(VacancyRecord.id).where(VacancyRecord.fingerprint == fingerprint).limit(1)) is not None

    @staticmethod
    def _values(vacancy: Vacancy) -> dict[str, Any]:
        values = vacancy.model_dump(exclude=set(JSON_FIELDS))
        for name, value in values.items():
            if isinstance(value, datetime):
                values[name] = value.astimezone(UTC).replace(tzinfo=None)
        for field, column in JSON_FIELDS.items():
            values[column] = json.dumps(getattr(vacancy, field), ensure_ascii=False)
        return values

    @staticmethod
    def _to_vacancy(record: VacancyRecord) -> Vacancy:
        values = {name: getattr(record, name) for name in Vacancy.model_fields if name not in JSON_FIELDS}
        values.update({field: json.loads(getattr(record, column)) for field, column in JSON_FIELDS.items()})
        return Vacancy(**values)

    def _observe(self, record: VacancyRecord, event: str, snapshot: Vacancy,
                 run_id: int | None = None, reason: str = "") -> None:
        self.session.add(VacancyObservation(
            vacancy_id=record.id, run_id=run_id, observed_at=utc_now(), event=event,
            source=snapshot.source, external_id=snapshot.external_id, reason=reason,
            snapshot_json=snapshot.model_dump_json(),
        ))

    def add(self, vacancy: Vacancy) -> bool:
        """0.1-compatible insert-only entry point; collection uses upsert for refreshes."""
        if self.exists_by_source_id(vacancy.source, vacancy.external_id) or self.exists_by_fingerprint(vacancy_fingerprint(vacancy)):
            return False
        return self.upsert(vacancy) == "added"

    def upsert(self, vacancy: Vacancy, run_id: int | None = None) -> StoreResult:
        """Refresh known identities without losing previous snapshots or first discovery."""
        now = utc_now()
        try:
            alias: VacancySource | None = self._source(vacancy.source, vacancy.external_id)
            record: VacancyRecord | None = self.session.get(VacancyRecord, alias.vacancy_id) if alias else self.session.scalar(
                select(VacancyRecord).where(VacancyRecord.source == vacancy.source,
                                           VacancyRecord.external_id == vacancy.external_id))
            fingerprint = vacancy_fingerprint(vacancy)
            if record is None:
                record = self.session.scalar(select(VacancyRecord).where(VacancyRecord.fingerprint == fingerprint))
            result: StoreResult = "duplicate"
            values = self._values(vacancy)
            if record is None:
                values.update(last_seen_at=now, status="active", expired_at=None)
                record = VacancyRecord(**values, fingerprint=fingerprint)
                self.session.add(record)
                self.session.flush()
                result = "added"
            elif record.source == vacancy.source and record.external_id == vacancy.external_id:
                old = self._to_vacancy(record)
                content = {name: value for name, value in values.items() if name not in MANAGED_FIELDS}
                changes = [name for name, value in content.items() if getattr(record, name) != value]
                collision = self.session.scalar(select(VacancyRecord.id).where(
                    VacancyRecord.fingerprint == fingerprint, VacancyRecord.id != record.id))
                if changes and collision is None:
                    self._observe(record, "before-update", old, run_id, "Changed fields: " + ", ".join(changes))
                    for name, value in content.items():
                        setattr(record, name, value)
                    record.fingerprint = fingerprint
                    record.updated_at = now
                    result = "updated"
                elif changes:
                    logger.warning("Fingerprint conflict on %s/%s; observed payload retained, canonical record preserved",
                                   vacancy.source, vacancy.external_id)
            current: VacancyRecord = cast(VacancyRecord, record)
            if alias is None:
                alias = VacancySource(vacancy_id=current.id, source=vacancy.source, external_id=vacancy.external_id,
                                      source_scope=vacancy.source_scope, source_url=vacancy.source_url,
                                      application_url=vacancy.application_url, last_seen_at=now)
                self.session.add(alias)
            observed_source: VacancySource = cast(VacancySource, alias)
            observed_source.source_scope = vacancy.source_scope
            observed_source.source_url = vacancy.source_url
            observed_source.application_url = vacancy.application_url
            observed_source.last_seen_at = now
            observed_source.expires_at = values["expires_at"]
            observed_source.status = "expired" if observed_source.expires_at is not None and observed_source.expires_at <= now else "active"
            self.session.flush()
            was_expired = current.status == "expired"
            current.last_seen_at = now
            self._sync_status(current)
            event = "created" if result == "added" else "updated" if result == "updated" else "seen"
            if was_expired and current.status == "active":
                event = "reactivated"
            self._observe(current, event, vacancy.model_copy(update={
                "discovered_at": current.discovered_at.replace(tzinfo=UTC), "last_seen_at": now.replace(tzinfo=UTC),
                "status": current.status, "expired_at": current.expired_at,
            }), run_id)
            self.session.commit()
            return result
        except Exception:
            self.session.rollback()
            logger.exception("Database problem storing %s/%s", vacancy.source, vacancy.external_id)
            raise

    def _sync_status(self, record: VacancyRecord) -> None:
        aliases = self.session.scalars(select(VacancySource).where(VacancySource.vacancy_id == record.id)).all()
        active = any(alias.status == "active" for alias in aliases)
        record.status = "active" if active else "expired"
        record.expired_at = None if active else record.expired_at or utc_now()

    def _expire_aliases(self, aliases: list[VacancySource], reason: str, run_id: int | None = None) -> int:
        affected: set[int] = set()
        for alias in aliases:
            alias.status = "expired"
            record = self.session.get(VacancyRecord, alias.vacancy_id)
            assert record is not None
            self.session.flush()
            self._sync_status(record)
            snapshot = self._to_vacancy(record).model_copy(update={
                "source": alias.source, "external_id": alias.external_id,
                "source_url": alias.source_url, "application_url": alias.application_url,
            })
            self._observe(record, "source-expired", snapshot, run_id, reason)
            affected.add(record.id)
        self.session.commit()
        return len(affected)

    def expire_due(self, now: datetime | None = None) -> int:
        cutoff = (now or datetime.now(UTC)).astimezone(UTC).replace(tzinfo=None)
        aliases = list(self.session.scalars(select(VacancySource).where(
            VacancySource.status == "active", VacancySource.expires_at.is_not(None),
            VacancySource.expires_at <= cutoff)).all())
        return self._expire_aliases(aliases, "Explicit expiry date supplied by source")

    def reconcile_scopes(self, source: str, scopes: tuple[str, ...], observed_ids: set[str], run_id: int) -> int:
        if not scopes:
            return 0
        aliases = self.session.scalars(select(VacancySource).where(
            VacancySource.source == source, VacancySource.source_scope.in_(scopes), VacancySource.status == "active")).all()
        missing = [alias for alias in aliases if alias.external_id not in observed_ids]
        return self._expire_aliases(missing, "Absent from a complete successful company-board snapshot", run_id)

    def begin_run(self, source: str, configuration: dict[str, Any] | None = None) -> int:
        run = CollectionRun(source=source, started_at=utc_now(), status="running",
                            configuration_json=json.dumps(configuration or {}, ensure_ascii=False))
        self.session.add(run)
        self.session.commit()
        return run.id

    def finish_run(self, run_id: int, counts: dict[str, int]) -> None:
        run = self.session.get(CollectionRun, run_id)
        assert run is not None
        for name, value in counts.items():
            setattr(run, name, value)
        run.completed_at = utc_now()
        run.status = "partial" if run.errors and run.fetched else "failed" if run.errors else "completed"
        if run.status == "completed" and json.loads(run.configuration_json).get("processing_limit") is not None:
            run.status = "limited"
        self.session.commit()

    def get_all(self) -> list[Vacancy]:
        return [self._to_vacancy(record) for record in self.session.scalars(select(VacancyRecord).order_by(VacancyRecord.id))]

    def get_by_identity(self, source: str, external_id: str) -> Vacancy | None:
        """Resolve canonical content through any collected source identity."""
        alias = self._source(source, external_id)
        record = self.session.get(VacancyRecord, alias.vacancy_id) if alias else self.session.scalar(
            select(VacancyRecord).where(VacancyRecord.source == source, VacancyRecord.external_id == external_id))
        return self._to_vacancy(record) if record is not None else None

    def query(self, filters: VacancyFilters, limit: int | None = None) -> list[Vacancy]:
        statement = select(VacancyRecord)
        if filters.role == "any-ai":
            statement = statement.where(VacancyRecord.is_ai_related.is_(True))
        elif filters.role:
            statement = statement.where(VacancyRecord.role == filters.role)
        if filters.status != "all":
            statement = statement.where(VacancyRecord.status == filters.status)
        if filters.source:
            ids = select(VacancySource.vacancy_id).where(VacancySource.source == filters.source.lower())
            statement = statement.where(VacancyRecord.id.in_(ids))
        if filters.work_arrangement:
            statement = statement.where(VacancyRecord.remote_type == filters.work_arrangement)
        if filters.published_since:
            statement = statement.where(VacancyRecord.published_at >= filters.published_since.astimezone(UTC).replace(tzinfo=None))
        if filters.published_until:
            statement = statement.where(VacancyRecord.published_at < filters.published_until.astimezone(UTC).replace(tzinfo=None))
        statement = statement.order_by(VacancyRecord.published_at.desc(), VacancyRecord.id.desc())
        if filters.skill is None and filters.location is None and limit is not None:
            statement = statement.limit(limit)
        vacancies = [self._to_vacancy(record) for record in self.session.scalars(statement)]
        if filters.skill:
            vacancies = [job for job in vacancies if filters.skill.casefold() in {skill.casefold() for skill in job.skills}]
        if filters.location:
            needle = filters.location.casefold()
            vacancies = [job for job in vacancies if any(needle in (value or "").casefold()
                         for value in (job.location_raw, job.country, job.city))]
        return vacancies if limit is None else vacancies[:limit]

    def get_ai_related(self, *, source: str | None = None, skill: str | None = None,
                       limit: int | None = None) -> list[Vacancy]:
        return self.query(VacancyFilters(role="any-ai", source=source, skill=skill), limit)

    def count(self) -> int:
        return self.session.scalar(select(func.count()).select_from(VacancyRecord)) or 0

    def count_ai_related(self) -> int:
        return self.session.scalar(select(func.count()).select_from(VacancyRecord).where(
            VacancyRecord.is_ai_related.is_(True), VacancyRecord.status == "active")) or 0

    def count_by_source(self) -> dict[str, int]:
        return dict(self.session.execute(select(VacancyRecord.source, func.count()).group_by(
            VacancyRecord.source).order_by(VacancyRecord.source)).all())

    def count_by_role(self) -> dict[str, int]:
        return dict(self.session.execute(select(VacancyRecord.role, func.count()).where(VacancyRecord.status == "active")
                    .group_by(VacancyRecord.role)).all())

    def count_by_status(self) -> dict[str, int]:
        return dict(self.session.execute(select(VacancyRecord.status, func.count()).group_by(VacancyRecord.status)).all())

    def history(self, source: str, external_id: str) -> list[dict[str, Any]]:
        alias = self._source(source, external_id)
        if alias is None:
            return []
        rows = self.session.scalars(select(VacancyObservation).where(VacancyObservation.vacancy_id == alias.vacancy_id)
                                    .order_by(VacancyObservation.id)).all()
        return [{"id": row.id, "run_id": row.run_id, "observed_at": row.observed_at.replace(tzinfo=UTC).isoformat(),
                 "event": row.event, "source": row.source, "external_id": row.external_id, "reason": row.reason,
                 "snapshot": json.loads(row.snapshot_json)} for row in rows]

    def runs(self, limit: int = 10) -> list[dict[str, Any]]:
        rows = self.session.scalars(select(CollectionRun).order_by(CollectionRun.id.desc()).limit(limit)).all()
        return [{column.name: getattr(row, column.name) for column in CollectionRun.__table__.columns} for row in rows]

    def reclassify(self) -> int:
        changed = 0
        for record in self.session.scalars(select(VacancyRecord)):
            decision = classify_vacancy(record.title, record.description)
            reasons = json.dumps(decision.reasons, ensure_ascii=False)
            if (record.role, record.classifier_version, record.classification_reasons_json, record.is_ai_related) != (
                    decision.role, decision.version, reasons, decision.is_ai_related):
                self._observe(record, "before-reclassify", self._to_vacancy(record), reason="Classification rules changed")
                record.role, record.is_ai_related = decision.role, decision.is_ai_related
                record.classification_reasons_json, record.classifier_version = reasons, decision.version
                self._observe(record, "reclassified", self._to_vacancy(record))
                changed += 1
        self.session.commit()
        return changed
