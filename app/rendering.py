"""Rich presentation kept separate from persistence and analytics."""

from typing import Any

from rich.console import Console
from rich.table import Table

from app.models.vacancy import Vacancy


def render_jobs(console: Console, vacancies: list[Vacancy], explain: bool = False) -> None:
    table = Table(title="Vacancies")
    table.add_column("#", justify="right", width=3)
    for column in ("Title", "Company", "Location"):
        table.add_column(column, overflow="fold")
    table.add_column("Published", width=10, no_wrap=True)
    for index, job in enumerate(vacancies, 1):
        table.add_row(str(index), job.title, job.company, job.location_raw or "Unknown",
                      job.published_at.strftime("%Y-%m-%d") if job.published_at else "Unknown")
    console.print(table)
    for index, job in enumerate(vacancies, 1):
        console.print(f"{index}. {job.title} — {job.company} [{job.source}:{job.external_id}]", soft_wrap=True)
        console.print(f"   Role: {job.role} | Work: {job.remote_type or 'Unknown'} | Status: {job.status}")
        console.print(f"   Apply: {job.application_url or 'Not supplied'}", soft_wrap=True)
        if job.source_url != job.application_url:
            console.print(f"   Source: {job.source_url}", soft_wrap=True)
        console.print(f"   Skills: {', '.join(job.skills) or 'None detected'}")
        if explain:
            for reason in job.classification_reasons:
                console.print(f"   Evidence: {reason}")
    if not vacancies:
        console.print("No matching vacancies. Try --role any-ai or --all, broaden filters, or run collect.")


def render_evaluation(console: Console, report: dict[str, Any]) -> None:
    console.print(f"Reviewed examples: {report['reviewed']}; skipped unreviewed: {report['unreviewed']}")
    console.print(f"Accuracy: {report['accuracy']:.1%}; rules: {report['classifier_version']}")
    table = Table(title="One-vs-rest classification metrics")
    for name in ("Role", "Support", "Precision", "Recall", "F1", "FP", "FN"):
        table.add_column(name)
    for role, values in report["metrics"].items():
        table.add_row(role, str(values["support"]), f"{values['precision']:.1%}", f"{values['recall']:.1%}",
                      f"{values['f1']:.1%}", str(values["false_positives"]), str(values["false_negatives"]))
    console.print(table)
    for mistake in report["mistakes"]:
        console.print(f"Mismatch: {mistake['title']} — expected {mistake['expected']}, predicted {mistake['predicted']}")
    console.print("Results describe this reviewed sample only; zero-support roles have zero metrics.")
