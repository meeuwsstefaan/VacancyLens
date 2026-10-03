"""Deterministic AI relevance rules; Python alone is never an AI signal."""

import re

from app.services.skill_extractor import extract_skills, phrase_pattern

AI_TITLE_INDICATORS = (
    "AI Engineer", "Artificial Intelligence", "Machine Learning Engineer", "ML Engineer",
    "LLM Engineer", "Generative AI", "Applied AI", "AI Developer", "AI Consultant",
    "Data Scientist", "NLP Engineer", "MLOps Engineer",
)
AI_SKILL_INDICATORS = frozenset({
    "Machine Learning", "Deep Learning", "LLM", "RAG", "OpenAI", "Anthropic",
    "PyTorch", "TensorFlow", "Transformers", "Hugging Face", "NLP",
    "Natural Language Processing", "Computer Vision", "Generative AI", "MLOps",
})
TITLE_PATTERN = re.compile("|".join(phrase_pattern(term) for term in AI_TITLE_INDICATORS), re.I)


def is_ai_related(title: str, description: str = "", skills: list[str] | None = None) -> bool:
    if TITLE_PATTERN.search(title):
        return True
    found_skills = extract_skills(title, description) if skills is None else skills
    return bool(AI_SKILL_INDICATORS.intersection(found_skills))
