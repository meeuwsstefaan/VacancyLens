from sqlalchemy import inspect

from app.models.vacancy import Vacancy
from app.repositories.vacancy_repository import VacancyRepository
from app.services.deduplicator import generate_fingerprint


def test_fingerprint_normalization() -> None:
    fingerprint = generate_fingerprint(" Example, Inc. ", "AI   Engineer!", "  EUROPE ")
    assert fingerprint == generate_fingerprint("example inc", "ai engineer", "Europe")
    assert len(fingerprint) == 64
    assert int(fingerprint, 16) > 0
    assert fingerprint != generate_fingerprint("Example Inc", "AI Engineer", "US")


def test_component_boundaries() -> None:
    assert generate_fingerprint("ab", "c", None) != generate_fingerprint("a", "bc", None)


def test_primary_duplicate(repository: VacancyRepository, vacancy: Vacancy) -> None:
    assert repository.add(vacancy)
    assert not repository.add(vacancy.model_copy(update={"title": "Changed title"}))
    assert repository.count() == 1


def test_secondary_cross_source_duplicate(repository: VacancyRepository, vacancy: Vacancy) -> None:
    assert repository.add(vacancy)
    duplicate = vacancy.model_copy(update={"source": "another", "external_id": "99", "company": "EXAMPLE!"})
    assert not repository.add(duplicate)
    assert repository.count() == 1


def test_distinct_location_and_repository_queries(repository: VacancyRepository, vacancy: Vacancy) -> None:
    assert repository.add(vacancy)
    other = vacancy.model_copy(update={"external_id": "2", "location_raw": "US", "is_ai_related": False})
    assert repository.add(other)
    assert repository.count_by_source() == {"test": 2}
    assert len(repository.get_ai_related()) == 1
    assert len(repository.get_all()) == 2
    assert repository.get_all()[0].discovered_at.tzinfo is not None
    assert repository.exists_by_source_id("test", "1")
    assert repository.exists_by_fingerprint(generate_fingerprint("Example", "AI Engineer", "Europe"))


def test_database_constraints_and_indexes(repository: VacancyRepository) -> None:
    inspector = inspect(repository.session.get_bind())
    unique = inspector.get_unique_constraints("vacancies")
    assert any(item["column_names"] == ["source", "external_id"] for item in unique)
    indexes = inspector.get_indexes("vacancies")
    assert any(item["column_names"] == ["fingerprint"] and item["unique"] for item in indexes)
    assert {"source", "external_id", "company", "published_at", "is_ai_related"}.issubset(
        {column for item in indexes for column in item["column_names"]})


def test_duplicate_survives_database_reopen(tmp_path, vacancy: Vacancy) -> None:
    from app.database.db import create_database, session_factory

    url = f"sqlite:///{(tmp_path / 'nested' / 'jobs.db').as_posix()}"
    for expected in (True, False):
        engine = create_database(url)
        with session_factory(engine)() as session:
            repository = VacancyRepository(session)
            assert repository.add(vacancy) is expected
            assert repository.count() == 1
        engine.dispose()
