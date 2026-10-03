import pytest

from app.services.skill_extractor import SKILL_ALIASES, canonicalize_skill, extract_skills


def test_extract_title_and_description() -> None:
    skills = extract_skills("Python / FastAPI Engineer", "Docker and PostgreSQL on AWS; PYTHON")
    assert skills == ["AWS", "Docker", "FastAPI", "PostgreSQL", "Python"]


@pytest.mark.parametrize(("alias", "canonical"), [
    ("postgres", "PostgreSQL"), ("postgresql", "PostgreSQL"), ("sklearn", "scikit-learn"),
    ("google cloud platform", "GCP"), ("retrieval augmented generation", "RAG"),
    ("large language model", "LLM"), ("large language models", "LLM"),
    ("huggingface", "Hugging Face"), ("k8s", "Kubernetes"),
])
def test_aliases(alias: str, canonical: str) -> None:
    assert extract_skills(alias) == [canonical]
    assert canonicalize_skill(alias.upper()) == canonical


@pytest.mark.parametrize("skill", list(SKILL_ALIASES))
def test_every_required_skill_is_recognized(skill: str) -> None:
    assert skill in extract_skills(skill.upper())


def test_word_boundaries() -> None:
    assert extract_skills("Pythonic ragtime Flaskish gitlabber SQLAlchemy") == []
    assert extract_skills("GitHub PostgreSQL") == ["GitHub", "PostgreSQL"]


def test_deduplication_and_order() -> None:
    assert extract_skills("postgres PostgreSQL POSTGRES", "python PYTHON") == ["PostgreSQL", "Python"]


def test_whitespace_and_punctuation() -> None:
    assert extract_skills("REST API", "Hugging\nFace; scikit-learn.") == ["Hugging Face", "REST", "REST API", "scikit-learn"]
