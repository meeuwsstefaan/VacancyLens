from app.models.vacancy import Vacancy
from app.repositories.vacancy_repository import VacancyRepository
from app.services.analytics import AnalyticsService


def test_empty_database(repository: VacancyRepository) -> None:
    summary = AnalyticsService(repository).summarize()
    assert summary.total_vacancies == 0
    assert summary.top_skills == []


def test_ai_analytics_and_filtering(repository: VacancyRepository, vacancy: Vacancy) -> None:
    repository.add(vacancy)
    repository.add(vacancy.model_copy(update={"external_id": "2", "company": "Another", "skills": ["Python"]}))
    repository.add(vacancy.model_copy(update={"external_id": "3", "title": "Backend Engineer", "is_ai_related": False}))
    summary = AnalyticsService(repository).summarize()
    assert summary.total_vacancies == 3
    assert summary.ai_related_vacancies == 2
    assert summary.vacancies_by_source == {"test": 3}
    assert summary.top_skills == [("Python", 2), ("RAG", 1)]
    assert summary.top_companies == [("Another", 1), ("Example", 1)]
    assert summary.top_locations == [("Europe", 2)]
    assert len(repository.get_ai_related(skill="RAG", limit=1)) == 1
    assert repository.get_ai_related(source="other") == []
