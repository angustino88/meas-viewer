"""Amounts of money, and the months for which teams pay.

An amount is a whole number of millionths of the currency, so that sums have no small errors, and a
question to the AI that costs less than a cent still counts. Each line of a bill is rounded to
cents, and the total adds the rounded ones, so that everybody can add them up.

A month is its first day. All days are those of UTC, as in the rest of the report.
"""

from datetime import UTC, date, datetime, time, timedelta

from app.core import days
from app.core.config import get_settings

ONE = 1_000_000
CENT = ONE // 100
MOST = 10**9 * ONE  # of one amount. The browser can still count with it
GB = 10**9
_SIGNS = {"EUR": "€", "USD": "$", "GBP": "£"}


def rounded(amount: int) -> int:
    """To cents. Half a cent goes up, also below zero as with its opposite"""
    cents = (abs(amount) + CENT // 2) // CENT * CENT
    return cents if amount >= 0 else -cents


def text(amount: int) -> str:
    """“€1,234.50”, or “CHF 1,234.50”"""
    code = get_settings().currency
    sign = "-" if (shown := rounded(amount)) < 0 else ""
    return f"{sign}{_SIGNS.get(code, f'{code} ')}{abs(shown) / ONE:,.2f}"


def this_month() -> date:
    return days.today().replace(day=1)


def after(month: date) -> date:
    return (month + timedelta(days=32)).replace(day=1)


def before(month: date) -> date:
    return (month - timedelta(days=1)).replace(day=1)


def start_of(day: date) -> datetime:
    return datetime.combine(day, time(), UTC)


def name_of(month: date) -> str:
    """“January 2027”"""
    return f"{month:%B %Y}"
