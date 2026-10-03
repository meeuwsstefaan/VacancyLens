"""Inspectable role rules with evidence; employer names alone are not AI evidence."""

import re
from dataclasses import dataclass
from typing import Literal

from app.services.skill_extractor import extract_skills, phrase_pattern
from app.services.normalizer import clean_description

CLASSIFIER_VERSION = "0.2.0-rules1"
Role = Literal["ai-engineer", "ai-related", "other"]
AI_TITLE_INDICATORS = (
    "AI Engineer", "Artificial Intelligence", "Machine Learning Engineer", "ML Engineer",
    "LLM Engineer", "Generative AI", "Applied AI", "AI Developer", "AI Consultant",
    "Data Scientist", "NLP Engineer", "MLOps Engineer",
)
AI_SKILL_INDICATORS = frozenset({
    "Machine Learning", "Deep Learning", "LLM", "RAG", "PyTorch", "TensorFlow",
    "Transformers", "Hugging Face", "NLP", "Natural Language Processing",
    "Computer Vision", "Generative AI", "MLOps",
})
AI_TITLE_TERMS = ("AI", "ML", "LLM", "NLP", "MLOps", "Artificial Intelligence",
                  "Machine Learning", "Deep Learning", "Computer Vision", "Generative AI")
TECHNICAL_TITLE = re.compile(r"\b(?:engineer|developer|architect)\b", re.I)
COMMERCIAL_TITLE = re.compile(
    r"\b(?:sales|account executive|account manager|marketing|recruiter|recruiting|"
    r"finance|financial|legal|human resources|customer success|business development)\b", re.I,
)
AI_TITLE_PATTERN = re.compile("|".join(phrase_pattern(term) for term in AI_TITLE_TERMS), re.I)
TITLE_PATTERN = re.compile("|".join(phrase_pattern(term) for term in AI_TITLE_INDICATORS), re.I)
ACTION_PATTERN = re.compile(r"\b(?:build\w*|develop\w*|train\w*|deploy\w*|fine[- ]?tun\w*|"
                            r"implement\w*|design\w*|evaluat\w*|optimi[sz]\w*)\b", re.I)
RESPONSIBILITY_PATTERN = re.compile(r"\b(?:you(?:'ll| will)?|responsibilit\w*|duties|hands.on|"
                                    r"experience (?:with|in)|requirements?|work on)\b", re.I)
ASSISTIVE_AI_PATTERN = re.compile(r"\b(?:AI[- ]assisted|AI[- ]augmented|coding assistants?|developer productivity)\b", re.I)
NEGATION_PATTERN = re.compile(r"\b(?:no|not|without|unrelated to)\b.{0,35}\b(?:AI|LLMs?|"
                              r"machine learning|deep learning|RAG|NLP)\b", re.I)


@dataclass(frozen=True)
class Classification:
    role: Role
    reasons: list[str]
    version: str = CLASSIFIER_VERSION

    @property
    def is_ai_related(self) -> bool:
        return self.role != "other"


def classify_vacancy(title: str, description: str = "") -> Classification:
    # Legacy snapshots and review files may contain HTML; do not alter stored text.
    if "<" in description or "&" in description:
        description = clean_description(description)
    title_signal = AI_TITLE_PATTERN.search(title) or TITLE_PATTERN.search(title)
    title_topics = set(extract_skills(title)).intersection({
        "Machine Learning", "Deep Learning", "LLM", "NLP", "Natural Language Processing",
        "Computer Vision", "MLOps", "Generative AI",
    })
    has_title_evidence = bool(title_signal or title_topics)
    commercial = bool(COMMERCIAL_TITLE.search(title))
    technical = bool(TECHNICAL_TITLE.search(title)) and not commercial
    title_reason = [f"Title evidence: {title_signal.group(0)}"] if title_signal else (
        ["Title evidence: " + ", ".join(sorted(title_topics))] if title_topics else [])
    if has_title_evidence and technical:
        return Classification("ai-engineer", title_reason + ["Title identifies an engineering/development role"])
    evidence: list[str] = []
    signals: set[str] = set()
    for sentence in re.split(r"(?<=[.!?])\s+|[\n\r]+", description):
        if NEGATION_PATTERN.search(sentence):
            continue
        found = AI_SKILL_INDICATORS.intersection(extract_skills(sentence))
        signals.update(found)
        for action in ACTION_PATTERN.finditer(sentence):
            window = sentence[max(0, action.start() - 120):action.end() + 180]
            if ASSISTIVE_AI_PATTERN.search(window):
                continue
            # A generic duty at an AI employer is not necessarily AI engineering.
            model_integration = bool(re.search(r"\b(?:OpenAI|Anthropic)\b", window, re.I) and
                                     re.search(r"\b(?:integrat\w*|APIs?|SDKs?|models?)\b", window, re.I))
            ai_context = AI_SKILL_INDICATORS.intersection(extract_skills(window)) or AI_TITLE_PATTERN.search(window) or model_integration
            if ai_context and RESPONSIBILITY_PATTERN.search(window):
                evidence.append("Responsibility evidence: " + window.strip()[:300])
                break
    if technical and evidence:
        return Classification("ai-engineer", title_reason + evidence[:3])
    if has_title_evidence or signals or evidence:
        reasons = title_reason + evidence[:2]
        if signals:
            reasons.append("Description AI signals: " + ", ".join(sorted(signals, key=str.casefold)))
        reasons.append("Commercial role; not classified as AI engineering" if commercial else
                       "Insufficient engineering responsibility/title evidence for ai-engineer")
        return Classification("ai-related", reasons)
    return Classification("other", ["No substantive AI title or responsibility evidence; brand names alone do not qualify"])


def is_ai_related(title: str, description: str = "", skills: list[str] | None = None) -> bool:
    """Compatibility API. Always inspect title/description, even with supplied skills."""
    return classify_vacancy(title, description).is_ai_related
