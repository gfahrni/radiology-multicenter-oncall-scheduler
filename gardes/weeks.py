"""Semaines ISO et jours fériés (liste suisse, utilisée pour HOPA et HOPB)."""

from __future__ import annotations

import re
from datetime import date, timedelta

from .io import DataError

_WEEK_RE = re.compile(r"^(\d{4})-W(\d{1,2})$")


# ---------------------------------------------------------------------------
# Semaines ISO
# ---------------------------------------------------------------------------

def parse_date(value: str | date) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError as exc:
        raise DataError(f"Date ISO invalide : {value!r} (attendu AAAA-MM-JJ)") from exc


def parse_week(value: str) -> tuple[int, int]:
    """'2027-W05' -> (2027, 5). Valide l'existence de la semaine ISO."""
    match = _WEEK_RE.match(str(value).strip().upper())
    if not match:
        raise DataError(f"Semaine ISO invalide : {value!r} (attendu AAAA-Wnn)")
    year, number = int(match.group(1)), int(match.group(2))
    if not 1 <= number <= 53:
        raise DataError(f"Numéro de semaine invalide : {value!r}")
    try:
        date.fromisocalendar(year, number, 1)
    except ValueError as exc:
        raise DataError(f"La semaine {year}-W{number:02d} n'existe pas") from exc
    return year, number


def normalize_week(value: str) -> str:
    year, number = parse_week(value)
    return f"{year}-W{number:02d}"


def week_of(d: date) -> str:
    year, number, _ = d.isocalendar()
    return f"{year}-W{number:02d}"


def week_monday(iso_week: str) -> date:
    year, number = parse_week(iso_week)
    return date.fromisocalendar(year, number, 1)


def week_bounds(iso_week: str) -> tuple[date, date]:
    monday = week_monday(iso_week)
    return monday, monday + timedelta(days=6)


def weeks_between(start: date, end: date) -> list[str]:
    """Toutes les semaines ISO touchées par [start, end], triées."""
    if end < start:
        raise DataError(f"Période invalide : fin ({end}) avant début ({start})")
    monday = start - timedelta(days=start.weekday())
    out: list[str] = []
    while monday <= end:
        out.append(week_of(monday))
        monday += timedelta(days=7)
    return out


def is_contiguous(weeks: list[str]) -> bool:
    if len(weeks) < 2:
        return True
    mondays = [week_monday(w) for w in weeks]
    return all(b - a == timedelta(days=7) for a, b in zip(mondays, mondays[1:]))


# ---------------------------------------------------------------------------
# Jours fériés
# ---------------------------------------------------------------------------
# Liste simple et éditable: fériés suisses principaux. Les deux sites (HOPA et
# HOPB) partagent la même liste; pour le prototype on utilise une seule liste.
# Pour ajouter un férié, il suffit de l'ajouter dans le JSON de la période.

_FIXED_HOLIDAYS = (
    (1, 1, "Nouvel An"),
    (8, 1, "Fête nationale"),
    (12, 25, "Noël"),
)

_EASTER_OFFSETS = (
    (-2, "Vendredi-Saint"),
    (1, "Lundi de Pâques"),
    (39, "Ascension"),
    (50, "Lundi de Pentecôte"),
)


def easter_sunday(year: int) -> date:
    """Dimanche de Pâques (algorithme grégorien anonyme)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def holidays_for_year(year: int) -> list[tuple[date, str]]:
    holidays = [(date(year, month, day), name) for month, day, name in _FIXED_HOLIDAYS]
    easter = easter_sunday(year)
    holidays += [(easter + timedelta(days=offset), name) for offset, name in _EASTER_OFFSETS]
    return sorted(holidays)


def holiday_name(d: date) -> str | None:
    for holiday_date, name in holidays_for_year(d.year):
        if holiday_date == d:
            return name
    return None


def holidays_between(start: date, end: date) -> list[tuple[date, str]]:
    out: list[tuple[date, str]] = []
    for year in range(start.year, end.year + 1):
        for holiday_date, name in holidays_for_year(year):
            if start <= holiday_date <= end:
                out.append((holiday_date, name))
    return out
