"""Traitement complet d'un classeur Excel, en mémoire.

Utilisé par la GUI Windows (et réutilisable par un autre point d'entrée) :
lecture du classeur, pipeline p1..p6, puis écriture d'une copie remplie.
Aucun JSON ni rapport n'est écrit ici.
"""

from __future__ import annotations

from pathlib import Path

from . import (
    excel_in,
    excel_out,
    p1_period,
    p2_people,
    p3_chef,
    p4_assign,
    p5_planning,
    p6_credits,
)
from .io import DataError, warn


def completed_path(input_path: str | Path) -> Path:
    """Chemin de sortie : <même dossier>/<nom>_completed.xlsx."""
    src = Path(input_path)
    return src.with_name(f"{src.stem}_completed.xlsx")


def new_round_path(input_path: str | Path) -> Path:
    """Chemin du classeur du round suivant : <même dossier>/<nom>_NEW-ROUND.xlsx."""
    src = Path(input_path)
    return src.with_name(f"{src.stem}_NEW-ROUND.xlsx")


def looks_like_output(input_path: str | Path) -> bool:
    """Vrai si le nom du fichier ressemble à une sortie (contient « completed »)."""
    return "completed" in Path(input_path).stem.lower()


def process(
    input_path: str | Path,
    output_path: str | Path | None = None,
) -> dict:
    """Exécute le pipeline et écrit la copie remplie.

    Écrit aussi ``<nom>_NEW-ROUND.xlsx`` : classeur propre (crédits conservés,
    semaines et attributions vidées) à utiliser comme entrée du round suivant.

    Retourne ``{"output": str, "new_round": str, "warnings": list[str]}``.
    Lève ``DataError`` pour les erreurs de données lisibles par l'utilisateur.
    """
    src = Path(input_path)
    if not src.exists():
        raise DataError(f"Fichier introuvable : {src}")
    if src.suffix.lower() != ".xlsx":
        raise DataError("Choisis un classeur .xlsx (pas .xls / .xlsm).")
    dst = Path(output_path) if output_path else completed_path(src)

    inp = excel_in.read(src)
    period = p1_period.run(inp["period"])
    people = p2_people.run(
        period,
        inp["people"],
        inp["availability"],
        inp["chef_availability"],
        inp["credits"],
        inp["params"],
    )
    schedule_chef = p3_chef.run(period, people)
    schedule = p4_assign.run(period, people, schedule_chef, people["params"])
    planning = p5_planning.run(period, people, schedule)
    credits = p6_credits.run(period, people, planning, inp["credits"])

    warnings: list[str] = []
    for doc in (inp, period, people, schedule_chef, schedule, planning, credits):
        for message in doc.get("warnings") or []:
            warn(warnings, message)

    result = excel_out.write(src, dst, period, people, planning, credits)
    for message in result["warnings"]:
        warn(warnings, message)
    new_round = excel_out.write_new_round(dst, new_round_path(src))["output"]
    return {"output": str(dst), "new_round": new_round, "warnings": warnings}
