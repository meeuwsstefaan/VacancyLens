from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app.collectors.weworkremotely import parse_rss
from app.database.db import create_database, session_factory
from app.models.vacancy import Vacancy
from app.repositories.vacancy_repository import VacancyRepository


@pytest.fixture
def wwr_feed() -> bytes:
    return (Path(__file__).parent / "fixtures" / "weworkremotely.rss").read_bytes()


@pytest.fixture
def wwr_job(wwr_feed: bytes) -> dict[str, Any]:
    return parse_rss(wwr_feed)[0]


@pytest.fixture
def remotive_job() -> dict[str, Any]:
    return {
        "id": 101, "title": "Senior AI Engineer", "company_name": "Example Labs",
        "description": "<p>Build <b>RAG</b> with Python &amp; OpenAI.</p><p>Use postgres.</p>",
        "url": "https://remotive.com/remote-jobs/example-101",
        "candidate_required_location": "Europe", "category": "Software Development",
        "publication_date": "2026-09-30T10:00:00", "salary": "USD 100,000 - 150,000",
        "job_type": "full_time",
    }


@pytest.fixture
def remoteok_job() -> dict[str, Any]:
    return {
        "id": "202", "position": "Machine Learning Engineer", "company": "Example AI",
        "description": "<div>Python, PyTorch and machine learning.</div>",
        "url": "https://remoteok.com/remote-jobs/example-202", "location": "Worldwide",
        "salary_min": 120000, "salary_max": 180000, "salary_currency": "USD",
        "tags": ["python", "machine learning"], "date": "2026-10-01T09:00:00Z",
    }


@pytest.fixture
def additional_source_jobs() -> dict[str, dict[str, Any]]:
    return {
        "arbeitnow": {
            "slug": "example-ai-engineer", "title": "Senior AI Engineer", "company_name": "Example Europe",
            "description": "<p>Python and PyTorch.</p>", "url": "https://www.arbeitnow.com/jobs/example",
            "location": "Berlin", "remote": True, "job_types": ["Full-Time"], "tags": ["Python"],
            "created_at": 1790935200,
        },
        "jobicy": {
            "id": 42, "jobTitle": "AI Engineer", "companyName": "Example Remote",
            "jobDescription": "<p>Build LLM tools with Python and OpenAI.</p>", "url": "https://jobicy.com/jobs/42-example",
            "jobGeo": "Europe", "jobType": ["Full-Time"], "jobIndustry": ["Engineering"],
            "jobLevel": "Senior", "salaryMin": 90000, "salaryMax": 120000, "salaryCurrency": "EUR",
            "pubDate": "2026-10-02T10:00:00Z",
        },
        "himalayas": {
            "title": "Machine Learning Engineer", "companyName": "Example ML",
            "guid": "https://himalayas.app/companies/example/jobs/ml-engineer",
            "applicationLink": "https://himalayas.app/companies/example/jobs/ml-engineer",
            "description": "<p>Machine learning in Python.</p>", "locationRestrictions": ["Germany"],
            "seniority": ["Senior"], "employmentType": "Full Time", "minSalary": 100000,
            "maxSalary": 130000, "currency": "EUR", "categories": ["Machine-Learning-Engineer"],
            "parentCategories": ["Developer"], "pubDate": 1790935200,
        },
        "ashby": {
            "id": "job-123", "_board": "openai", "title": "Senior AI Engineer",
            "descriptionHtml": "<p>Build OpenAI tools with Python.</p>", "location": "San Francisco",
            "secondaryLocations": [{"location": "New York"}], "workplaceType": "Hybrid",
            "address": {"postalAddress": {"addressCountry": "United States", "addressLocality": "San Francisco"}},
            "jobUrl": "https://jobs.ashbyhq.com/openai/job-123", "department": "Engineering",
            "employmentType": "FullTime", "publishedAt": "2026-10-02T10:00:00Z", "isListed": True,
        },
        "greenhouse": {
            "id": 123, "_board": "anthropic", "company_name": "Anthropic", "title": "AI Engineer",
            "content": "&lt;p&gt;Work on LLMs with Python &amp;amp; Anthropic.&lt;/p&gt;",
            "location": {"name": "London"}, "departments": [{"name": "Engineering"}],
            "metadata": [{"name": "Location Type", "value": "On-Site"}], "language": "en",
            "first_published": "2026-10-02T10:00:00Z", "updated_at": "2026-10-03T12:00:00Z",
            "absolute_url": "https://job-boards.greenhouse.io/anthropic/jobs/123",
        },
    }


@pytest.fixture
def vacancy() -> Vacancy:
    return Vacancy(external_id="1", source="test", title="AI Engineer", company="Example",
                   location_raw="Europe", description="Python and RAG", skills=["Python", "RAG"],
                   is_ai_related=True)


@pytest.fixture
def repository() -> Iterator[VacancyRepository]:
    engine = create_database("sqlite:///:memory:")
    with session_factory(engine)() as session:
        yield VacancyRepository(session)
    engine.dispose()
