"""Pipeline 1 — déterminer la période à traiter.

Entrée  : JSON de période (semaines ou dates de début/fin + jours fériés)
Sortie  : semaines normalisées, avec dates, indicateur "semaine fériée".

Exemple d'entrée: data/inputs/periods/2027_H1.json
Sortie: data/output/2027_H1/01_period.json
"""

from __future__ import annotations

from datetime import date

from .io import DataError, warn
from .weeks import (
    holiday_name,
    is_contiguous,
    normalize_week,
    parse_date,
    week_bounds,
    week_monday,
    week_of,
    weeks_between,
)


def run(period_doc: dict) -> dict:
    if not isinstance(period_doc, dict):
        raise DataError("Le JSON de période doit être un objet.")
    round_id = str(period_doc.get("round_id") or "").strip()
    if not round_id:
        raise DataError("Champ 'round_id' manquant dans le JSON de période.")
    round_index = int(period_doc.get("round_index") or 0)
    label = period_doc.get("label") or round_id
    warnings: list[str] = []

    raw_weeks = period_doc.get("weeks")
    if raw_weeks is None:
        if "start" not in period_doc or "end" not in period_doc:
            raise DataError(
                "JSON de période : fournir soit 'weeks', soit 'start' et 'end'."
            )
        start = parse_date(period_doc["start"])
        end = parse_date(period_doc["end"])
        if start.weekday() != 0:
            warn(warnings, f"'start' ({start}) n'est pas un lundi, la semaine entière est incluse.")
        weeks = weeks_between(start, end)
    else:
        if not isinstance(raw_weeks, list) or not raw_weeks:
            raise DataError("Champ 'weeks' vide ou invalide (liste de semaines ISO attendue).")
        weeks = [normalize_week(w) for w in raw_weeks]

    deduped: list[str] = []
    for week in weeks:
        if week in deduped:
            warn(warnings, f"Semaine donnée deux fois, ignorée : {week}")
        else:
            deduped.append(week)
    weeks = sorted(deduped, key=week_monday)
    if not is_contiguous(weeks):
        warn(warnings, "Les semaines de la période ne sont pas contiguës (trou détecté).")

    # --- jours fériés -------------------------------------------------------
    holiday_map: dict[str, list[dict]] = {}
    all_holidays: list[dict] = []
    raw_holidays = period_doc.get("holidays") or []
    if not isinstance(raw_holidays, list):
        raise DataError("'holidays' doit être une liste de dates ou d'objets {date, name}.")
    for item in raw_holidays:
        if isinstance(item, str):
            day = parse_date(item)
            name = item
        elif isinstance(item, dict):
            if "date" not in item:
                raise DataError(f"Jour férié sans 'date' : {item!r}")
            day = parse_date(item["date"])
            name = item.get("name") or ""
        else:
            raise DataError(f"Jour férié invalide : {item!r}")
        iso_week = week_of(day)
        if not name:
            name = holiday_name(day) or "Férié"
        entry = {"date": day.isoformat(), "name": name, "week": iso_week}
        all_holidays.append(entry)
        holiday_map.setdefault(iso_week, []).append({"date": entry["date"], "name": name})

    # --- semaines fériées déclarées (colonne "Férié ?" de l'Excel) ----------
    # L'Excel ne donne pas la date du férié : la secrétaire coche simplement la
    # semaine. On accepte donc une liste de semaines ISO en plus des dates.
    declared_weeks: set[str] = set()
    raw_declared = period_doc.get("holiday_weeks")
    if raw_declared is not None:
        if not isinstance(raw_declared, list):
            raise DataError("'holiday_weeks' doit être une liste de semaines ISO (AAAA-Wnn).")
        for item in raw_declared:
            declared_weeks.add(normalize_week(item))

    week_set = set(weeks)
    missing = sorted({h["week"] for h in all_holidays if h["week"] not in week_set})
    if missing:
        warn(warnings, "Fériés hors période ignorés : " + ", ".join(missing))
    declared_out = sorted(declared_weeks - week_set)
    if declared_out:
        warn(warnings, "Semaines fériées déclarées hors période ignorées : " + ", ".join(declared_out))
    declared_weeks &= week_set

    week_infos = []
    for index, week in enumerate(weeks, start=1):
        monday, sunday = week_bounds(week)
        holidays = holiday_map.get(week, [])
        if week in declared_weeks and not holidays:
            # Semaine cochée dans l'Excel sans date de férié : on garde une
            # entrée lisible pour les rapports, sans prétendre connaître le jour.
            holidays = [{"date": monday.isoformat(), "name": "Férié (déclaré)"}]
        week_infos.append(
            {
                "iso": week,
                "index": index,
                "monday": monday.isoformat(),
                "sunday": sunday.isoformat(),
                "is_holiday": bool(holidays),
                "holidays": holidays,
            }
        )

    holidays_out = [h for h in all_holidays if h["week"] in week_set]
    holidays_out += [
        {"date": week_monday(w).isoformat(), "name": "Férié (déclaré)", "week": w}
        for w in sorted(declared_weeks)
        if not holiday_map.get(w)
    ]
    holidays_out.sort(key=lambda h: h["date"])

    return {
        "round_id": round_id,
        "round_index": round_index,
        "label": label,
        "n_weeks": len(week_infos),
        "weeks": week_infos,
        "holidays": holidays_out,
        "holiday_weeks": sorted(declared_weeks),
        "warnings": warnings,
    }
