"""Small reusable helpers for inconsistent public-feed fields."""

import logging
import math
import re
from datetime import UTC, datetime
from html import unescape
from typing import Any

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


def text(value: Any, default: str = "") -> str:
    return str(value).strip() if isinstance(value, (str, int, float)) else default


def clean_description(value: Any) -> str:
    soup = BeautifulSoup(text(value), "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    return re.sub(r"\s+", " ", unescape(soup.get_text(separator=" "))).strip()


def parse_date(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value, UTC)
        date = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        return date.replace(tzinfo=UTC) if date.tzinfo is None else date.astimezone(UTC)
    except (ValueError, TypeError, OverflowError, OSError):
        logger.warning("Ignoring invalid publication date: %r", value)
        return None


def parse_amount(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        amount = float(str(value).replace(",", "").strip())
        if not math.isfinite(amount) or amount < 0:
            raise ValueError("Invalid salary amount")
        return amount or None  # Feed zero values mean undisclosed.
    except (ValueError, TypeError):
        logger.warning("Ignoring invalid salary amount: %r", value)
        return None


def salary_range(minimum: Any, maximum: Any) -> tuple[float | None, float | None]:
    low, high = parse_amount(minimum), parse_amount(maximum)
    if low is not None and high is not None and low > high:
        logger.warning("Ignoring reversed salary range: %r - %r", minimum, maximum)
        return None, None
    return low, high


def parse_salary(value: Any) -> tuple[float | None, float | None, str | None]:
    """Parse simple salary amounts/ranges; do not infer period or convert currencies."""
    salary = text(value)
    if not salary:
        return None, None, None
    currency_match = re.search(r"\b(USD|EUR|GBP|CAD|AUD|INR)\b", salary, re.I)
    currency = currency_match.group(1).upper() if currency_match else None
    if currency is None:
        currency = "EUR" if "€" in salary else "GBP" if "£" in salary else None
    # A bare dollar sign is ambiguous, so currency remains unknown.
    amounts = list(re.finditer(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)\s*([kK]?)(?!\w)", salary))
    negative = bool(amounts and re.search(r"-\s*$", salary[:amounts[0].start()]))
    if len(amounts) not in (1, 2) or "%" in salary or negative:
        logger.warning("Unrecognized salary information: %r", value)
        return None, None, currency
    parsed = [float(match.group(1).replace(",", "")) * (1000 if match.group(2) else 1) for match in amounts]
    low, high = salary_range(parsed[0], parsed[-1])
    return low, high, currency


def seniority_from_title(title: str) -> str | None:
    for level in ("senior", "junior", "lead", "principal", "staff", "intern"):
        if re.search(rf"\b{level}\b", title, re.I):
            return level
    return None
