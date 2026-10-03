"""VacancyLens command-line entry point: python -m app.main."""

import argparse
import logging
from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError
from rich.console import Console
from rich.logging import RichHandler
from rich.table import Table
from sqlalchemy.exc import SQLAlchemyError

from app.collectors.arbeitnow import ArbeitnowCollector
from app.collectors.ashby import AshbyCollector
from app.collectors.base import BaseCollector
from app.collectors.greenhouse import GreenhouseCollector
from app.collectors.himalayas import HimalayasCollector
from app.collectors.jobicy import JobicyCollector
from app.collectors.remoteok import RemoteOKCollector
from app.collectors.remotive import RemotiveCollector
from app.collectors.weworkremotely import WeWorkRemotelyCollector
from app.config.settings import Settings
from app.config.settings import PROJECT_ROOT
from app.cli_options import add_filters, filters_from_args, positive_int
from app.database.db import create_database, session_factory
from app.repositories.vacancy_repository import VacancyRepository
from app.services.analytics import AnalyticsService
from app.services.collection import CollectionResult, collect_vacancies
from app.rendering import render_evaluation, render_jobs
from app.services.evaluation import evaluate_examples, load_examples, select_review_sample
from app.services.exporter import export_review, export_vacancies, write_json

COLLECTORS: dict[str, type[BaseCollector]] = {
    "remotive": RemotiveCollector,
    "remoteok": RemoteOKCollector,
    "weworkremotely": WeWorkRemotelyCollector,
    "arbeitnow": ArbeitnowCollector,
    "jobicy": JobicyCollector,
    "himalayas": HimalayasCollector,
    "ashby": AshbyCollector,
    "greenhouse": GreenhouseCollector,
}
console = Console(markup=False)
logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="VacancyLens 0.2: collect, review, and analyze AI engineering vacancies")
    commands = parser.add_subparsers(dest="command", required=True)
    collect = commands.add_parser("collect", help="Collect, enrich, and store public-feed vacancies")
    collect.add_argument("--source", choices=tuple(COLLECTORS), help="Collect one source")
    collect.add_argument("--limit", type=positive_int, help="Process at most N records per source (still fetches full feed)")
    commands.add_parser("stats", help="Display totals and top AI companies/locations")
    serve = commands.add_parser("serve", help="Browse vacancies in a local web interface")
    serve.add_argument("--port", type=web_port, default=8000, help="Local port (default: 8000)")
    skills = commands.add_parser("skills", help="Rank technical skills among AI vacancies")
    skills.add_argument("--limit", type=positive_int, default=20)
    jobs = commands.add_parser("jobs", help="List active AI engineering vacancies (or select another role)")
    jobs.add_argument("--limit", type=positive_int, default=25)
    jobs.add_argument("--explain", action="store_true")
    add_filters(jobs, tuple(COLLECTORS))
    export = commands.add_parser("export", help="Export a filtered shortlist to CSV")
    export.add_argument("--output", type=Path, default=Path("data/vacancies.csv"))
    export.add_argument("--overwrite", action="store_true")
    export.add_argument("--limit", type=positive_int)
    add_filters(export, tuple(COLLECTORS))
    review = commands.add_parser("review-export", help="Create a stratified, unlabeled review CSV")
    review.add_argument("--output", type=Path, default=Path("data/classification_review.csv"))
    review.add_argument("--overwrite", action="store_true")
    review.add_argument("--limit", type=positive_int, default=60)
    add_filters(review, tuple(COLLECTORS), default_role=None)
    evaluation = commands.add_parser("evaluate", help="Evaluate rules against human-reviewed CSV/JSON labels")
    evaluation.add_argument("--dataset", type=Path, default=PROJECT_ROOT / "datasets/classification_baseline.json")
    evaluation.add_argument("--output", type=Path)
    evaluation.add_argument("--overwrite", action="store_true")
    commands.add_parser("reclassify", help="Reclassify stored records and preserve prior decisions in history")
    commands.add_parser("expire", help="Apply source-provided expiry dates (no age-based guessing)")
    history = commands.add_parser("history", help="Show observations and previous snapshots for a source identity")
    history.add_argument("--source", choices=tuple(COLLECTORS), required=True)
    history.add_argument("--external-id", required=True)
    history.add_argument("--output", type=Path, help="Write full snapshots to JSON")
    history.add_argument("--overwrite", action="store_true")
    runs = commands.add_parser("runs", help="Show persisted collection-run counts and status")
    runs.add_argument("--limit", type=positive_int, default=10)
    return parser


def web_port(value: str) -> int:
    port = positive_int(value)
    if port > 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def render_counts(title: str, label: str, rows: list[tuple[str, int]]) -> None:
    table = Table(title=title)
    table.add_column(label, overflow="fold")
    table.add_column("Vacancies", justify="right")
    for name, count in rows:
        table.add_row(name, str(count))
    console.print(table)


def render_collection(results: list[CollectionResult]) -> None:
    table = Table(title="Collection results")
    table.add_column("Source")
    for label in ("Fetched", "Added", "Updated", "Duplicates", "Errors"):
        table.add_column(label, justify="right")
    for result in results:
        table.add_row(result.source, str(result.fetched), str(result.added), str(result.updated), str(result.duplicates), str(result.errors))
    totals = [sum(getattr(result, name) for result in results) for name in ("fetched", "added", "updated", "duplicates", "errors")]
    table.add_row("TOTAL", *(str(value) for value in totals), style="bold")
    console.print(table)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = Settings.from_env()
    except (ValidationError, ValueError, SQLAlchemyError) as exc:
        console.print(f"Configuration error: {exc}")
        return 1
    logging.basicConfig(
        level=settings.log_level, format="%(message)s",
        handlers=[RichHandler(console=Console(stderr=True, markup=False), markup=False, show_path=False)],
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    engine = None
    try:
        if args.command == "evaluate":
            report = evaluate_examples(load_examples(args.dataset))
            render_evaluation(console, report)
            if args.output:
                write_json(args.output, report, args.overwrite)
            return 0
        engine = create_database(settings.database_url)
        if args.command == "serve":
            from app.web import create_app

            web = create_app(engine, tuple(COLLECTORS))
            console.print(f"VacancyLens web interface: http://127.0.0.1:{args.port}")
            console.print("Press Ctrl+C to stop. Collection and review remain available through the CLI.")
            web.run(host="127.0.0.1", port=args.port, debug=False, use_reloader=False)
            return 0
        with session_factory(engine)() as session:
            repository = VacancyRepository(session)
            if args.command == "collect":
                names = [args.source] if args.source else list(COLLECTORS)
                results = collect_vacancies([COLLECTORS[name](settings) for name in names], repository, args.limit)
                render_collection(results)
                return 1 if any(result.errors for result in results) else 0
            repository.expire_due()
            if args.command in {"jobs", "export", "review-export"}:
                filters = filters_from_args(args)
                vacancies = repository.query(filters, None if args.command == "review-export" else args.limit)
                if args.command == "jobs":
                    render_jobs(console, vacancies, args.explain)
                elif args.command == "export":
                    count = export_vacancies(vacancies, args.output, args.overwrite)
                    console.print(f"Exported {count} vacancies to {args.output.resolve()}")
                else:
                    sample = select_review_sample(vacancies, args.limit)
                    count = export_review(sample, args.output, args.overwrite)
                    console.print(f"Wrote {count} unlabeled examples to {args.output.resolve()}")
                    console.print("Review title and description; fill expected_role, reviewed_by, and reviewed_at, then run evaluate.")
            elif args.command == "reclassify":
                console.print(f"Reclassified {repository.reclassify()} records; prior decisions retained in history.")
            elif args.command == "expire":
                console.print("Source-provided expiry dates applied; inspect jobs --status expired or history.")
            elif args.command == "history":
                history = repository.history(args.source, args.external_id)
                if args.output:
                    write_json(args.output, history, args.overwrite)
                table = Table(title="Vacancy history")
                for column in ("Observed UTC", "Event", "Source", "Run", "Reason"):
                    table.add_column(column, overflow="fold")
                for event in history:
                    table.add_row(event["observed_at"], event["event"], event["source"], str(event["run_id"] or ""), event["reason"])
                console.print(table)
                if not history:
                    console.print("No history found for that source identity.")
            elif args.command == "runs":
                table = Table(title="Collection runs")
                for column in ("ID", "Source", "Started UTC", "Status", "Fetched", "Added", "Updated", "Duplicates", "Errors"):
                    table.add_column(column, overflow="fold")
                for run in repository.runs(args.limit):
                    table.add_row(*(str(run[name]) for name in ("id", "source", "started_at", "status", "fetched", "added", "updated", "duplicates", "errors")))
                console.print(table)
            else:
                summary = AnalyticsService(repository).summarize(limit=args.limit if args.command == "skills" else 10)
                if args.command == "skills":
                    render_counts("Top skills among AI vacancies", "Skill", summary.top_skills)
                else:
                    console.print(f"Total vacancies: {summary.total_vacancies}")
                    console.print(f"AI-related vacancies: {summary.ai_related_vacancies}")
                    render_counts("Active vacancies by role", "Role", list(summary.vacancies_by_role.items()))
                    render_counts("Vacancies by status", "Status", list(summary.vacancies_by_status.items()))
                    render_counts("Vacancies by source", "Source", list(summary.vacancies_by_source.items()))
                    render_counts("Top companies among AI vacancies", "Company", summary.top_companies)
                    render_counts("Top locations among AI vacancies", "Location", summary.top_locations)
        return 0
    except (SQLAlchemyError, OSError, ValueError) as exc:
        logger.exception("Application/database failure")
        console.print(f"VacancyLens failed: {exc}")
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
