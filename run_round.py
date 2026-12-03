#!/usr/bin/env python3
"""Lance les 6 pipelines pour un round (semestre).

Exemples :
    .venv/bin/python run_round.py --round 2027_H1
    .venv/bin/python run_round.py --round 2027_H2 --credits data/output/2027_H1/06_credits.json
    .venv/bin/python run_round.py --round 2027_H1 --from p3   # réutilise 01 et 02 existants
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from gardes import runner  # noqa: E402
from gardes.io import DataError  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--round", required=True, help="identifiant du round, ex. 2027_H1")
    parser.add_argument("--data-dir", default=str(ROOT / "data"), help="dossier data/ (défaut: ./data)")
    parser.add_argument("--out-dir", default=None, help="dossier de sortie (défaut: data/output/<round>)")
    parser.add_argument(
        "--credits",
        default=None,
        help="crédits d'entrée (défaut: data/inputs/credits_initial.json; "
        "pour un round suivant: 06_credits.json du round précédent)",
    )
    parser.add_argument("--from", dest="start_stage", default="p1", choices=list(runner.STAGES))
    parser.add_argument("--to", dest="stop_stage", default="p6", choices=list(runner.STAGES))
    parser.add_argument("--no-table", action="store_true", help="ne pas afficher le tableau récapitulatif")
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    out_dir = Path(args.out_dir) if args.out_dir else data_dir / "output" / args.round

    credits_path = args.credits
    if credits_path is None:
        # chaînage pratique: reprendre les crédits du round précédent s'ils existent
        try:
            ids = runner.discover_rounds(data_dir)
        except DataError:
            ids = []
        if args.round in ids and ids.index(args.round) > 0:
            previous = data_dir / "output" / ids[ids.index(args.round) - 1] / "06_credits.json"
            if previous.exists():
                credits_path = str(previous)
                print(f"Crédits d'entrée : {previous}")

    try:
        result = runner.run_round(
            round_id=args.round,
            data_dir=data_dir,
            out_dir=out_dir,
            credits_path=credits_path,
            start_stage=args.start_stage,
            stop_stage=args.stop_stage,
        )
    except DataError as exc:
        print(f"ERREUR : {exc}", file=sys.stderr)
        return 2

    if not args.no_table and "p5" in result["docs"] and "p6" in result["docs"]:
        runner.print_round_table(result["docs"])

    print(f"Sorties : {out_dir}")
    if result["warnings"]:
        print(f"\nAvertissements ({len(result['warnings'])}) :")
        for message in result["warnings"]:
            print(f"  - {message}")
    else:
        print("Aucun avertissement.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
