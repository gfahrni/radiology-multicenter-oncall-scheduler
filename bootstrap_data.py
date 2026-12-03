#!/usr/bin/env python3
"""Génère les inputs JSON de démonstration (6 semestres 2027-2029).

Usage :
    python bootstrap_data.py           # crée les fichiers manquants
    python bootstrap_data.py --force   # écrase tout (perd les modifications)

Les données générées sont volontairement simples et déterministes (seed fixe).
Le fichier de disponibilité CHEF de 2028_H2 est réduit à 2 semaines pour montrer
le comportement "max selon ses disponibilités".
"""

from __future__ import annotations

import argparse
import random
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from gardes.io import save_json  # noqa: E402
from gardes.weeks import holidays_between, weeks_between  # noqa: E402

ROUNDS = [
    ("2027_H1", 1, "2027 – Semestre 1", date(2027, 1, 4), date(2027, 7, 4)),
    ("2027_H2", 2, "2027 – Semestre 2", date(2027, 7, 5), date(2028, 1, 2)),
    ("2028_H1", 3, "2028 – Semestre 1", date(2028, 1, 3), date(2028, 7, 2)),
    ("2028_H2", 4, "2028 – Semestre 2", date(2028, 7, 3), date(2028, 12, 31)),
    ("2029_H1", 5, "2029 – Semestre 1", date(2029, 1, 1), date(2029, 7, 1)),
    ("2029_H2", 6, "2029 – Semestre 2", date(2029, 7, 2), date(2029, 12, 30)),
]

PEOPLE = [
    {"id": "HOPAa", "name": "HOPA a", "group": "HOPA", "percent": 80, "role": "standard"},
    {"id": "HOPAb", "name": "HOPA b", "group": "HOPA", "percent": 100, "role": "standard"},
    {"id": "HOPAc", "name": "HOPA c", "group": "HOPA", "percent": 80, "role": "standard"},
    {"id": "HOPAd", "name": "HOPA d", "group": "HOPA", "percent": 100, "role": "standard"},
    {"id": "HOPAe", "name": "HOPA e", "group": "HOPA", "percent": 100, "role": "standard"},
    {"id": "HOPAchef", "name": "CHEF (chef de service HOPA)", "group": "HOPA", "percent": 20, "role": "chef"},
    {"id": "HOPBa", "name": "HOPB a", "group": "HOPB", "percent": 80, "role": "standard"},
    {"id": "HOPBb", "name": "HOPB b", "group": "HOPB", "percent": 80, "role": "standard"},
    {"id": "HOPBc", "name": "HOPB c", "group": "HOPB", "percent": 80, "role": "standard"},
]


def write(path: Path, doc: dict, force: bool) -> None:
    if path.exists() and not force:
        print(f"  = {path.relative_to(ROOT)} (déjà là)")
        return
    save_json(path, doc)
    print(f"  + {path.relative_to(ROOT)}")


def generate_availability(round_id: str, weeks: list[str], force: bool) -> None:
    rng = random.Random(f"availability-{round_id}")
    limits = {"HOPA": 2, "HOPB": 1}
    per_week = {"HOPA": {w: 0 for w in weeks}, "HOPB": {w: 0 for w in weeks}}
    unavailable: dict[str, list[str]] = {}
    for person in PEOPLE:
        if person["role"] == "chef":
            continue
        group = person["group"]
        target = rng.choice([2, 2, 3, 3, 4])
        chosen: list[str] = []
        attempts = 0
        while len(chosen) < target and attempts < 500:
            attempts += 1
            week = rng.choice(weeks)
            if week in chosen:
                continue
            if per_week[group][week] >= limits[group]:
                continue
            chosen.append(week)
        chosen.sort()
        unavailable[person["id"]] = chosen
        for week in chosen:
            per_week[group][week] += 1
    doc = {
        "_comment": (
            "Semaines où la personne est INDISPONIBLE (semaines ISO). "
            "Modifier librement puis relancer run_round.py."
        ),
        "round_id": round_id,
        "unavailable": unavailable,
    }
    write(ROOT / "data" / "inputs" / "availability" / f"{round_id}.json", doc, force)


def generate_ad_availability(round_id: str, weeks: list[str], force: bool) -> None:
    rng = random.Random(f"chef-availability-{round_id}")
    if round_id == "2028_H2":
        count = 1  # cas de test: dispo très réduite (cible CHEF non atteignable)
    else:
        count = rng.randint(9, 13)
    available = sorted(rng.sample(weeks, count))
    doc = {
        "_comment": (
            "Semaines où CHEF accepte une garde (L1 ou L2). "
            "2028_H2 a volontairement 1 seule semaine pour tester le 'max selon dispo'."
        ),
        "round_id": round_id,
        "chef_id": "HOPAchef",
        "available_weeks": available,
    }
    write(ROOT / "data" / "inputs" / "chef_availability" / f"{round_id}.json", doc, force)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="écraser les fichiers existants")
    args = parser.parse_args()

    inputs = ROOT / "data" / "inputs"
    for sub in ("periods", "availability", "chef_availability"):
        (inputs / sub).mkdir(parents=True, exist_ok=True)

    print("Inputs de base :")
    write(
        inputs / "people.json",
        {
            "_comment": (
                "percent = taux d'activité. role=chef pour le chef de service HOPA (placé en premier, "
                "non crédité). Les ids sont utilisés partout ailleurs."
            ),
            "people": PEOPLE,
        },
        args.force,
    )
    write(
        inputs / "params.json",
        {
            "_comment": (
                "Paramètres d'algorithme modifiables. holiday_weight = poids du crédit "
                "fériés dans le choix des personnes (0 = ignoré)."
            ),
            "hopa_share": 0.67,
            "holiday_weight": 0.2,
            "chef_prefer_non_holiday": True,
            "weight_fairness_by_percent": True,
            "min_one_hopa_per_week": True,
        },
        args.force,
    )
    write(
        inputs / "credits_initial.json",
        {
            "_comment": (
                "Crédits au départ du 1er round. Un crédit positif = la personne a déjà "
                "fait trop de gardes; négatif = elle en doit. Laisser à 0 pour le 1er round."
            ),
            "chef_history": {"l1": 0, "l2": 0},
            "people": {},
        },
        args.force,
    )

    print("\nPériodes :")
    for round_id, index, label, start, end in ROUNDS:
        weeks = weeks_between(start, end)
        if len(weeks) != 26:
            raise SystemExit(f"{round_id}: {len(weeks)} semaines au lieu de 26 — arrêt.")
        holidays = [
            {"date": day.isoformat(), "name": name}
            for day, name in holidays_between(start, end)
        ]
        write(
            inputs / "periods" / f"{round_id}.json",
            {
                "_comment": (
                    "Semaines ISO à attribuer. 'holidays' = jours fériés (liste suisse); "
                    "ajouter une ligne pour un férié supplémentaire."
                ),
                "round_id": round_id,
                "round_index": index,
                "label": label,
                "weeks": weeks,
                "holidays": holidays,
            },
            args.force,
        )

    print("\nDisponibilités :")
    for round_id, _index, _label, start, end in ROUNDS:
        weeks = weeks_between(start, end)
        generate_availability(round_id, weeks, args.force)
        generate_ad_availability(round_id, weeks, args.force)

    print("\nOK. Pour tester :")
    print("  .venv/bin/python run_round.py --round 2027_H1")
    print("  .venv/bin/python run_rounds.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
