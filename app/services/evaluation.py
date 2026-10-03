"""Evaluate current rules against explicitly reviewed labels; no auto-labeling."""

import csv
import json
from collections import deque
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from app.services.classifier import CLASSIFIER_VERSION, classify_vacancy
from app.models.vacancy import Vacancy

ROLES = ("ai-engineer", "ai-related", "other")


def select_review_sample(vacancies: list[Vacancy], limit: int) -> list[Vacancy]:
    buckets: dict[tuple[str, str], deque[Vacancy]] = {}
    for vacancy in vacancies:
        buckets.setdefault((vacancy.role, vacancy.source), deque()).append(vacancy)
    sample: list[Vacancy] = []
    while len(sample) < limit and any(buckets.values()):
        for key in sorted(buckets):
            if buckets[key] and len(sample) < limit:
                sample.append(buckets[key].popleft())
    return sample


class EvaluationExample(BaseModel):
    title: str
    description: str = ""
    expected_role: Literal["ai-engineer", "ai-related", "other"] | None = None
    reviewed_by: str = ""
    reviewed_at: str = ""


def load_examples(path: Path) -> list[EvaluationExample]:
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        # Undo export's spreadsheet formula escaping for the exact evaluation input.
        for row in rows:
            for name in ("title", "description"):
                value = row.get(name, "")
                if value.startswith("'") and value[1:].lstrip().startswith(("=", "+", "-", "@")):
                    row[name] = value[1:]
    else:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        rows = payload.get("examples") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise ValueError("Evaluation dataset must be a JSON list/examples object or CSV with title and description")
    if any(not isinstance(row, dict) for row in rows):
        raise ValueError("Every evaluation example must be an object with title and review fields")
    return [EvaluationExample.model_validate({**row, "expected_role": row.get("expected_role") or None}) for row in rows]


def divide(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def evaluate_examples(examples: list[EvaluationExample]) -> dict[str, Any]:
    reviewed = [example for example in examples if example.expected_role and example.reviewed_by.strip() and example.reviewed_at.strip()]
    if not reviewed:
        raise ValueError("No human-reviewed labels: fill expected_role, reviewed_by, and reviewed_at before evaluating")
    confusion = {expected: {predicted: 0 for predicted in ROLES} for expected in ROLES}
    mistakes: list[dict[str, Any]] = []
    for example in reviewed:
        decision = classify_vacancy(example.title, example.description)
        expected = example.expected_role
        assert expected is not None
        confusion[expected][decision.role] += 1
        if expected != decision.role:
            mistakes.append({"title": example.title, "expected": expected, "predicted": decision.role,
                             "reasons": decision.reasons})
    metrics: dict[str, dict[str, Any]] = {}
    for role in ROLES:
        tp = confusion[role][role]
        fp = sum(confusion[expected][role] for expected in ROLES if expected != role)
        fn = sum(count for predicted, count in confusion[role].items() if predicted != role)
        precision, recall = divide(tp, tp + fp), divide(tp, tp + fn)
        metrics[role] = {"precision": precision, "recall": recall,
                         "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
                         "true_positives": tp, "false_positives": fp, "false_negatives": fn,
                         "support": sum(confusion[role].values())}
    return {"classifier_version": CLASSIFIER_VERSION, "reviewed": len(reviewed),
            "unreviewed": len(examples) - len(reviewed), "accuracy": divide(sum(confusion[r][r] for r in ROLES), len(reviewed)),
            "metrics": metrics, "confusion_matrix": confusion, "mistakes": mistakes}
