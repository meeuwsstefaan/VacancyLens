"""Stable secondary vacancy identity."""

import hashlib
import json
import re
import unicodedata

from app.models.vacancy import Vacancy


def normalize_identity(value: str | None) -> str:
    normalized = unicodedata.normalize("NFKC", value or "").casefold()
    normalized = re.sub(r"[^\w\s]", "", normalized)
    return " ".join(normalized.split())


def generate_fingerprint(company: str, title: str, location: str | None) -> str:
    components = [normalize_identity(value) for value in (company, title, location)]
    serialized = json.dumps(components, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def vacancy_fingerprint(vacancy: Vacancy) -> str:
    return generate_fingerprint(vacancy.company, vacancy.title, vacancy.location_raw)
