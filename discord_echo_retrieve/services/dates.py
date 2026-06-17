"""Helpers de fechas (portados de v1, autocontenidos)."""

from datetime import datetime
from typing import Optional
import calendar


def months_ago(dt: datetime, months: int) -> datetime:
    """Resta `months` meses calendario a `dt`, ajustando el día al último día
    válido del mes destino (p. ej. 31/03 - 1 mes -> 28/02)."""
    index = dt.month - 1 - months
    year = dt.year + index // 12
    month = index % 12 + 1
    day = min(dt.day, calendar.monthrange(year, month)[1])
    return dt.replace(year=year, month=month, day=day)


def parse_date(value: Optional[str], default: datetime, end_of_day: bool = False) -> datetime:
    """Parsea una fecha 'YYYY-MM-DD'; si no viene, usa `default`."""
    if not value:
        return default
    dt = datetime.strptime(value.strip(), "%Y-%m-%d")
    if end_of_day:
        dt = dt.replace(hour=23, minute=59, second=59)
    return dt


def resolve_interval(
    start_date: Optional[str],
    end_date: Optional[str],
    lookback_months: int,
) -> tuple[datetime, datetime]:
    """Resuelve [start, end] a partir de strings opcionales: end por defecto = ahora,
    start por defecto = end - lookback_months."""
    end_dt = parse_date(end_date, default=datetime.now(), end_of_day=True)
    start_dt = parse_date(start_date, default=months_ago(end_dt, lookback_months))
    return start_dt, end_dt
