"""Adaptateur JSON -> copie remplie du classeur Excel.

On part du classeur de la secrétaire (template intact) et on écrit uniquement
les zones de résultat :

  Planning hebdomadaire : C:F (L1, Institution L1, L2, Institution L2)
  Bilan médecins         : C:E (comptes), G:J (crédit L1/L2, fériés L1/L2)
  Bilan institutionnel   : B:D (HOPA, HOPB, non pourvue)

La colonne "Férié ?" et toutes les mises en forme sont conservées. Le fichier
d'entrée n'est jamais écrasé.

``write_new_round`` produit en plus un classeur « propre » pour le round
suivant : mêmes crédits (G:J du Bilan médecins), mais semaines, attributions,
indisponibilités et bilan institutionnel vidés.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import openpyxl

from .excel_in import (
    SHEET_BALANCE,
    SHEET_PEOPLE,
    SHEET_AD,
    SHEET_PLANNING,
    SHEET_UNAVAIL,
    _norm,
    _parse_date,
    _sheet,
    _text,
)
from .io import DataError, warn


def _planning_rows(ws) -> dict[dt.date, int]:
    rows: dict[dt.date, int] = {}
    for row in range(2, ws.max_row + 1):
        raw = ws.cell(row, 1).value
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            continue
        try:
            rows[_parse_date(raw, f"{SHEET_PLANNING}!A{row}")] = row
        except DataError:
            continue
    return rows


def _people_rows(ws) -> dict[str, int]:
    rows: dict[str, int] = {}
    for row in range(2, ws.max_row + 1):
        pid = _text(ws.cell(row, 1).value)
        if pid:
            rows[pid] = row
    return rows


def _write_planning(wb, planning: dict, warnings: list[str]) -> None:
    ws = _sheet(wb, SHEET_PLANNING)
    rows = _planning_rows(ws)
    for week in planning["weeks"]:
        try:
            monday = dt.date.fromisoformat(week["monday"])
        except (KeyError, ValueError):
            warn(warnings, f"{SHEET_PLANNING} : semaine sans date lisible ({week.get('iso')}).")
            continue
        row = rows.get(monday)
        if row is None:
            warn(warnings, f"{SHEET_PLANNING} : aucune ligne pour le lundi {monday}.")
            continue
        for slot, c_person, c_group in (("L1", 3, 4), ("L2", 5, 6)):
            info = week.get(slot)
            if info is None:
                ws.cell(row, c_person).value = None
                ws.cell(row, c_group).value = None
            else:
                ws.cell(row, c_person).value = info.get("person")
                ws.cell(row, c_group).value = info.get("group")


def _write_people(wb, credits: dict, warnings: list[str]) -> None:
    ws = _sheet(wb, SHEET_PEOPLE)
    rows = _people_rows(ws)
    for pid, info in credits["people"].items():
        row = rows.get(pid)
        if row is None:
            warn(warnings, f"{SHEET_PEOPLE} : {pid} absent du classeur, non écrit.")
            continue
        l1 = int(info.get("round_l1", 0) or 0)
        l2 = int(info.get("round_l2", 0) or 0)
        for col, value in ((3, l1), (4, l2), (5, l1 + l2)):
            cell = ws.cell(row, col)
            cell.value = value
            cell.number_format = "0"
        for col, value in (
            (7, info.get("credit_l1", 0) or 0),
            (8, info.get("credit_l2", 0) or 0),
        ):
            cell = ws.cell(row, col)
            cell.value = round(float(value), 4)
            cell.number_format = "0.00"
        for col, value in (
            (9, info.get("holiday_credit_l1", 0) or 0),
            (10, info.get("holiday_credit_l2", 0) or 0),
        ):
            cell = ws.cell(row, col)
            cell.value = round(float(value), 4)
            cell.number_format = "0"


# Onglet caché : copie du planning tel qu'écrit par le programme. Sert de
# référence « avant modification » au recalcul après swap (gardes/swap.py).
SHEET_ORIGINAL = "_planning_origine"


def write_original_sheet(wb, planning: dict) -> None:
    """(Ré)écrit l'onglet caché avec le planning de référence."""
    if SHEET_ORIGINAL in wb.sheetnames:
        del wb[SHEET_ORIGINAL]
    ws = wb.create_sheet(SHEET_ORIGINAL)
    ws.sheet_state = "veryHidden"
    ws.append(["Début lundi", "Première ligne", "Deuxième ligne"])
    for week in planning["weeks"]:
        monday = dt.date.fromisoformat(week["monday"])
        ws.append(
            [
                monday.strftime("%d/%m/%Y"),
                (week.get("L1") or {}).get("person"),
                (week.get("L2") or {}).get("person"),
            ]
        )


def _balance_row(ws, label: str) -> int | None:
    for row in range(1, ws.max_row + 1):
        if _norm(ws.cell(row, 1).value) == _norm(label):
            return row
    return None


def _write_balance(wb, planning: dict, warnings: list[str]) -> None:
    ws = _sheet(wb, SHEET_BALANCE)
    weeks = planning["weeks"]
    counts = {
        "HOPA": {
            "L1": sum(1 for w in weeks if w["L1"] and w["L1"]["group"] == "HOPA"),
            "L2": sum(1 for w in weeks if w["L2"] and w["L2"]["group"] == "HOPA"),
        },
        "HOPB": {
            "L1": sum(1 for w in weeks if w["L1"] and w["L1"]["group"] == "HOPB"),
            "L2": sum(1 for w in weeks if w["L2"] and w["L2"]["group"] == "HOPB"),
        },
        "Non pourvue": {
            "L1": sum(1 for w in weeks if w["L1"] is None),
            "L2": sum(1 for w in weeks if w["L2"] is None),
        },
    }
    for label, values in counts.items():
        row = _balance_row(ws, label)
        if row is None:
            warn(warnings, f"{SHEET_BALANCE} : ligne {label!r} introuvable.")
            continue
        for col, value in ((2, values["L1"]), (3, values["L2"]), (4, values["L1"] + values["L2"])):
            cell = ws.cell(row, col)
            cell.value = value
            cell.number_format = "0"
    non_pourvue = counts["Non pourvue"]["L1"] + counts["Non pourvue"]["L2"]
    status_row = _balance_row(ws, "Non pourvue")
    if status_row is not None:
        ws.cell(status_row, 5).value = "OK" if non_pourvue == 0 else "À résoudre"


def write(
    input_path: str | Path,
    output_path: str | Path,
    period: dict,
    people_ctx: dict,
    planning: dict,
    credits: dict,
) -> dict:
    """Écrit la copie remplie et renvoie un petit rapport de vérification."""
    src = Path(input_path)
    dst = Path(output_path)
    if src.resolve() == dst.resolve():
        raise DataError("Le fichier de sortie ne peut pas être le fichier d'entrée.")
    dst.parent.mkdir(parents=True, exist_ok=True)

    warnings: list[str] = []
    wb = openpyxl.load_workbook(src, data_only=False)
    _write_planning(wb, planning, warnings)
    _write_people(wb, credits, warnings)
    _write_balance(wb, planning, warnings)
    write_original_sheet(wb, planning)
    wb.save(dst)

    # Vérification : on relit le fichier écrit.
    check = openpyxl.load_workbook(dst, data_only=True)
    ws_plan = _sheet(check, SHEET_PLANNING)
    ws_people = _sheet(check, SHEET_PEOPLE)
    ws_balance = _sheet(check, SHEET_BALANCE)
    verified = {
        "weeks_written": len(_planning_rows(ws_plan)),
        "people_written": len(_people_rows(ws_people)),
        "sample_planning": [
            [ws_plan.cell(row, col).value for col in range(3, 7)]
            for row in range(2, min(ws_plan.max_row, 5) + 1)
        ],
        "balance": [
            [ws_balance.cell(row, col).value for col in range(1, 5)]
            for row in range(2, min(ws_balance.max_row, 4) + 1)
        ],
    }
    return {
        "output": str(dst),
        "warnings": warnings,
        "verified": verified,
    }


def _clear_rows(ws, first_col: int = 1, last_col: int | None = None) -> None:
    """Vide les valeurs (pas la mise en forme) de la ligne 2 à la fin."""
    last = last_col or ws.max_column
    for row in range(2, ws.max_row + 1):
        for col in range(first_col, last + 1):
            ws.cell(row, col).value = None


def write_new_round(completed_path: str | Path, output_path: str | Path) -> dict:
    """Écrit le classeur d'entrée du round suivant à partir de la copie remplie.

    Conservé : médecins, institutions, pourcentages, crédits L1/L2 et fériés
    L1/L2 (Bilan médecins A:B, F:J), en-têtes et mise en forme.

    Vidé : semaines + attributions + « Férié ? » (Planning hebdomadaire),
    semaines + indisponibilités (Indispo), semaines + dispo CHEF (CHEF_dispo),
    comptes du round (Bilan médecins C:E) et Bilan institutionnel.
    """
    src = Path(completed_path)
    dst = Path(output_path)
    if src.resolve() == dst.resolve():
        raise DataError("Le fichier NEW-ROUND ne peut pas écraser la copie remplie.")
    dst.parent.mkdir(parents=True, exist_ok=True)

    wb = openpyxl.load_workbook(src, data_only=False)
    if SHEET_ORIGINAL in wb.sheetnames:
        del wb[SHEET_ORIGINAL]
    _clear_rows(_sheet(wb, SHEET_PLANNING))
    _clear_rows(_sheet(wb, SHEET_UNAVAIL))
    _clear_rows(_sheet(wb, SHEET_AD))

    ws_people = _sheet(wb, SHEET_PEOPLE)
    for row in range(2, ws_people.max_row + 1):
        for col in (3, 4, 5):
            ws_people.cell(row, col).value = None

    ws_balance = _sheet(wb, SHEET_BALANCE)
    for row in range(2, ws_balance.max_row + 1):
        for col in (2, 3, 4):
            ws_balance.cell(row, col).value = None
    status_row = _balance_row(ws_balance, "Non pourvue")
    if status_row is not None:
        ws_balance.cell(status_row, 5).value = None

    wb.save(dst)
    return {"output": str(dst)}
