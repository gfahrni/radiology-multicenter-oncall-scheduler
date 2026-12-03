"""Recalcul après modification manuelle d'un classeur `_completed`.

La secrétaire peut changer à la main les noms des colonnes « Première ligne »
et « Deuxième ligne » du Planning hebdomadaire (swap, garde vidée, autre nom).
Ce module relit le planning modifié, le compare au planning de référence rangé
dans l'onglet caché `_planning_origine`, et met les crédits à jour par
différence :

    crédit L1/L2   = crédit du fichier + (gardes après − gardes avant)
    compteur férié = compteur du fichier + (fériés après − fériés avant),
                     puis on retire à tout le monde le minimum (seul l'écart compte)

Sorties : `<base>_swap_completed.xlsx` et `<base>_swap_NEW-ROUND.xlsx`.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import openpyxl

from . import excel_in, excel_out
from .excel_in import SHEET_PLANNING, _parse_date, _sheet, _text
from .excel_out import SHEET_ORIGINAL, _planning_rows
from .io import DataError, warn
from .weeks import normalize_week, week_of

LINES = (("L1", 3), ("L2", 5))  # (ligne, colonne du nom dans le planning)
_SUFFIXES = ("_swap_completed", "_completed")


def swap_paths(input_path: str | Path) -> tuple[Path, Path]:
    """<base>_swap_completed.xlsx et <base>_swap_NEW-ROUND.xlsx (même dossier)."""
    src = Path(input_path)
    base = src.stem
    for suffix in _SUFFIXES:
        if base.lower().endswith(suffix.lower()):
            base = base[: -len(suffix)]
            break
    return (
        src.with_name(f"{base}_swap_completed.xlsx"),
        src.with_name(f"{base}_swap_NEW-ROUND.xlsx"),
    )


def _read_original(wb) -> dict[dt.date, dict[str, str | None]]:
    if SHEET_ORIGINAL not in wb.sheetnames:
        raise DataError(
            "Ce fichier ne contient pas le planning de référence nécessaire au "
            "recalcul (fichier produit par une ancienne version, ou pas un "
            "fichier _completed). Relancez d'abord le traitement normal sur le "
            "classeur d'origine, puis refaites les modifications."
        )
    ws = wb[SHEET_ORIGINAL]
    original: dict[dt.date, dict[str, str | None]] = {}
    for row in range(2, ws.max_row + 1):
        raw = ws.cell(row, 1).value
        if raw in (None, ""):
            continue
        monday = _parse_date(raw, f"{SHEET_ORIGINAL}!A{row}")
        original[monday] = {
            "L1": _text(ws.cell(row, 2).value) or None,
            "L2": _text(ws.cell(row, 3).value) or None,
        }
    return original


def _count(planning: dict[dt.date, dict[str, str | None]], holiday_mondays: set[dt.date]) -> dict:
    counts: dict[str, dict[str, int]] = {}
    for monday, slots in planning.items():
        for line, pid in slots.items():
            if not pid:
                continue
            c = counts.setdefault(pid, {"L1": 0, "L2": 0, "H1": 0, "H2": 0})
            c[line] += 1
            if monday in holiday_mondays:
                c["H" + line[1]] += 1
    return counts


def recalculate(input_path: str | Path) -> dict:
    """Relit un `_completed` modifié à la main et écrit les fichiers `_swap`.

    Retourne ``{"output": str, "new_round": str, "changes": int, "warnings": list[str]}``.
    Lève ``DataError`` (message lisible, avec la cellule) si le fichier n'est pas valide.
    """
    src = Path(input_path)
    if not src.exists():
        raise DataError(f"Fichier introuvable : {src}")
    if src.suffix.lower() != ".xlsx":
        raise DataError("Choisis un classeur .xlsx.")

    inp = excel_in.read(src)  # médecins, crédits du fichier (G:J), dispo, fériés
    wb = openpyxl.load_workbook(src, data_only=True)
    original = _read_original(wb)

    people = {p["id"]: p for p in inp["people"]["people"]}
    by_upper = {pid.upper(): pid for pid in people}
    chef_id = inp["meta"]["chef_id"]
    unavailable = {pid: set(weeks) for pid, weeks in inp["availability"]["unavailable"].items()}
    chef_available = set(inp["chef_availability"]["available_weeks"])
    holiday_isos = set(inp["period"]["holiday_weeks"])

    # --- lecture et validation du planning modifié ---------------------------
    ws = _sheet(wb, SHEET_PLANNING)
    rows = _planning_rows(ws)
    if set(rows) != set(original):
        raise DataError(
            f"{SHEET_PLANNING} : les semaines (colonnes A/B) ont été modifiées. "
            "Seuls les noms des colonnes « Première ligne » et « Deuxième ligne » "
            "peuvent être changés."
        )

    warnings: list[str] = []
    errors: list[str] = []
    edited: dict[dt.date, dict[str, str | None]] = {}
    holiday_mondays: set[dt.date] = set()
    for monday in sorted(rows):
        row = rows[monday]
        iso = normalize_week(week_of(monday))
        if iso in holiday_isos:
            holiday_mondays.add(monday)
        label = monday.strftime("%d/%m/%Y")
        slots: dict[str, str | None] = {}
        for line, col in LINES:
            cell = ws.cell(row, col)
            raw = _text(cell.value)
            if not raw:
                slots[line] = None
                warn(warnings, f"Semaine du {label} : {line} laissée vide (non pourvue).")
                continue
            pid = by_upper.get(raw.upper())
            if pid is None:
                errors.append(
                    f"{SHEET_PLANNING}!{cell.coordinate} : « {raw} » n'est pas un médecin "
                    f"connu (noms possibles : {', '.join(people)})."
                )
                slots[line] = None
                continue
            slots[line] = pid
            if pid == chef_id and iso not in chef_available:
                warn(warnings, f"Semaine du {label} : {pid} (CHEF) n'a pas déclaré cette semaine disponible.")
            elif iso in unavailable.get(pid, set()):
                warn(warnings, f"Semaine du {label} : {pid} est déclaré indisponible.")
        if slots["L1"] and slots["L1"] == slots["L2"]:
            errors.append(
                f"{SHEET_PLANNING} ligne {row} (semaine du {label}) : {slots['L1']} "
                "est à la fois en première et en deuxième ligne."
            )
        groups = [people[p]["group"] for p in slots.values() if p]
        if len(groups) == 2 and "HOPA" not in groups:
            warn(warnings, f"Semaine du {label} : aucun médecin HOPA.")
        edited[monday] = slots
    if errors:
        raise DataError("Corrigez le fichier Excel :\n- " + "\n- ".join(errors))

    changes = sum(
        1 for m in edited for line in ("L1", "L2") if edited[m][line] != original[m][line]
    )

    # --- crédits par différence ----------------------------------------------
    before = _count(original, holiday_mondays)
    after = _count(edited, holiday_mondays)
    zero = {"L1": 0, "L2": 0, "H1": 0, "H2": 0}
    file_credits = inp["credits"]["people"]
    credits_out: dict[str, dict] = {}
    for pid, person in people.items():
        b, a = before.get(pid, zero), after.get(pid, zero)
        info = {"round_l1": a["L1"], "round_l2": a["L2"]}
        if person["role"] == "chef":
            info.update(credit_l1=0, credit_l2=0, holiday_credit_l1=0, holiday_credit_l2=0)
        else:
            c = file_credits[pid]
            info.update(
                credit_l1=c["credit_l1"] + a["L1"] - b["L1"],
                credit_l2=c["credit_l2"] + a["L2"] - b["L2"],
                holiday_credit_l1=c["holiday_credit_l1"] + a["H1"] - b["H1"],
                holiday_credit_l2=c["holiday_credit_l2"] + a["H2"] - b["H2"],
            )
        credits_out[pid] = info

    std = [pid for pid, p in people.items() if p["role"] != "chef"]
    if std:
        floor = min(
            min(credits_out[pid]["holiday_credit_l1"], credits_out[pid]["holiday_credit_l2"])
            for pid in std
        )
        if floor:
            for pid in std:
                credits_out[pid]["holiday_credit_l1"] -= floor
                credits_out[pid]["holiday_credit_l2"] -= floor

    # --- écriture -------------------------------------------------------------
    planning = {
        "weeks": [
            {
                "monday": monday.isoformat(),
                **{
                    line: ({"person": pid, "group": people[pid]["group"]} if pid else None)
                    for line, pid in edited[monday].items()
                },
            }
            for monday in sorted(edited)
        ]
    }
    dst, dst_new_round = swap_paths(src)
    out_wb = openpyxl.load_workbook(src, data_only=False)
    write_warnings: list[str] = []
    excel_out._write_planning(out_wb, planning, write_warnings)
    excel_out._write_people(out_wb, {"people": credits_out}, write_warnings)
    excel_out._write_balance(out_wb, planning, write_warnings)
    excel_out.write_original_sheet(out_wb, planning)  # nouvelle référence
    out_wb.save(dst)
    for message in write_warnings:
        warn(warnings, message)

    new_round = excel_out.write_new_round(dst, dst_new_round)["output"]
    return {"output": str(dst), "new_round": new_round, "changes": changes, "warnings": warnings}
