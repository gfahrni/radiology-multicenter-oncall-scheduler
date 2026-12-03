"""Adaptateur Excel -> JSON du pipeline.

Lit le classeur de la secrétaire (5 onglets) et produit les 5 entrées du
programme, sans rien modifier :

  Planning hebdomadaire -> periods (semaines + colonne "Férié ?")
  Bilan médecins        -> people + crédits (crédit L1/L2 et fériés L1/L2)
  Indispo               -> availability (toute cellule non vide = semaine bloquée)
  CHEF_dispo              -> chef_availability

Le lecteur est volontairement strict : toute donnée incompréhensible produit un
avertissement avec la référence de cellule, jamais un silence.
"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from pathlib import Path

import openpyxl

from .io import DataError, warn
from .weeks import normalize_week, week_monday, week_of

SHEET_PLANNING = "Planning hebdomadaire"
SHEET_PEOPLE = "Bilan médecins"
SHEET_UNAVAIL = "Indispo"
SHEET_AD = "CHEF_dispo"
SHEET_BALANCE = "Bilan institutionnel"

_DATE_FORMATS = ("%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y")
# CHEF : colonne Pourcentage = "Special-XX", XX = son taux (entier de 0 à 100).
_CHEF_PATTERN = re.compile(r"Special-(\d{1,3})")
_CHEF_HINT = (
    "Pour CHEF, écrire exactement « Special-XX » avec XX entre 0 et 100 "
    "(par exemple « Special-20 »), puis corriger le fichier Excel."
)


def _looks_like_chef(value) -> bool:
    """Vrai si la cellule ressemble à une tentative de marquer CHEF."""
    if not isinstance(value, str):
        return False
    norm = _norm(value)
    return norm.startswith("special") or norm == "chef"


def _ad_percent(value, where: str) -> float:
    """Lit "Special-XX" (strict) et renvoie XX ; erreur sinon."""
    match = _CHEF_PATTERN.fullmatch(value.strip())
    if not match or not 0 <= int(match.group(1)) <= 100:
        raise DataError(f"{where} : pourcentage de CHEF {value!r} invalide. {_CHEF_HINT}")
    return float(match.group(1))


def _norm(value) -> str:
    if value is None:
        return ""
    text = unicodedata.normalize("NFKD", str(value))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(text.lower().replace("?", " ").split())


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    return str(value).strip()


def _parse_date(value, where: str) -> dt.date:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    text = _text(value)
    for fmt in _DATE_FORMATS:
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise DataError(f"{where} : date illisible {value!r} (attendu JJ/MM/AAAA).")


def _number(value, where: str, warnings: list[str]) -> float:
    if value is None or (isinstance(value, str) and not value.strip()):
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", ".")
    try:
        return float(text)
    except ValueError:
        warn(warnings, f"{where} : valeur non numérique {value!r}, lue comme 0.")
        return 0.0


def _sheet(wb, name: str):
    if name in wb.sheetnames:
        return wb[name]
    target = _norm(name)
    for candidate in wb.sheetnames:
        if _norm(candidate) == target:
            return wb[candidate]
    raise DataError(
        f"Onglet introuvable : {name!r}. Onglets présents : {', '.join(wb.sheetnames)}."
    )


def _header_columns(ws) -> dict[str, int]:
    columns: dict[str, int] = {}
    for col in range(1, ws.max_column + 1):
        key = _norm(ws.cell(1, col).value)
        if key:
            columns[key] = col
    return columns


def _find_column(columns: dict[str, int], *needles: str) -> int | None:
    for needle in needles:
        target = _norm(needle)
        if target in columns:
            return columns[target]
    for key, col in columns.items():
        if any(_norm(needle) in key for needle in needles):
            return col
    return None


def _read_people(wb, warnings: list[str]) -> tuple[dict, dict, str]:
    ws = _sheet(wb, SHEET_PEOPLE)
    columns = _header_columns(ws)
    c_id = _find_column(columns, "Médecin") or 1
    c_group = _find_column(columns, "Institution") or 2
    c_pct = _find_column(columns, "Pourcentage") or 6
    c_done_l1 = _find_column(columns, "Première ligne") or 3
    c_done_l2 = _find_column(columns, "Deuxième ligne") or 4
    c_credit_l1 = _find_column(columns, "Crédit Première Ligne", "Surplus Premiere Ligne")
    c_credit_l2 = _find_column(columns, "Crédit Deuxième Ligne", "Surplus Deuxieme Ligne")
    c_hol_l1 = _find_column(columns, "Fériés Première Ligne", "Surplus Feries Premiere Ligne")
    c_hol_l2 = _find_column(columns, "Fériés Deuxième Ligne", "Surplus Feries Deuxieme Ligne")

    people: list[dict] = []
    credits: dict[str, dict] = {}
    seen: set[str] = set()
    chef_ids: list[str] = []
    chef_history = {"l1": 0, "l2": 0}
    for row in range(2, ws.max_row + 1):
        pid = _text(ws.cell(row, c_id).value)
        if not pid:
            continue
        where = f"{SHEET_PEOPLE}!{ws.cell(row, c_id).coordinate}"
        if pid in seen:
            raise DataError(f"{where} : médecin dupliqué ({pid}).")
        seen.add(pid)
        group = _text(ws.cell(row, c_group).value).upper()
        if group not in ("HOPA", "HOPB"):
            raise DataError(f"{where} ({pid}) : institution {group!r} inconnue (HOPA ou HOPB).")
        raw_pct = ws.cell(row, c_pct).value
        is_chef = _looks_like_chef(raw_pct)
        if is_chef:
            percent = _ad_percent(raw_pct, f"{where} ({pid})")
        elif isinstance(raw_pct, str):
            cleaned = raw_pct.strip().replace("%", "").replace(",", ".")
            try:
                percent = float(cleaned)
            except ValueError:
                raise DataError(
                    f"{where} ({pid}) : pourcentage {raw_pct!r} illisible "
                    f"(un nombre de 0 à 100). {_CHEF_HINT}"
                ) from None
        else:
            percent = _number(raw_pct, f"{where} pourcentage", warnings)
        if not is_chef and not 0 <= percent <= 100:
            raise DataError(f"{where} ({pid}) : pourcentage hors de [0, 100] ({percent}).")
        role = "chef" if is_chef else "standard"
        if is_chef:
            chef_ids.append(pid)
            chef_history = {
                "l1": int(_number(ws.cell(row, c_done_l1).value, f"{where} L1 réalisée", warnings)),
                "l2": int(_number(ws.cell(row, c_done_l2).value, f"{where} L2 réalisée", warnings)),
            }
            credits[pid] = {
                "credit_l1": 0.0,
                "credit_l2": 0.0,
                "holiday_credit_l1": 0.0,
                "holiday_credit_l2": 0.0,
            }
        else:
            credits[pid] = {
                "credit_l1": _number(
                    ws.cell(row, c_credit_l1).value if c_credit_l1 else None,
                    f"{where} crédit L1",
                    warnings,
                ),
                "credit_l2": _number(
                    ws.cell(row, c_credit_l2).value if c_credit_l2 else None,
                    f"{where} crédit L2",
                    warnings,
                ),
                "holiday_credit_l1": _number(
                    ws.cell(row, c_hol_l1).value if c_hol_l1 else None,
                    f"{where} fériés L1",
                    warnings,
                ),
                "holiday_credit_l2": _number(
                    ws.cell(row, c_hol_l2).value if c_hol_l2 else None,
                    f"{where} fériés L2",
                    warnings,
                ),
            }
        people.append(
            {"id": pid, "name": pid, "group": group, "percent": percent, "role": role}
        )

    if not people:
        raise DataError(f"{SHEET_PEOPLE} : aucun médecin trouvé.")
    if len(chef_ids) != 1:
        raise DataError(
            f"{SHEET_PEOPLE} : il faut exactement un CHEF (trouvé {len(chef_ids)}). {_CHEF_HINT}"
        )
    if next(p for p in people if p["role"] == "chef")["group"] != "HOPA":
        raise DataError(f"{SHEET_PEOPLE} : l'CHEF doit être dans le groupe HOPA.")
    return {"people": people}, {"people": credits, "chef_history": chef_history}, chef_ids[0]


def _read_period(wb, path: Path, warnings: list[str]) -> dict:
    ws = _sheet(wb, SHEET_PLANNING)
    columns = _header_columns(ws)
    c_start = _find_column(columns, "Début lundi", "Début") or 1
    c_end = _find_column(columns, "Fin lundi", "Fin") or 2
    c_holiday = _find_column(columns, "Férié ?", "Ferie") or 7

    starts: list[dt.date] = []
    holiday_weeks: list[str] = []
    for row in range(2, ws.max_row + 1):
        raw = ws.cell(row, c_start).value
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            continue
        where = f"{SHEET_PLANNING}!{ws.cell(row, c_start).coordinate}"
        start = _parse_date(raw, where)
        if start.weekday() != 0:
            warn(warnings, f"{where} : {start} n'est pas un lundi.")
        starts.append(start)
        raw_end = ws.cell(row, c_end).value
        if raw_end not in (None, ""):
            end = _parse_date(raw_end, f"{SHEET_PLANNING}!{ws.cell(row, c_end).coordinate}")
            if end != start + dt.timedelta(days=7):
                warn(
                    warnings,
                    f"{where} : fin {end} != début + 7 jours ({start + dt.timedelta(days=7)}).",
                )
        if ws.cell(row, c_holiday).value not in (None, ""):
            holiday_weeks.append(week_of(start))

    if not starts:
        raise DataError(f"{SHEET_PLANNING} : aucune semaine trouvée.")
    for i in range(1, len(starts)):
        if (starts[i] - starts[i - 1]).days != 7:
            warn(
                warnings,
                f"{SHEET_PLANNING} : semaines non contiguës entre "
                f"{starts[i - 1].strftime('%d/%m/%Y')} et {starts[i].strftime('%d/%m/%Y')}.",
            )

    weeks = [week_of(d) for d in starts]
    if len(set(weeks)) != len(weeks):
        raise DataError(f"{SHEET_PLANNING} : semaines en double.")
    weeks = [normalize_week(w) for w in weeks]
    # dédoublonne les fériés (une semaine = une ligne)
    holiday_weeks = sorted(set(holiday_weeks))
    label = f"Excel — {starts[0].strftime('%d.%m.%Y')} → {starts[-1].strftime('%d.%m.%Y')}"
    return {
        "round_id": path.stem,
        "round_index": 1,
        "label": label,
        "weeks": weeks,
        "holiday_weeks": holiday_weeks,
    }


def _read_unavailable(wb, weeks: list[str], people: list[dict], warnings: list[str]) -> dict:
    ws = _sheet(wb, SHEET_UNAVAIL)
    columns = _header_columns(ws)
    c_start = _find_column(columns, "Début lundi", "Début") or 1
    c_end = _find_column(columns, "Fin lundi", "Fin") or 2
    by_name: dict[str, int] = {}
    for key, col in columns.items():
        if col <= max(c_start, c_end):
            continue
        # le nom du médecin est l'en-tête tel quel
        raw = str(ws.cell(1, col).value).strip()
        if raw:
            by_name[raw] = col
    known = {p["id"] for p in people if p["role"] == "standard"}
    for name in by_name:
        if name not in known:
            warn(warnings, f"{SHEET_UNAVAIL} : colonne {name!r} ne correspond à aucun médecin standard.")
    missing = sorted(known - set(by_name))
    if missing:
        warn(warnings, f"{SHEET_UNAVAIL} : médecin(s) sans colonne, considérés disponibles : {', '.join(missing)}.")

    rows_by_date: dict[dt.date, int] = {}
    for row in range(2, ws.max_row + 1):
        raw = ws.cell(row, c_start).value
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            continue
        try:
            rows_by_date[_parse_date(raw, f"{SHEET_UNAVAIL}!{ws.cell(row, c_start).coordinate}")] = row
        except DataError as exc:
            warn(warnings, str(exc))

    unavailable: dict[str, list[str]] = {pid: [] for pid in known}
    # on se cale sur les semaines du planning (date de début)
    week_dates = {week: week_monday(week) for week in weeks}
    for week, monday in week_dates.items():
        row = rows_by_date.get(monday)
        if row is None:
            warn(warnings, f"{SHEET_UNAVAIL} : aucune ligne pour la semaine {week}.")
            continue
        for name, col in by_name.items():
            if name not in known:
                continue
            if ws.cell(row, col).value not in (None, ""):
                unavailable[name].append(week)
    return {"round_id": "", "unavailable": unavailable}


def _read_chef(wb, weeks: list[str], chef_id: str, warnings: list[str]) -> dict:
    ws = _sheet(wb, SHEET_AD)
    columns = _header_columns(ws)
    c_start = _find_column(columns, "Début lundi", "Début") or 1
    c_chef = _find_column(columns, "Dispo CHEF", "Dispo") or 3

    rows_by_date: dict[dt.date, int] = {}
    for row in range(2, ws.max_row + 1):
        raw = ws.cell(row, c_start).value
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            continue
        try:
            rows_by_date[_parse_date(raw, f"{SHEET_AD}!{ws.cell(row, c_start).coordinate}")] = row
        except DataError as exc:
            warn(warnings, str(exc))

    available: list[str] = []
    for week in weeks:
        monday = week_monday(week)
        row = rows_by_date.get(monday)
        if row is None:
            warn(warnings, f"{SHEET_AD} : aucune ligne pour la semaine {week}.")
            continue
        if ws.cell(row, c_chef).value not in (None, ""):
            available.append(week)
    return {"round_id": "", "chef_id": chef_id, "available_weeks": available}


def read(path: str | Path) -> dict:
    """Lit le classeur et renvoie les documents d'entrée du pipeline."""
    path = Path(path)
    if not path.exists():
        raise DataError(f"Fichier Excel introuvable : {path}")
    try:
        wb = openpyxl.load_workbook(path, data_only=True)
    except Exception as exc:  # openpyxl lève des exceptions variées
        raise DataError(f"Impossible de lire {path} : {exc}") from exc

    warnings: list[str] = []
    period = _read_period(wb, path, warnings)
    people_doc, credits_doc, chef_id = _read_people(wb, warnings)
    weeks = period["weeks"]
    availability = _read_unavailable(wb, weeks, people_doc["people"], warnings)
    chef_availability = _read_chef(wb, weeks, chef_id, warnings)
    availability["round_id"] = period["round_id"]
    chef_availability["round_id"] = period["round_id"]

    # warnings de cohérence
    declared = set(period["holiday_weeks"])
    if declared:
        unknown = declared - set(weeks)
        if unknown:
            warnings.append(f"Semaines fériées hors période ignorées : {', '.join(sorted(unknown))}.")

    return {
        "period": period,
        "people": people_doc,
        "availability": availability,
        "chef_availability": chef_availability,
        "credits": credits_doc,
        "params": {},
        "warnings": warnings,
        "meta": {
            "chef_id": chef_id,
            "n_weeks": len(weeks),
            "n_people": len(people_doc["people"]),
            "holiday_weeks": period["holiday_weeks"],
        },
    }
