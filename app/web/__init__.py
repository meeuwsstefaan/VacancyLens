"""Local, read-only browser interface over the existing repository."""

import argparse
from collections.abc import Sequence
from dataclasses import dataclass
from io import StringIO
from math import ceil
from urllib.parse import urlsplit

from flask import Flask, Response, abort, render_template, request, url_for
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.datastructures import MultiDict

from app.cli_options import filters_from_args, iso_date, positive_int
from app.database.db import session_factory
from app.models.filters import VacancyFilters
from app.models.vacancy import Vacancy
from app.repositories.vacancy_repository import VacancyRepository
from app.services.analytics import AnalyticsService
from app.services.exporter import write_vacancies_csv

ROLE_OPTIONS = (("ai-engineer", "AI engineering"), ("any-ai", "All AI roles"),
                ("ai-related", "AI related"), ("other", "Other"), ("all", "All roles"))
WORK_OPTIONS = (("", "Any arrangement"), ("remote", "Remote"), ("hybrid", "Hybrid"), ("on-site", "On-site"))
STATUS_OPTIONS = (("active", "Active"), ("expired", "Expired"), ("all", "All statuses"))


@dataclass(frozen=True)
class BrowserQuery:
    filters: VacancyFilters
    search: str
    page: int
    page_size: int


def parse_query(args: MultiDict[str, str], sources: Sequence[str]) -> BrowserQuery:
    """Validate browser input and share CLI skill/date semantics."""
    role = args.get("role", "ai-engineer")
    source = args.get("source", "")
    work = args.get("work_arrangement", "")
    status = args.get("status", "active")
    if role not in dict(ROLE_OPTIONS):
        raise ValueError("Choose a valid role category.")
    if source and source not in sources:
        raise ValueError("Choose a supported source.")
    if work not in dict(WORK_OPTIONS) or status not in dict(STATUS_OPTIONS):
        raise ValueError("Choose a valid work arrangement and status.")
    try:
        since = iso_date(args["since"]) if args.get("since") else None
        until = iso_date(args["until"]) if args.get("until") else None
        page = positive_int(args.get("page", "1"))
        size = positive_int(args.get("page_size", "25"))
    except argparse.ArgumentTypeError as exc:
        raise ValueError(str(exc)) from exc
    if size not in {25, 50, 100}:
        raise ValueError("Choose 25, 50, or 100 results per page.")
    for name in ("q", "skill", "location"):
        if len(args.get(name, "")) > 200:
            raise ValueError("Search and filter text must be 200 characters or fewer.")
    try:
        filters = filters_from_args(argparse.Namespace(
            role=None if role == "all" else role, source=source or None,
            work_arrangement=work or None, status=status,
            skill=args.get("skill", "").strip() or None,
            location=args.get("location", "").strip() or None,
            since=since, until=until, days=None,
        ))
    except OverflowError as exc:
        raise ValueError("Publication dates must be earlier than 9999-12-31.") from exc
    return BrowserQuery(filters, args.get("q", "").strip(), page, size)


def matching_jobs(repository: VacancyRepository, query: BrowserQuery) -> list[Vacancy]:
    jobs = repository.query(query.filters)
    if query.search:
        needle = query.search.casefold()
        jobs = [job for job in jobs if needle in " ".join((job.title, job.company, job.description)).casefold()]
    return jobs


def safe_url(value: str) -> str | None:
    """Feed URLs must never become executable browser links."""
    try:
        parts = urlsplit(value)
        if parts.scheme in {"https", "http"} and parts.hostname and not parts.username and not parts.password:
            return value
    except ValueError:
        pass
    return None


def create_app(engine: Engine, sources: Sequence[str]) -> Flask:
    """The caller owns the engine; each request owns a short-lived session."""
    app = Flask(__name__)
    app.config.update(TRUSTED_HOSTS=["localhost", "127.0.0.1", "[::1]"])
    sessions = session_factory(engine)
    app.jinja_env.filters["safe_url"] = safe_url
    app.jinja_env.filters["date_label"] = lambda value: value.strftime("%d %b %Y") if value else "Not supplied"

    @app.context_processor
    def common_context() -> dict:
        values = {"role": "ai-engineer", "status": "active", "page_size": "25", **request.args.to_dict()}
        return {"values": values, "role_options": ROLE_OPTIONS, "work_options": WORK_OPTIONS,
                "status_options": STATUS_OPTIONS, "sources": sources}

    def query_url(endpoint: str, **changes: str | int) -> str:
        values = request.args.to_dict()
        values.pop("page", None)
        values.update(changes)
        return url_for(endpoint, **values)

    app.jinja_env.globals["query_url"] = query_url

    @app.after_request
    def response_headers(response: Response) -> Response:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self'; script-src 'none'; "
            "img-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def index() -> str:
        query = parse_query(request.args, sources)
        with sessions() as session:
            repository = VacancyRepository(session)
            jobs = matching_jobs(repository, query)
            counts = repository.count_by_status()
            total = repository.count()
        pages = max(1, ceil(len(jobs) / query.page_size))
        page = min(query.page, pages)
        start = (page - 1) * query.page_size
        return render_template("jobs.html", jobs=jobs[start:start + query.page_size], matched=len(jobs),
                               page=page, pages=pages, start=start, total=total, counts=counts)

    @app.get("/vacancy")
    def detail() -> str:
        source, external_id = request.args.get("source", ""), request.args.get("external_id", "")
        if not source or not external_id:
            abort(404)
        with sessions() as session:
            repository = VacancyRepository(session)
            job = repository.get_by_identity(source, external_id)
            if job is None:
                abort(404)
            history = repository.history(source, external_id)
        return render_template("detail.html", job=job, history=list(reversed(history[-50:])),
                               history_total=len(history))

    @app.get("/export.csv")
    def export() -> Response:
        query = parse_query(request.args, sources)
        with sessions() as session:
            jobs = matching_jobs(VacancyRepository(session), query)
        stream = StringIO(newline="")
        write_vacancies_csv(jobs, stream)
        return Response(stream.getvalue().encode("utf-8-sig"), content_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="vacancylens-vacancies.csv"'})

    @app.get("/insights")
    def insights() -> str:
        with sessions() as session:
            summary = AnalyticsService(VacancyRepository(session)).summarize()
        return render_template("insights.html", summary=summary)

    @app.get("/activity")
    def activity() -> str:
        with sessions() as session:
            runs = VacancyRepository(session).runs(50)
        return render_template("activity.html", runs=runs)

    @app.errorhandler(ValueError)
    def invalid_input(error: ValueError) -> tuple[str, int]:
        return render_template("error.html", title="Check your filters", message=str(error)), 400

    @app.errorhandler(404)
    def missing(_error: Exception) -> tuple[str, int]:
        return render_template("error.html", title="Page not found",
                               message="This vacancy or page could not be found in your local database."), 404

    @app.errorhandler(SQLAlchemyError)
    def database_error(_error: SQLAlchemyError) -> tuple[str, int]:
        app.logger.exception("Database read failed")
        return render_template("error.html", title="Database unavailable",
                               message="The local database could not be read. Check the terminal for details."), 503

    return app
