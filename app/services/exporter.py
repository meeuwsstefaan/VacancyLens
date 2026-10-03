"""CSV/JSON artifacts with explicit overwrite behavior and Windows-friendly encoding."""

import csv
import json
from pathlib import Path
from typing import Any, TextIO

from app.models.vacancy import Vacancy


def write_json(path: Path, value: Any, overwrite: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w" if overwrite else "x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, default=str)
        stream.write("\n")


def safe_cell(value: Any) -> str:
    cell = "" if value is None else str(value)
    return "'" + cell if cell.lstrip().startswith(("=", "+", "-", "@")) else cell


def export_vacancies(vacancies: list[Vacancy], path: Path, overwrite: bool = False) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w" if overwrite else "x", encoding="utf-8-sig", newline="") as stream:
        write_vacancies_csv(vacancies, stream)
    return len(vacancies)


def write_vacancies_csv(vacancies: list[Vacancy], stream: TextIO) -> None:
    """Shared CSV format for local files and browser downloads."""
    fields = ["external_id", "source", "title", "company", "role", "status", "remote_type",
              "location_raw", "country", "city", "published_at", "discovered_at", "last_seen_at",
              "updated_at", "expires_at", "expired_at", "salary_min", "salary_max", "currency",
              "skills", "application_url", "source_url", "classifier_version", "classification_reasons"]
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    for vacancy in vacancies:
        data = vacancy.model_dump(mode="json")
        data["skills"] = "; ".join(vacancy.skills)
        data["classification_reasons"] = " | ".join(vacancy.classification_reasons)
        writer.writerow({field: safe_cell(data[field]) for field in fields})


def export_review(vacancies: list[Vacancy], path: Path, overwrite: bool = False) -> int:
    fields = ["source", "external_id", "title", "description", "source_url", "predicted_role",
              "prediction_reasons", "expected_role", "reviewed_by", "reviewed_at"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w" if overwrite else "x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for vacancy in vacancies:
            writer.writerow({key: safe_cell(value) for key, value in {
                "source": vacancy.source, "external_id": vacancy.external_id, "title": vacancy.title,
                "description": vacancy.description, "source_url": vacancy.source_url,
                "predicted_role": vacancy.role, "prediction_reasons": " | ".join(vacancy.classification_reasons),
                "expected_role": "", "reviewed_by": "", "reviewed_at": "",
            }.items()})
    return len(vacancies)
