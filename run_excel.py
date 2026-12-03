#!/usr/bin/env python3
"""Lance le pipeline complet à partir du classeur Excel de la secrétaire.

Exemple :
    .venv/bin/python run_excel.py --input exemple_planning_2027_H1.xlsx

Le classeur d'entrée n'est jamais modifié : on produit une copie remplie
(<nom>_rempli.xlsx), un classeur propre pour le round suivant
(<nom>_NEW-ROUND.xlsx : crédits conservés, semaines et attributions vidées),
les JSON intermédiaires et un rapport texte.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from gardes import (  # noqa: E402
    excel_in,
    excel_out,
    p1_period,
    p2_people,
    p3_chef,
    p4_assign,
    p5_planning,
    p6_credits,
    runner,
)
from gardes.io import DataError, round_floats, save_json, warn  # noqa: E402


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", text).strip("_") or "excel"


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--input", required=True, help="classeur Excel de la secrétaire")
    parser.add_argument(
        "--out",
        default=None,
        help="fichier de sortie (.xlsx) ou dossier (défaut: data/output/excel_<nom>/<nom>_rempli.xlsx)",
    )
    parser.add_argument("--no-table", action="store_true", help="ne pas afficher le tableau")
    args = parser.parse_args()

    path = Path(args.input)
    if not path.exists():
        print(f"ERREUR : fichier introuvable : {path}", file=sys.stderr)
        return 2

    if "completed" in path.stem.lower():
        print(
            f"ATTENTION : {path.name} contient « completed » — êtes-vous sûr "
            "d'utiliser le bon fichier source ? (pour le round suivant : _NEW-ROUND)",
            file=sys.stderr,
        )

    slug = _slug(path.stem)
    out_dir = ROOT / "data" / "output" / f"excel_{slug}"
    if args.out:
        candidate = Path(args.out)
        xlsx_out = (
            candidate / f"{path.stem}_rempli.xlsx"
            if candidate.is_dir() or candidate.suffix == ""
            else candidate
        )
    else:
        xlsx_out = out_dir / f"{path.stem}_rempli.xlsx"

    try:
        inp = excel_in.read(path)
        period = p1_period.run(inp["period"])
        people_ctx = p2_people.run(
            period,
            inp["people"],
            inp["availability"],
            inp["chef_availability"],
            inp["credits"],
            inp["params"],
        )
        schedule_chef = p3_chef.run(period, people_ctx)
        schedule = p4_assign.run(period, people_ctx, schedule_chef, people_ctx["params"])
        planning = p5_planning.run(period, people_ctx, schedule)
        credits = p6_credits.run(period, people_ctx, planning, inp["credits"])
    except DataError as exc:
        print(f"ERREUR : {exc}", file=sys.stderr)
        return 2

    result = excel_out.write(path, xlsx_out, period, people_ctx, planning, credits)
    new_round_out = xlsx_out.with_name(f"{path.stem}_NEW-ROUND.xlsx")
    excel_out.write_new_round(xlsx_out, new_round_out)

    warnings: list[str] = []
    for message in result["warnings"]:
        warn(warnings, message)
    for message in inp["warnings"]:
        warn(warnings, message)
    for doc in (period, people_ctx, schedule_chef, schedule, planning, credits):
        for message in doc.get("warnings") or []:
            warn(warnings, message)
    for message in warnings:
        warn(credits["warnings"], message)

    # --- écritures --------------------------------------------------------
    out_dir.mkdir(parents=True, exist_ok=True)
    save_json(out_dir / "01_period.json", round_floats(period))
    save_json(out_dir / "02_people.json", round_floats(people_ctx))
    save_json(out_dir / "03_schedule_chef.json", round_floats(schedule_chef))
    save_json(out_dir / "04_schedule.json", round_floats(schedule))
    save_json(out_dir / "05_planning.json", round_floats(planning))
    save_json(out_dir / "06_credits.json", round_floats(credits))
    runner.write_planning_csv(planning, out_dir / "planning.csv")
    (out_dir / "rapport.txt").write_text(p6_credits.render_text(credits), encoding="utf-8")

    if not args.no_table:
        runner.print_round_table({"p5": planning, "p6": credits})

    print(f"\nCopie remplie : {xlsx_out}")
    print(f"Prochain round: {new_round_out}")
    print(f"Rapport       : {out_dir / 'rapport.txt'}")
    print(f"JSON          : {out_dir}")
    if warnings:
        print(f"\nAvertissements ({len(warnings)}) :")
        for message in warnings:
            print(f"  - {message}")
    else:
        print("Aucun avertissement.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
