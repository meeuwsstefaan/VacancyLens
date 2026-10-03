import csv
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.collectors.ashby import AshbyCollector
from app.config.settings import Settings
from app.database.db import create_database, session_factory
from app.database.models import VacancyRecord
from app.main import main
from app.models.filters import VacancyFilters
from app.models.vacancy import Vacancy
from app.repositories.vacancy_repository import VacancyRepository
from app.services.classifier import CLASSIFIER_VERSION, classify_vacancy
from app.services.collection import collect_vacancies
from app.services.evaluation import EvaluationExample, evaluate_examples, load_examples
from app.services.exporter import export_review, export_vacancies


@pytest.mark.parametrize(("title", "description", "role"), [
    ("AI Engineer", "Build RAG tools.", "ai-engineer"),
    ("ML Engineer", "", "ai-engineer"),
    ("Machine-Learning Engineer", "", "ai-engineer"),
    ("Large Language Model Developer", "", "ai-engineer"),
    ("Software Engineer, AI Infrastructure", "", "ai-engineer"),
    ("Backend Engineer", "You will develop and deploy LLM inference services.", "ai-engineer"),
    ("Backend Engineer", "You will build integrations with OpenAI.", "ai-engineer"),
    ("Backend Engineer", "You will develop AI inference services.", "ai-engineer"),
    ("Backend Engineer", "At OpenAI, you will build budget dashboards.", "other"),
    ("Backend Engineer", "You will develop Django APIs using AI-assisted coding tools.", "other"),
    ("Account Executive, AI", "Sell our AI products.", "ai-related"),
    ("AI Sales Engineer", "You will develop LLM demos for clients.", "ai-related"),
    ("Data Scientist", "Analyze datasets.", "ai-related"),
    ("Backend Engineer", "Our company builds large language models.", "ai-related"),
    ("Finance Analyst", "About us: OpenAI. Manage budgets.", "other"),
    ("Recruiter", "We are Anthropic. Hire new staff.", "other"),
    ("Python Developer", "Django and PostgreSQL.", "other"),
    ("Backend Engineer", "No LLM development is required.", "other"),
])
def test_role_rules_and_explanations(title: str, description: str, role: str) -> None:
    result = classify_vacancy(title, description)
    assert result.role == role
    assert result.reasons
    assert result.version == CLASSIFIER_VERSION
    assert result.is_ai_related == (role != "other")


def test_updates_and_first_discovery_preserved(repository: VacancyRepository, vacancy: Vacancy) -> None:
    assert repository.upsert(vacancy) == "added"
    original = repository.get_all()[0]
    changed = vacancy.model_copy(update={"description": "Updated description", "title": "Senior AI Engineer"})
    assert repository.upsert(changed) == "updated"
    current = repository.get_all()[0]
    assert current.description == "Updated description"
    assert current.discovered_at == original.discovered_at
    assert current.updated_at is not None
    history = repository.history(vacancy.source, vacancy.external_id)
    assert [event["event"] for event in history] == ["created", "before-update", "updated"]
    assert history[1]["snapshot"]["description"] == vacancy.description
    assert repository.upsert(changed) == "duplicate"
    assert repository.history(vacancy.source, vacancy.external_id)[-1]["event"] == "seen"


def test_cross_source_identity_and_expiry(repository: VacancyRepository, vacancy: Vacancy) -> None:
    first = vacancy.model_copy(update={"expires_at": datetime.now(UTC) + timedelta(hours=1)})
    repository.upsert(first)
    second = vacancy.model_copy(update={"source": "other", "external_id": "another"})
    assert repository.upsert(second) == "duplicate"
    assert repository.count() == 1
    assert repository.exists_by_source_id("other", "another")
    assert len(repository.get_ai_related(source="other")) == 1
    repository.expire_due(datetime.now(UTC) + timedelta(days=1))
    # One expired source does not expire an identity still active on another source.
    assert repository.get_all()[0].status == "active"
    assert repository.history("other", "another")[-1]["event"] == "source-expired"


def test_explicit_expiry_and_reactivation(repository: VacancyRepository, vacancy: Vacancy) -> None:
    repository.upsert(vacancy.model_copy(update={"expires_at": datetime.now(UTC) - timedelta(days=1)}))
    assert repository.get_all()[0].status == "expired"
    assert repository.get_ai_related() == []
    assert repository.expire_due() == 0  # no repeat expiry event
    repository.upsert(vacancy)
    assert repository.get_all()[0].status == "active"
    assert repository.get_all()[0].expired_at is None
    assert repository.history(vacancy.source, vacancy.external_id)[-1]["event"] == "reactivated"


@pytest.mark.parametrize("limited", [False, True])
def test_complete_board_absence_vs_limited_runs(repository: VacancyRepository, limited: bool) -> None:
    items = [{"id": "1", "title": "AI Engineer", "location": "London", "descriptionHtml": "Build RAG."}]
    payloads = iter([items, []])

    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"jobs": next(payloads)})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        collector = AshbyCollector(Settings(ashby_boards=("openai",)), client)
        collect_vacancies([collector], repository)
        collect_vacancies([collector], repository, limit=1 if limited else None)
    assert repository.get_all()[0].status == ("active" if limited else "expired")
    assert len(repository.runs()) == 2
    assert repository.runs()[0]["status"] == ("limited" if limited else "completed")


def test_board_failure_does_not_expire_jobs(repository: VacancyRepository) -> None:
    responses = iter([httpx.Response(200, json={"jobs": [{"id": "1", "title": "AI Engineer"}]}), httpx.Response(503)])
    with httpx.Client(transport=httpx.MockTransport(lambda request: next(responses))) as client:
        collector = AshbyCollector(Settings(ashby_boards=("openai",)), client)
        collect_vacancies([collector], repository)
        collect_vacancies([collector], repository)
    assert repository.get_all()[0].status == "active"
    assert repository.runs()[0]["status"] == "failed"


def test_fingerprint_conflict_preserves_evidence(repository: VacancyRepository, vacancy: Vacancy) -> None:
    repository.upsert(vacancy)
    other = vacancy.model_copy(update={"external_id": "2", "title": "Different role"})
    repository.upsert(other)
    assert repository.upsert(other.model_copy(update={"title": vacancy.title})) == "duplicate"
    assert repository.count() == 2
    assert repository.get_all()[1].title == "Different role"
    assert repository.history(other.source, other.external_id)[-1]["snapshot"]["title"] == vacancy.title


def test_filters_before_limit_and_unicode_location(repository: VacancyRepository, vacancy: Vacancy) -> None:
    now = datetime.now(UTC)
    repository.upsert(vacancy.model_copy(update={"role": "ai-engineer", "remote_type": "remote",
                                               "location_raw": "MÜNCHEN", "published_at": now - timedelta(days=2)}))
    repository.upsert(vacancy.model_copy(update={"external_id": "2", "role": "ai-related", "title": "AI Consultant",
                                               "remote_type": "hybrid", "published_at": now - timedelta(days=1)}))
    repository.upsert(vacancy.model_copy(update={"external_id": "3", "title": "AI Engineer US", "role": "ai-engineer",
                                               "location_raw": "US", "skills": ["Python"], "published_at": now}))
    filters = VacancyFilters(role="ai-engineer", work_arrangement="remote", location="münchen", skill="RAG",
                             published_since=now - timedelta(days=3), published_until=now - timedelta(days=1))
    matches = repository.query(filters, limit=1)
    assert [job.external_id for job in matches] == ["1"]
    assert repository.query(VacancyFilters(role="other")) == []
    assert len(repository.query(VacancyFilters(role="any-ai"))) == 3
    assert repository.query(VacancyFilters(role=None, location="%")) == []


def test_unknown_publication_dates_not_in_recent_filter(repository: VacancyRepository, vacancy: Vacancy) -> None:
    repository.upsert(vacancy.model_copy(update={"role": "ai-engineer"}))
    assert repository.query(VacancyFilters(published_since=datetime.now(UTC) - timedelta(days=30))) == []


def test_csv_export_roundtrip_and_overwrite(tmp_path: Path, vacancy: Vacancy) -> None:
    path = tmp_path / "shortlist.csv"
    export_vacancies([vacancy], path)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 1
    assert rows[0]["title"] == vacancy.title
    assert rows[0]["skills"] == "Python; RAG"
    assert "application_url" in rows[0]
    with pytest.raises(FileExistsError):
        export_vacancies([], path)
    export_vacancies([], path, overwrite=True)
    assert len(path.read_text(encoding="utf-8-sig").splitlines()) == 1


def test_csv_formula_escaping(tmp_path: Path, vacancy: Vacancy) -> None:
    path = tmp_path / "safe.csv"
    export_vacancies([vacancy.model_copy(update={"title": "=something"})], path)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        assert list(csv.DictReader(stream))[0]["title"] == "'=something"


def test_review_export_does_not_auto_label(tmp_path: Path, vacancy: Vacancy) -> None:
    path = tmp_path / "review.csv"
    export_review([vacancy], path)
    examples = load_examples(path)
    assert examples[0].expected_role is None
    assert examples[0].reviewed_by == ""
    with pytest.raises(ValueError, match="No human-reviewed"):
        evaluate_examples(examples)


def test_evaluation_false_positives_and_missed_roles() -> None:
    examples = [
        EvaluationExample(title="AI Engineer", expected_role="ai-engineer", reviewed_by="fixture", reviewed_at="2026-10-03"),
        EvaluationExample(title="Python Developer", expected_role="ai-engineer", reviewed_by="fixture", reviewed_at="2026-10-03"),
        EvaluationExample(title="AI Engineer", expected_role="other", reviewed_by="fixture", reviewed_at="2026-10-03"),
        EvaluationExample(title="AI Engineer", expected_role="ai-engineer"),
    ]
    report = evaluate_examples(examples)
    metrics = report["metrics"]["ai-engineer"]
    assert report["reviewed"] == 3
    assert report["unreviewed"] == 1
    assert metrics["precision"] == metrics["recall"] == 0.5
    assert metrics["false_positives"] == metrics["false_negatives"] == 1
    assert len(report["mistakes"]) == 2


def test_legacy_database_migration_preserves_originals(tmp_path: Path) -> None:
    path = tmp_path / "legacy.db"
    schema = (Path(__file__).parent / "fixtures/v0_1_schema.sql").read_text()
    with sqlite3.connect(path) as connection:
        connection.executescript(schema)
        connection.execute("INSERT INTO vacancies (external_id,source,source_url,fingerprint,title,company,description,"
                           "discovered_at,skills_json,is_ai_related) VALUES (?,?,?,?,?,?,?,?,?,?)",
                           ("123", "ashby", "https://jobs.example/123", "original", "Finance Analyst", "OpenAI",
                            "About us: OpenAI. Manage budgets.", "2026-10-01 10:00:00", "[]", 1))
    engine = create_database(f"sqlite:///{path.as_posix()}")
    with session_factory(engine)() as session:
        repository = VacancyRepository(session)
        assert repository.count() == 1
        job = repository.get_all()[0]
        assert job.description == "About us: OpenAI. Manage budgets."
        assert job.role == "other"
        assert not job.is_ai_related
        history = repository.history("ashby", "123")
        assert len(history) == 1
        assert history[0]["snapshot"]["is_ai_related"] is True
    engine.dispose()
    backups = list((tmp_path / "backups").glob("*.db"))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as connection:
        assert connection.execute("SELECT is_ai_related FROM vacancies").fetchone() == (1,)
    engine = create_database(f"sqlite:///{path.as_posix()}")
    with session_factory(engine)() as session:
        assert len(VacancyRepository(session).history("ashby", "123")) == 1
    engine.dispose()
    assert len(list((tmp_path / "backups").glob("*.db"))) == 1


def test_cli_filters_export_evaluate_and_history(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                capsys: Any, remotive_job: dict[str, Any]) -> None:
    from app.collectors.remotive import RemotiveCollector
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'cli.db').as_posix()}")
    monkeypatch.setattr(RemotiveCollector, "fetch_jobs", lambda self: [remotive_job])
    assert main(["collect", "--source", "remotive"]) == 0
    assert main(["jobs", "--role", "ai-engineer", "--remote", "--location", "EUROPE", "--since", "2026-09-01",
                 "--until", "2026-10-03", "--explain"]) == 0
    output = capsys.readouterr().out
    assert "Apply:" in output and "Evidence:" in output
    path = tmp_path / "shortlist.csv"
    assert main(["export", "--output", str(path)]) == 0
    assert path.exists()
    assert main(["export", "--output", str(path)]) == 1
    assert main(["history", "--source", "remotive", "--external-id", "101", "--output", str(tmp_path / "history.json")]) == 0
    assert main(["runs"]) == 0
    assert main(["reclassify"]) == 0
    assert main(["expire"]) == 0
    review = tmp_path / "review.csv"
    assert main(["review-export", "--output", str(review)]) == 0
    assert main(["evaluate", "--dataset", str(review)]) == 1
    dataset = tmp_path / "labels.json"
    dataset.write_text(json.dumps([{"title": "AI Engineer", "expected_role": "ai-engineer",
                                    "reviewed_by": "fixture", "reviewed_at": "2026-10-03"}]))
    assert main(["evaluate", "--dataset", str(dataset), "--output", str(tmp_path / "metrics.json")]) == 0


def test_invalid_cli_date_range(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'cli.db').as_posix()}")
    assert main(["jobs", "--since", "2026-10-03", "--until", "2026-10-01"]) == 1
