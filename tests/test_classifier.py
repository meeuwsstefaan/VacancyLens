import pytest

from app.services.classifier import is_ai_related


@pytest.mark.parametrize("title", [
    "AI Engineer", "Artificial Intelligence Specialist", "Machine Learning Engineer", "ML Engineer",
    "LLM Engineer", "Generative AI Specialist", "Applied AI Researcher", "AI Developer",
    "AI Consultant", "Data Scientist", "NLP Engineer", "MLOps Engineer",
])
def test_positive_titles(title: str) -> None:
    assert is_ai_related(title, "")


@pytest.mark.parametrize("description", [
    "machine learning", "deep learning", "LLM", "RAG", "OpenAI", "Anthropic", "PyTorch",
    "TensorFlow", "Transformers", "Hugging Face", "NLP", "computer vision",
    "retrieval-augmented generation", "large language models",
])
def test_positive_descriptions(description: str) -> None:
    assert is_ai_related("Software Engineer", description)


@pytest.mark.parametrize(("title", "description"), [
    ("Backend Engineer", "Python, SQL, Docker, AWS"), ("Python Developer", "FastAPI and PostgreSQL"),
    ("Retail Manager", "Train staff and manage inventory"), ("Email Engineer", "ragtime newsletter"),
])
def test_negative_cases(title: str, description: str) -> None:
    assert not is_ai_related(title, description)
