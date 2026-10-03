"""VacancyLens command-line entry point: python -m app.main."""

import argparse
import logging
from collections.abc import Sequence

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
from app.database.db import create_database, session_factory
from app.repositories.vacancy_repository import VacancyRepository
from app.services.analytics import AnalyticsService
from app.services.collection import CollectionResult, collect_vacancies
from app.services.skill_extractor import canonicalize_skill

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


def positive_int(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="VacancyLens 0.1: collect and analyze AI vacancies")
    commands = parser.add_subparsers(dest="command", required=True)
    collect = commands.add_parser("collect", help="Collect, enrich, and store public-feed vacancies")
    collect.add_argument("--source", choices=tuple(COLLECTORS), help="Collect one source")
    collect.add_argument("--limit", type=positive_int, help="Process at most N records per source (still fetches full feed)")
    commands.add_parser("stats", help="Display totals and top AI companies/locations")
    skills = commands.add_parser("skills", help="Rank technical skills among AI vacancies")
    skills.add_argument("--limit", type=positive_int, default=20)
    jobs = commands.add_parser("jobs", help="List stored AI-related vacancies")
    jobs.add_argument("--limit", type=positive_int, default=25)
    jobs.add_argument("--source", choices=tuple(COLLECTORS))
    jobs.add_argument("--skill", help="Filter on a canonical skill or alias, e.g. postgres")
    return parser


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
    for label in ("Fetched", "Added", "Duplicates", "Errors"):
        table.add_column(label, justify="right")
    for result in results:
        table.add_row(result.source, str(result.fetched), str(result.added), str(result.duplicates), str(result.errors))
    totals = [sum(getattr(result, name) for result in results) for name in ("fetched", "added", "duplicates", "errors")]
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
        engine = create_database(settings.database_url)
        with session_factory(engine)() as session:
            repository = VacancyRepository(session)
            if args.command == "collect":
                names = [args.source] if args.source else list(COLLECTORS)
                results = collect_vacancies([COLLECTORS[name](settings) for name in names], repository, args.limit)
                render_collection(results)
                return 1 if any(result.errors for result in results) else 0
            if args.command == "jobs":
                skill = canonicalize_skill(args.skill) if args.skill else None
                vacancies = repository.get_ai_related(source=args.source, skill=skill, limit=args.limit)
                table = Table(title="AI-related vacancies")
                for column in ("Title", "Company", "Location", "Source", "Published", "Skills"):
                    table.add_column(column, overflow="fold")
                for job in vacancies:
                    date = job.published_at.strftime("%Y-%m-%d") if job.published_at else "Unknown"
                    table.add_row(job.title, job.company, job.location_raw or "Unknown", job.source,
                                  date, ", ".join(job.skills))
                console.print(table)
                if not vacancies:
                    console.print("No matching AI vacancies. Run collect to populate the database.")
            else:
                summary = AnalyticsService(repository).summarize(limit=args.limit if args.command == "skills" else 10)
                if args.command == "skills":
                    render_counts("Top skills among AI vacancies", "Skill", summary.top_skills)
                else:
                    console.print(f"Total vacancies: {summary.total_vacancies}")
                    console.print(f"AI-related vacancies: {summary.ai_related_vacancies}")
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
