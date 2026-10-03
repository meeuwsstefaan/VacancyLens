"""Shared argparse filters and UTC date boundaries for list/export commands."""

import argparse
from datetime import UTC, date, datetime, timedelta

from app.models.filters import VacancyFilters
from app.services.skill_extractor import canonicalize_skill


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a positive integer") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("use YYYY-MM-DD") from exc


def add_filters(parser: argparse.ArgumentParser, sources: tuple[str, ...], default_role: str | None = "ai-engineer") -> None:
    parser.add_argument("--source", choices=sources)
    parser.add_argument("--skill", help="Canonical skill or alias")
    roles = parser.add_mutually_exclusive_group()
    roles.add_argument("--role", choices=("ai-engineer", "ai-related", "other", "any-ai"))
    roles.add_argument("--all", dest="role", action="store_const", const=None, help="Include every role category")
    parser.set_defaults(role=default_role)
    work = parser.add_mutually_exclusive_group()
    work.add_argument("--work-arrangement", choices=("remote", "hybrid", "on-site"))
    work.add_argument("--remote", dest="work_arrangement", action="store_const", const="remote")
    work.add_argument("--hybrid", dest="work_arrangement", action="store_const", const="hybrid")
    work.add_argument("--on-site", dest="work_arrangement", action="store_const", const="on-site")
    parser.add_argument("--location", help="Case-insensitive substring of source location, country, or city")
    parser.add_argument("--days", type=positive_int, help="Published within the last N days (UTC)")
    parser.add_argument("--since", type=iso_date, help="Published on/after YYYY-MM-DD (UTC)")
    parser.add_argument("--until", type=iso_date, help="Published on/before YYYY-MM-DD (UTC)")
    parser.add_argument("--status", choices=("active", "expired", "all"), default="active")


def filters_from_args(args: argparse.Namespace) -> VacancyFilters:
    since = datetime.combine(args.since, datetime.min.time(), UTC) if args.since else None
    if args.days:
        cutoff = datetime.now(UTC) - timedelta(days=args.days)
        since = max(since, cutoff) if since else cutoff
    until = datetime.combine(args.until + timedelta(days=1), datetime.min.time(), UTC) if args.until else None
    if since and until and since >= until:
        raise ValueError("Publication date range is empty: --until must not precede --since/--days")
    return VacancyFilters(role=args.role, source=args.source,
                          skill=canonicalize_skill(args.skill) if args.skill else None,
                          work_arrangement="on_site" if args.work_arrangement == "on-site" else args.work_arrangement,
                          location=args.location, published_since=since, published_until=until, status=args.status)
