#!/usr/bin/env python3
"""Lance les 6 rounds (2027_H1 -> 2029_H2) en chaînant les crédits.

Usage :
    .venv/bin/python run_rounds.py
    .venv/bin/python run_rounds.py --start 2028_H1 --credits data/output/2027_H2/06_credits.json

Sorties : data/output/<round>/... pour chaque round, plus
          data/output/synthese_3ans.json et data/output/synthese_3ans.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from gardes import runner, summary  # noqa: E402
from gardes.io import DataError, fmt_signed, load_json  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", default=str(ROOT / "data"))
    parser.add_argument("--credits", default=None, help="crédits de départ (défaut: credits_initial.json)")
    parser.add_argument("--start", default=None, help="premier round à traiter (défaut: tous)")
    parser.add_argument("--no-table", action="store_true")
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    out_root = data_dir / "output"
    rounds = runner.discover_rounds(data_dir)
    credits_path = args.credits
    prior_results: list[dict] = []
    if args.start:
        if args.start not in rounds:
            print(f"ERREUR : round inconnu {args.start}", file=sys.stderr)
            return 2
        index = rounds.index(args.start)
        if index > 0:
            for previous_id in rounds[:index]:
                previous_credits = out_root / previous_id / "06_credits.json"
                previous_planning = out_root / previous_id / "05_planning.json"
                if not previous_credits.exists() or not previous_planning.exists():
                    print(
                        f"ERREUR : sorties du round précédent {previous_id} introuvables "
                        f"({previous_credits}). Lancer d'abord les rounds précédents.",
                        file=sys.stderr,
                    )
                    return 2
                credits_doc = load_json(previous_credits)
                prior_results.append(
                    {
                        "round_id": previous_id,
                        "docs": {
                            "p6": credits_doc,
                            "p5": load_json(previous_planning),
                        },
                        "warnings": list(credits_doc.get("warnings") or []),
                    }
                )
        if not credits_path and index > 0:
            previous = out_root / rounds[index - 1] / "06_credits.json"
            if not previous.exists():
                print(
                    f"ERREUR : pour reprendre à {args.start}, fournir --credits "
                    f"(par exemple le 06_credits.json du round précédent).",
                    file=sys.stderr,
                )
                return 2
            credits_path = str(previous)
            print(f"Crédits d'entrée : {previous}")
        rounds = rounds[index:]
    if not credits_path:
        credits_path = str(data_dir / "inputs" / "credits_initial.json")
    if not Path(credits_path).exists():
        print(f"ERREUR : fichier de crédits introuvable : {credits_path}", file=sys.stderr)
        return 2
    results = []
    for round_id in rounds:
        print(f"\n=== {round_id} ===")
        try:
            result = runner.run_round(
                round_id=round_id,
                data_dir=data_dir,
                out_dir=out_root / round_id,
                credits_path=credits_path,
            )
        except DataError as exc:
            print(f"ERREUR ({round_id}) : {exc}", file=sys.stderr)
            return 2
        if not args.no_table and "p5" in result["docs"] and "p6" in result["docs"]:
            runner.print_round_table(result["docs"])
        if result["warnings"]:
            print(f"  Avertissements ({len(result['warnings'])}) :")
            for message in result["warnings"]:
                print(f"    - {message}")
        results.append(result)
        credits_path = result["paths"]["p6"]

    synthesis = summary.build(prior_results + results)
    summary.write(
        synthesis,
        out_root / "synthese_3ans.json",
        out_root / "synthese_3ans.md",
    )
    runner.write_all_planning_csv(
        [(result["round_id"], result["docs"]["p5"]) for result in prior_results + results],
        out_root / "planning_3ans.csv",
    )

    print("\n=== SYNTHÈSE ===")
    print(
        f"Part HOPA réelle {synthesis['hopa_share']:.2%} "
        f"(cible {synthesis['target_hopa_share']:.0%}) — "
        f"{synthesis['cumulative']['rounds_done']} rounds, "
        f"{synthesis['cumulative']['slots']} créneaux"
    )
    width = max(10, max(len(pid) for pid in synthesis["people"]))
    print(
        f"  {'Personne':<{width}} {'Gr.':<5} {'%':>3} {'L1':>4} {'L2':>4} {'Fériés':>6} "
        f"{'Crédit L1':>9} {'Crédit L2':>9}"
    )
    for pid, person in sorted(
        synthesis["people"].items(),
        key=lambda kv: (0 if kv[1]["group"] == "HOPA" else 1, 0 if kv[1]["role"] == "chef" else 1, kv[0]),
    ):
        print(
            f"  {pid:<{width}} {person['group']:<5} {person['percent']:>3.0f} {person['done_l1']:>4} "
            f"{person['done_l2']:>4} {person['done_holiday']:>6} "
            f"{fmt_signed(person['credit_l1']):>9} {fmt_signed(person['credit_l2']):>9}"
        )
    if synthesis["warnings"]:
        print(f"\nPoints d'attention ({len(synthesis['warnings'])}) :")
        for message in synthesis["warnings"]:
            print(f"  - {message}")
    else:
        print("\nAucun point d'attention.")
    print(f"\nSynthèse : {out_root / 'synthese_3ans.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
