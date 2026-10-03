"""Analytics returns plain data; the CLI owns presentation."""

from collections import Counter
from dataclasses import dataclass

from app.repositories.vacancy_repository import VacancyRepository


@dataclass(frozen=True)
class AnalyticsSummary:
    total_vacancies: int
    ai_related_vacancies: int
    vacancies_by_source: dict[str, int]
    top_skills: list[tuple[str, int]]
    top_companies: list[tuple[str, int]]
    top_locations: list[tuple[str, int]]
    vacancies_by_role: dict[str, int]
    vacancies_by_status: dict[str, int]


def rank_counts(counts: Counter[str], limit: int) -> list[tuple[str, int]]:
    return sorted(counts.items(), key=lambda pair: (-pair[1], pair[0].casefold()))[:limit]


class AnalyticsService:
    def __init__(self, repository: VacancyRepository) -> None:
        self.repository = repository

    def summarize(self, limit: int = 10) -> AnalyticsSummary:
        vacancies = self.repository.get_ai_related()
        return AnalyticsSummary(
            total_vacancies=self.repository.count(),
            ai_related_vacancies=self.repository.count_ai_related(),
            vacancies_by_source=self.repository.count_by_source(),
            top_skills=rank_counts(Counter(skill for job in vacancies for skill in set(job.skills)), limit),
            top_companies=rank_counts(Counter(job.company for job in vacancies), limit),
            top_locations=rank_counts(Counter(job.location_raw or "Unknown" for job in vacancies), limit),
            vacancies_by_role=self.repository.count_by_role(),
            vacancies_by_status=self.repository.count_by_status(),
        )
