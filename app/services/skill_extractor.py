"""Inspectable canonical skills and case-insensitive aliases."""

import re

SKILL_ALIASES: dict[str, tuple[str, ...]] = {
    "Python": (), "FastAPI": (), "Flask": (), "Django": (), "SQL": (),
    "PostgreSQL": ("postgres",), "MySQL": (), "SQLite": (), "MongoDB": (), "Redis": (),
    "OpenAI": ("open ai",), "Anthropic": (),
    "LLM": ("llms", "large language model", "large language models"),
    "Generative AI": ("genai", "gen ai", "generative artificial intelligence"),
    "RAG": ("retrieval augmented generation", "retrieval-augmented generation"),
    "Embeddings": ("embedding",),
    "Vector Database": ("vector databases", "vector db", "vector store", "vector stores"),
    "LangChain": (), "LlamaIndex": ("llama index",), "Transformers": ("transformer",),
    "Hugging Face": ("huggingface",), "PyTorch": (), "TensorFlow": (), "Keras": (),
    "scikit-learn": ("sklearn", "scikit learn"), "pandas": (), "NumPy": (), "SciPy": (),
    "Docker": (), "Kubernetes": ("k8s",), "Git": (), "GitHub": (), "GitLab": (), "Linux": (),
    "AWS": ("amazon web services",), "Azure": ("microsoft azure",),
    "GCP": ("google cloud", "google cloud platform"),
    "REST": ("restful",), "REST API": ("rest apis", "restful api", "restful apis"),
    "GraphQL": (), "Microservices": ("microservice",),
    "FAISS": (), "Chroma": ("chromadb",), "Pinecone": (), "Weaviate": (), "Qdrant": (),
    "Machine Learning": ("machine-learning",), "Deep Learning": ("deep-learning",),
    "Natural Language Processing": ("natural-language processing",), "NLP": (),
    "Computer Vision": (), "MLOps": ("ml ops",), "Data Science": (), "Data Engineering": (),
}


def phrase_pattern(phrase: str) -> str:
    return r"(?<!\w)" + r"\s+".join(re.escape(part) for part in phrase.split()) + r"(?!\w)"


SKILL_PATTERNS = {
    canonical: re.compile("|".join(phrase_pattern(alias) for alias in (canonical, *aliases)), re.I)
    for canonical, aliases in SKILL_ALIASES.items()
}


def extract_skills(title: str, description: str = "") -> list[str]:
    content = f"{title}\n{description}"
    return sorted(
        (skill for skill, pattern in SKILL_PATTERNS.items() if pattern.search(content)),
        key=str.casefold,
    )


def canonicalize_skill(value: str) -> str:
    """Canonicalize a CLI filter without treating a partial word as a skill."""
    for canonical, pattern in SKILL_PATTERNS.items():
        if pattern.fullmatch(value.strip()):
            return canonical
    return value.strip()
