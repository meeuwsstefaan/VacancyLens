from typing import Any

from app.collectors.remoteok import RemoteOKCollector
from app.collectors.remotive import RemotiveCollector
from app.repositories.vacancy_repository import VacancyRepository
from app.services.collection import collect_vacancies


def test_collection_twice(monkeypatch, repository: VacancyRepository,
                          remotive_job: dict[str, Any], remoteok_job: dict[str, Any]) -> None:
    monkeypatch.setattr(RemotiveCollector, "fetch_jobs", lambda self: [remotive_job])
    monkeypatch.setattr(RemoteOKCollector, "fetch_jobs", lambda self: [remoteok_job])
    collectors = [RemotiveCollector(), RemoteOKCollector()]
    first = collect_vacancies(collectors, repository)
    second = collect_vacancies(collectors, repository)
    assert [result.added for result in first] == [1, 1]
    assert [result.duplicates for result in second] == [1, 1]
    assert repository.count() == 2
    assert repository.count_ai_related() == 2
    assert "RAG" in repository.get_all()[0].skills


def test_source_failure_does_not_block_other_source(monkeypatch, repository: VacancyRepository,
                                                    remoteok_job: dict[str, Any]) -> None:
    def fail(self):
        raise RuntimeError("simulated source failure")

    monkeypatch.setattr(RemotiveCollector, "fetch_jobs", fail)
    monkeypatch.setattr(RemoteOKCollector, "fetch_jobs", lambda self: [remoteok_job])
    results = collect_vacancies([RemotiveCollector(), RemoteOKCollector()], repository)
    assert results[0].errors == 1
    assert results[1].added == 1


def test_malformed_record_isolated(monkeypatch, repository: VacancyRepository,
                                  remotive_job: dict[str, Any]) -> None:
    monkeypatch.setattr(RemotiveCollector, "fetch_jobs", lambda self: [None, {"id": 4}, remotive_job])
    result = collect_vacancies([RemotiveCollector()], repository)[0]
    assert result.fetched == 3
    assert result.errors == 2
    assert result.added == 1


def test_database_error_isolated(monkeypatch, repository: VacancyRepository,
                                 remotive_job: dict[str, Any]) -> None:
    from sqlalchemy.exc import OperationalError

    monkeypatch.setattr(RemotiveCollector, "fetch_jobs", lambda self: [remotive_job, remotive_job])
    original_add = repository.upsert
    attempts = 0

    def add(vacancy, run_id=None):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OperationalError("INSERT", {}, RuntimeError("simulated DB problem"))
        return original_add(vacancy, run_id)

    monkeypatch.setattr(repository, "upsert", add)
    result = collect_vacancies([RemotiveCollector()], repository)[0]
    assert result.errors == 1
    assert result.added == 1
