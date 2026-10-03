"""Additive SQLite 0.1 -> 0.2 upgrade, with a SQLite backup before schema changes."""

import json
import logging
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import Engine, Table, inspect, select
from sqlalchemy.orm import Session
from typing import cast

from app.database.models import Base, VacancyObservation, VacancyRecord, VacancySource
from app.services.classifier import classify_vacancy

logger = logging.getLogger(__name__)
SCHEMA_VERSION = 2
NEW_COLUMNS = {
    "application_url": "TEXT NOT NULL DEFAULT ''",
    "source_scope": "VARCHAR NOT NULL DEFAULT ''",
    "role": "VARCHAR NOT NULL DEFAULT 'other'",
    "classification_reasons_json": "TEXT NOT NULL DEFAULT '[]'",
    "classifier_version": "VARCHAR NOT NULL DEFAULT ''",
    "status": "VARCHAR NOT NULL DEFAULT 'active'",
    "last_seen_at": "DATETIME", "updated_at": "DATETIME",
    "expires_at": "DATETIME", "expired_at": "DATETIME",
}


def backup_database(path: Path) -> Path:
    destination = path.parent / "backups" / f"{path.stem}.pre-0.2.{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}.db"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as source, closing(sqlite3.connect(destination)) as target:
        source.backup(target)
    logger.info("Database backup created: %s", destination)
    return destination


def migrate_database(engine: Engine) -> None:
    with engine.connect() as connection:
        version = connection.exec_driver_sql("PRAGMA user_version").scalar_one()
    if version > SCHEMA_VERSION:
        raise ValueError(f"Database schema {version} is newer than this application supports")
    inspector = inspect(engine)
    missing: list[str] = []
    if inspector.has_table("vacancies"):
        existing = {column["name"] for column in inspector.get_columns("vacancies")}
        missing = [name for name in NEW_COLUMNS if name not in existing]
    if missing:
        database = engine.url.database
        if database and database != ":memory:":
            backup_database(Path(database))
        with engine.begin() as connection:
            for name in missing:
                connection.exec_driver_sql(f'ALTER TABLE vacancies ADD COLUMN "{name}" {NEW_COLUMNS[name]}')
    Base.metadata.create_all(engine)
    table = cast(Table, VacancyRecord.__table__)
    for index in table.indexes:
        index.create(engine, checkfirst=True)
    with Session(engine) as session:
        records = session.scalars(select(VacancyRecord).where(VacancyRecord.classifier_version == "")).all()
        for record in records:
            original = {column.name: getattr(record, column.name) for column in table.columns}
            session.add(VacancyObservation(
                vacancy_id=record.id, observed_at=datetime.now(UTC).replace(tzinfo=None), event="migration",
                source=record.source, external_id=record.external_id,
                reason="Original stored 0.1 record before role classification; schema backup retains the old database",
                snapshot_json=json.dumps(original, ensure_ascii=False, default=str),
            ))
            result = classify_vacancy(record.title, record.description)
            record.role = result.role
            record.is_ai_related = result.is_ai_related
            record.classification_reasons_json = json.dumps(result.reasons, ensure_ascii=False)
            record.classifier_version = result.version
            record.application_url = record.application_url or record.source_url
            record.last_seen_at = record.last_seen_at or record.discovered_at
            if record.source in {"ashby", "greenhouse"} and ":" in record.external_id:
                record.source_scope = record.external_id.split(":", 1)[0]
            alias = session.scalar(select(VacancySource).where(
                VacancySource.source == record.source, VacancySource.external_id == record.external_id))
            if alias is None:
                session.add(VacancySource(
                    vacancy_id=record.id, source=record.source, external_id=record.external_id,
                    source_scope=record.source_scope, source_url=record.source_url,
                    application_url=record.application_url, last_seen_at=record.last_seen_at,
                    expires_at=record.expires_at, status=record.status,
                ))
        session.commit()
        if records:
            logger.info("Upgraded classification for %d existing records; originals retained in history", len(records))
    if version != SCHEMA_VERSION:
        with engine.begin() as connection:
            connection.exec_driver_sql(f"PRAGMA user_version={SCHEMA_VERSION}")
