"""Shared filters for listing, CSV export, and review selection."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class VacancyFilters:
    role: str | None = "ai-engineer"
    source: str | None = None
    skill: str | None = None
    work_arrangement: str | None = None
    location: str | None = None
    published_since: datetime | None = None
    published_until: datetime | None = None
    status: str = "active"
