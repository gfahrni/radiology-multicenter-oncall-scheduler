"""Orchestrateur du pipeline en 6 étapes.

Chaque étape écrit son JSON dans le dossier de sortie du round. Les étapes sont
relançables indépendamment (`--from p3`) : on recharge alors les JSON déjà
présents, que l'utilisateur peut avoir édités à la main.
"""

from __future__ import annotations

import csv
from pathlib import Path

from . import p1_period, p2_people, p3_chef, p4_assign, p5_planning, p6_credits
from .io import DataError, fmt_signed, load_json, round_floats, save_json, warn

STAGES = ("p1", "p2", "p3", "p4", "p5", "p6")
STAGE_FILES = {
    "p1": "01_period.json",
    "p2": "02_people.json",
    "p3": "03_schedule_chef.json",
    "p4": "04_schedule.json",
    "p5": "05_planning.json",
    "p6": "06_credits.json",
}


def discover_rounds(data_dir: str | Path) -> list[str]:
    """Liste les rounds disponibles, triés par round_index puis round_id."""
    periods_dir = Path(data_dir) / "inputs" / "periods"
    if not periods_dir.exists():
        raise DataError(f"Dossier de périodes introuvable : {periods_dir}")
    found = []
    for path in periods_dir.glob("*.json"):
        doc = load_json(path)
        found.append((int(doc.get("round_index") or 0), doc.get("round_id") or path.stem))
    found.sort(key=lambda item: (item[0], item[1]))
    if not found:
        raise DataError("Aucune période trouvée dans data/inputs/periods.")
    return [round_id for _index, round_id in found]


def stage_index(stage: str) -> int:
    try:
        return STAGES.index(stage)
    except ValueError as exc:
        raise DataError(f"Étape inconnue : {stage} (attendu p1..p6)") from exc


def load_optional(path: Path, default):
    return load_json(path) if path.exists() else default


def run_round(
    round_id: str,
    data_dir: str | Path,
    out_dir: str | Path,
    credits_path: str | Path | None = None,
    start_stage: str = "p1",
    stop_stage: str = "p6",
    log=print,
) -> dict:
    data_dir = Path(data_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    start = stage_index(start_stage)
    stop = stage_index(stop_stage)
    if start > stop:
        raise DataError("--from doit précéder --to.")

    inputs = data_dir / "inputs"
    paths: dict[str, Path] = {stage: out_dir / STAGE_FILES[stage] for stage in STAGES}
    warnings: list[str] = []
    docs: dict[str, dict] = {}

    def prior(stage: str) -> dict:
        path = paths[stage]
        if not path.exists():
            raise DataError(
                f"Pour reprendre à {start_stage}, le fichier {path} est requis. "
                f"Relance d'abord les étapes précédentes."
            )
        return load_json(path)

    # --- chargement des inputs bruts nécessaires aux étapes demandées ------
    people_doc = load_json(inputs / "people.json") if start <= 1 else None
    params_doc = load_optional(inputs / "params.json", {}) if start <= 1 else {}
    credits_doc = None
    if start <= 1 or stop >= 5:
        credits_doc = (
            load_json(credits_path)
            if credits_path
            else load_json(inputs / "credits_initial.json")
        )

    # --- p1 ----------------------------------------------------------------
    if start <= 0:
        period_doc = load_json(inputs / "periods" / f"{round_id}.json")
        docs["p1"] = p1_period.run(period_doc)
        save_json(paths["p1"], round_floats(docs["p1"]))
        log(f"[{round_id}] p1 période : {docs['p1']['n_weeks']} semaines")
    else:
        docs["p1"] = prior("p1")

    # --- p2 ----------------------------------------------------------------
    if start <= 1 and stop >= 1:
        availability_path = inputs / "availability" / f"{round_id}.json"
        availability_doc = load_optional(availability_path, {"unavailable": {}})
        if not availability_path.exists():
            warn(warnings, f"Pas de fichier de disponibilités pour {round_id} (tout le monde dispo).")
        chef_path = inputs / "chef_availability" / f"{round_id}.json"
        if not chef_path.exists():
            raise DataError(f"Fichier de disponibilités CHEF introuvable : {chef_path}")
        docs["p2"] = p2_people.run(
            docs["p1"],
            people_doc,
            availability_doc,
            load_json(chef_path),
            credits_doc,
            params_doc,
        )
        save_json(paths["p2"], round_floats(docs["p2"]))
        log(
            f"[{round_id}] p2 personnes : quotas L1 {docs['p2']['quotas']['L1']} "
            f"L2 {docs['p2']['quotas']['L2']} / CHEF {docs['p2']['chef']['target_slots']} garde(s)"
        )
    elif start > 1 and stop >= 1:
        docs["p2"] = prior("p2")

    # --- p3 ----------------------------------------------------------------
    if start <= 2 and stop >= 2:
        docs["p3"] = p3_chef.run(docs["p1"], docs["p2"])
        save_json(paths["p3"], round_floats(docs["p3"]))
        log(f"[{round_id}] p3 CHEF : {docs['p3']['chef']['placed']} garde(s) placée(s)")
    elif start > 2 and stop >= 2:
        docs["p3"] = prior("p3")

    # --- p4 ----------------------------------------------------------------
    if start <= 3 and stop >= 3:
        docs["p4"] = p4_assign.run(docs["p1"], docs["p2"], docs["p3"], docs["p2"].get("params"))
        save_json(paths["p4"], round_floats(docs["p4"]))
        log(
            f"[{round_id}] p4 répartition : {docs['p4']['group_counts']['L1']} (L1) "
            f"{docs['p4']['group_counts']['L2']} (L2)"
        )
    elif start > 3 and stop >= 3:
        docs["p4"] = prior("p4")

    # --- p5 ----------------------------------------------------------------
    if start <= 4 and stop >= 4:
        docs["p5"] = p5_planning.run(docs["p1"], docs["p2"], docs["p4"])
        save_json(paths["p5"], round_floats(docs["p5"]))
        csv_path = out_dir / "planning.csv"
        write_planning_csv(docs["p5"], csv_path)
        log(f"[{round_id}] p5 planning : {docs['p5']['stats']['filled']}/{docs['p5']['stats']['slots_total']} créneaux")
    elif start > 4 and stop >= 4:
        docs["p5"] = prior("p5")

    # --- p6 ----------------------------------------------------------------
    if start <= 5 and stop >= 5:
        docs["p6"] = p6_credits.run(docs["p1"], docs["p2"], docs["p5"], credits_doc)
        log(f"[{round_id}] p6 crédits : {len(docs['p6']['under_target'])} personne(s) en retard")
    elif start > 5 and stop >= 5:
        docs["p6"] = prior("p6")

    for stage in STAGES:
        if stage in docs:
            for message in docs[stage].get("warnings") or []:
                warn(warnings, f"{stage} : {message}")

    if start <= 5 and stop >= 5:
        # le rapport du round regroupe les avertissements de toutes les étapes
        for message in warnings:
            warn(docs["p6"]["warnings"], message)
        save_json(paths["p6"], round_floats(docs["p6"]))
        (out_dir / "rapport.txt").write_text(p6_credits.render_text(docs["p6"]), encoding="utf-8")

    return {
        "round_id": round_id,
        "docs": docs,
        "paths": {k: str(v) for k, v in paths.items() if k in docs},
        "warnings": warnings,
        "out_dir": str(out_dir),
    }


def write_planning_csv(planning: dict, path: str | Path) -> None:
    """CSV lisible dans Excel (séparateur ';', encodage UTF-8 BOM)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh, delimiter=";")
        writer.writerow(
            ["Semaine", "Lundi", "Dimanche", "Férié", "L1", "Groupe L1", "% L1", "L2", "Groupe L2", "% L2"]
        )
        for week in planning["weeks"]:
            l1 = week["L1"] or {}
            l2 = week["L2"] or {}
            holidays = " / ".join(h["name"] for h in week["holidays"])
            writer.writerow(
                [
                    week["iso"],
                    week["monday"],
                    week["sunday"],
                    holidays,
                    l1.get("person", ""),
                    l1.get("group", ""),
                    l1.get("percent", ""),
                    l2.get("person", ""),
                    l2.get("group", ""),
                    l2.get("percent", ""),
                ]
            )


def write_all_planning_csv(plannings: list[tuple[str, dict]], path: str | Path) -> None:
    """CSV combiné de tous les rounds (une ligne par semaine)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh, delimiter=";")
        writer.writerow(
            ["Round", "Semaine", "Lundi", "Dimanche", "Férié", "L1", "Groupe L1", "% L1", "L2", "Groupe L2", "% L2"]
        )
        for round_id, planning in plannings:
            for week in planning["weeks"]:
                l1 = week["L1"] or {}
                l2 = week["L2"] or {}
                holidays = " / ".join(h["name"] for h in week["holidays"])
                writer.writerow(
                    [
                        round_id,
                        week["iso"],
                        week["monday"],
                        week["sunday"],
                        holidays,
                        l1.get("person", ""),
                        l1.get("group", ""),
                        l1.get("percent", ""),
                        l2.get("person", ""),
                        l2.get("group", ""),
                        l2.get("percent", ""),
                    ]
                )


def print_round_table(docs: dict) -> None:
    """Tableau console compact (pratique pour tester le matin)."""
    planning = docs["p5"]
    credits = docs["p6"]
    print()
    print(
        f"  {credits['round_id']:<10} {planning['stats']['filled']:>2}/{planning['stats']['slots_total']} créneaux"
        f" | HOPA {planning['stats']['hopa_share']:.1%}"
        f" | fériés {planning['stats']['holiday_slots']}"
        f" | CHEF {planning['stats']['chef_slots']}"
    )
    width = max(10, max(len(p["person"]) for p in planning["by_person"]))
    sep = "  " + "-" * (width + 60)
    print(sep)
    print(
        f"  {'Personne':<{width}} {'Gr.':<5} {'%':>3} {'L1':>5} {'L2':>5} {'Fériés':>6} "
        f"{'Crédit L1':>9} {'Crédit L2':>9}  Statut"
    )
    print(sep)
    for person in planning["by_person"]:
        pid = person["person"]
        info = credits["people"].get(pid, {})
        if info.get("role") == "chef":
            print(
                f"  {pid:<{width}} {person['group']:<5} {person['percent']:>3.0f} {person['L1']:>5} "
                f"{person['L2']:>5} {person['holiday']:>6} {'—':>9} {'—':>9}  non crédité"
            )
            continue
        statuses = [info.get("status_l1"), info.get("status_l2")]
        status = "retard" if "retard" in statuses else ("avance" if "avance" in statuses else "ok")
        print(
            f"  {pid:<{width}} {person['group']:<5} {person['percent']:>3.0f} {person['L1']:>5} {person['L2']:>5}"
            f" {person['holiday']:>6} {fmt_signed(info['credit_l1']):>9} {fmt_signed(info['credit_l2']):>9}  {status}"
        )
    print()
