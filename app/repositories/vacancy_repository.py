"""Database access and transaction-safe duplicate prevention."""

import json
import logging

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import VacancyRecord
from app.models.vacancy import Vacancy
from app.services.deduplicator import vacancy_fingerprint

logger = logging.getLogger(__name__)


class VacancyRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def rollback(self) -> None:
        """Restore a usable transaction after a batch-record failure."""
        self.session.rollback()

    def exists_by_source_id(self, source: str, external_id: str) -> bool:
        statement = select(VacancyRecord.id).where(
            VacancyRecord.source == source, VacancyRecord.external_id == external_id,
        ).limit(1)
        return self.session.scalar(statement) is not None

    def exists_by_fingerprint(self, fingerprint: str) -> bool:
        statement = select(VacancyRecord.id).where(VacancyRecord.fingerprint == fingerprint).limit(1)
        return self.session.scalar(statement) is not None

    def add(self, vacancy: Vacancy) -> bool:
        """Commit one vacancy; return False for either duplicate identity."""
        fingerprint = vacancy_fingerprint(vacancy)
        if self.exists_by_source_id(vacancy.source, vacancy.external_id) or self.exists_by_fingerprint(fingerprint):
            return False
        values = vacancy.model_dump(exclude={"skills", "tags"})
        # SQLite stores naive UTC; the domain model restores timezone awareness.
        for name in ("published_at", "discovered_at"):
            if values[name] is not None:
                values[name] = values[name].replace(tzinfo=None)
        record = VacancyRecord(**values, fingerprint=fingerprint, skills_json=json.dumps(vacancy.skills),
                               tags_json=json.dumps(vacancy.tags))
        try:
            self.session.add(record)
            self.session.commit()
        except IntegrityError:
            self.session.rollback()
            # A concurrent insertion can win the same unique constraint.
            if self.exists_by_source_id(vacancy.source, vacancy.external_id) or self.exists_by_fingerprint(fingerprint):
                return False
            logger.exception("Integrity error storing %s/%s", vacancy.source, vacancy.external_id)
            raise
        except Exception:
            self.session.rollback()
            logger.exception("Database problem storing %s/%s", vacancy.source, vacancy.external_id)
            raise
        return True

    @staticmethod
    def _to_vacancy(record: VacancyRecord) -> Vacancy:
        values = {name: getattr(record, name) for name in Vacancy.model_fields if name not in {"skills", "tags"}}
        return Vacancy(**values, skills=json.loads(record.skills_json), tags=json.loads(record.tags_json))

    def get_all(self) -> list[Vacancy]:
        records = self.session.scalars(select(VacancyRecord).order_by(VacancyRecord.id)).all()
        return [self._to_vacancy(record) for record in records]

    def get_ai_related(self, *, source: str | None = None, skill: str | None = None,
                       limit: int | None = None) -> list[Vacancy]:
        statement = select(VacancyRecord).where(VacancyRecord.is_ai_related.is_(True))
        if source:
            statement = statement.where(VacancyRecord.source == source.lower())
        statement = statement.order_by(VacancyRecord.published_at.desc(), VacancyRecord.id.desc())
        # Filter exact JSON skills before limiting; avoid substring matches.
        if skill is None and limit is not None:
            statement = statement.limit(limit)
        vacancies = [self._to_vacancy(record) for record in self.session.scalars(statement)]
        if skill is not None:
            vacancies = [vacancy for vacancy in vacancies if skill.casefold() in {s.casefold() for s in vacancy.skills}]
        return vacancies if limit is None else vacancies[:limit]

    def count(self) -> int:
        return self.session.scalar(select(func.count()).select_from(VacancyRecord)) or 0

    def count_ai_related(self) -> int:
        return self.session.scalar(select(func.count()).select_from(VacancyRecord).where(
            VacancyRecord.is_ai_related.is_(True))) or 0

    def count_by_source(self) -> dict[str, int]:
        rows = self.session.execute(select(VacancyRecord.source, func.count()).group_by(
            VacancyRecord.source).order_by(VacancyRecord.source))
        return dict(rows.all())
