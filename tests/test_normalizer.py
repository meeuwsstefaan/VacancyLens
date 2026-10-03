from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from app.collectors.remoteok import RemoteOKCollector
from app.collectors.remotive import RemotiveCollector
from app.models.vacancy import Vacancy
from app.services.normalizer import clean_description, parse_amount, parse_date, parse_salary, salary_range


def test_remotive_normalization(remotive_job: dict[str, Any]) -> None:
    job = RemotiveCollector().normalize_job(remotive_job)
    assert job.external_id == "101"
    assert job.source == "remotive"
    assert job.title == "Senior AI Engineer"
    assert job.company == "Example Labs"
    assert job.location_raw == "Europe"
    assert job.category == "Software Development"
    assert job.country is None
    assert job.remote_type == "remote"
    assert job.employment_type == "full_time"
    assert job.seniority == "senior"
    assert job.description == "Build RAG with Python & OpenAI. Use postgres."
    assert (job.salary_min, job.salary_max, job.currency) == (100000, 150000, "USD")
    assert job.published_at == datetime(2026, 9, 30, 10, tzinfo=UTC)


def test_remoteok_normalization(remoteok_job: dict[str, Any]) -> None:
    job = RemoteOKCollector().normalize_job(remoteok_job)
    assert job.external_id == "202"
    assert job.source == "remoteok"
    assert job.company == "Example AI"
    assert job.title == "Machine Learning Engineer"
    assert job.description == "Python, PyTorch and machine learning."
    assert job.location_raw == "Worldwide"
    assert job.tags == ["machine learning", "python"]
    assert job.salary_min == 120000
    assert job.salary_max == 180000
    assert job.published_at == datetime(2026, 10, 1, 9, tzinfo=UTC)


@pytest.mark.parametrize("collector", [RemotiveCollector(), RemoteOKCollector()])
def test_missing_optional_fields(collector) -> None:
    job = collector.normalize_job({"id": 1, "title": "Developer", "position": "Developer"})
    assert job.description == ""
    assert job.company == "Unknown"
    assert job.published_at is None
    assert job.location_raw is None
    assert job.skills == []


@pytest.mark.parametrize("collector", [RemotiveCollector(), RemoteOKCollector()])
@pytest.mark.parametrize("record", [{}, {"id": 1}, {"title": "Developer"}])
def test_missing_required_fields(collector, record) -> None:
    with pytest.raises(ValidationError):
        collector.normalize_job(record)


def test_html_cleaner() -> None:
    assert clean_description("<p>A &amp; B</p><ul><li>Python</li><li>SQL</li></ul><script>bad()</script>") == "A & B Python SQL"
    assert clean_description("  plain\n text\t with &nbsp; spaces ") == "plain text with spaces"
    assert clean_description(None) == ""


def test_invalid_optional_values(remoteok_job: dict[str, Any]) -> None:
    job = RemoteOKCollector().normalize_job({**remoteok_job, "date": "invalid", "salary_min": "oops",
                                           "salary_max": "NaN", "tags": None})
    assert job.published_at is None
    assert job.salary_min is None
    assert job.salary_max is None
    assert job.tags == []


@pytest.mark.parametrize("value", ["not a date", "2026-99-99", 10**30])
def test_invalid_dates(value) -> None:
    assert parse_date(value) is None


def test_dates_normalized_to_utc() -> None:
    assert parse_date("2026-10-01T12:00:00+02:00") == datetime(2026, 10, 1, 10, tzinfo=UTC)
    assert parse_date(0) == datetime(1970, 1, 1, tzinfo=UTC)


@pytest.mark.parametrize("value", ["NaN", "inf", -1, "negotiable", 0])
def test_invalid_or_undisclosed_amounts(value) -> None:
    assert parse_amount(value) is None


def test_salary_parsing() -> None:
    assert parse_salary("EUR 90k - 120k") == (90000, 120000, "EUR")
    assert parse_salary("£50000") == (50000, 50000, "GBP")
    assert parse_salary("competitive") == (None, None, None)
    assert parse_salary("$100,000") == (100000, 100000, None)
    assert salary_range(200, 100) == (None, None)


def test_negative_salary_is_not_a_positive_amount() -> None:
    assert parse_salary("USD -100") == (None, None, "USD")
    assert parse_salary("USD 100-200") == (100, 200, "USD")


def test_model_validation() -> None:
    with pytest.raises(ValidationError):
        Vacancy(external_id="1", source="x", title="Title", salary_min=10, salary_max=5)
    with pytest.raises(ValidationError):
        Vacancy(external_id="1", source="x", title="Title", salary_min=float("nan"))
