"""Pipeline 4 — répartir les semaines (L1 d'abord, puis L2).

Entrées : 01_period.json, 02_people.json, 03_schedule_chef.json
Sortie  : 04_schedule.json

Algorithme (volontairement simple, glouton) :
  * les **semaines fériées** sont pré-affectées en premier, L1 et L2 ensemble :
    ce sont les semaines les plus bloquantes, et il faut éviter de concentrer
    les fériés sur les mêmes personnes. On choisit la paire qui minimise le
    nombre de fériés par personne (puis par ligne), à disponibilité et quotas
    égaux ;
  * pour chaque ligne, on calcule la cible de chaque personne : part du quota de
    son groupe, proportionnelle à son pourcentage de travail, corrigée du crédit
    accumulé (fourni par le fichier Excel) ;
  * on remplit la L1 (priorité 1) puis la L2 (priorité 2) sur les semaines
    restantes ;
  * à chaque créneau on choisit, parmi les personnes disponibles et pas encore
    occupées cette semaine-là, celle qui est la plus "en retard" par rapport à sa
    cible (écart relatif), avec une pénalité si la semaine est fériée et que la
    personne a déjà fait des fériés ;
  * les quotas HOPA/HOPB de la ligne sont des plafonds stricts; en cas
    d'impossibilité (disponibilités), on relâche le plafond et on émet un
    avertissement.
"""

from __future__ import annotations

from . import GROUPS, LINES
from .io import DataError, warn


def _weight_factor(person: dict, params: dict) -> float:
    """Poids de la personne dans l'équité (100 % = 1.0, 80 % = 0.8)."""
    if params.get("weight_fairness_by_percent", True):
        return float(person["percent"]) / 100.0
    return 1.0


def _compute_targets(people_ctx: dict, schedule: dict, params: dict) -> dict[str, dict[str, float]]:
    """Cible (nombre de gardes) de chaque personne standard, par ligne.

    Seuls les créneaux déjà remplis par une personne *hors* du pool standard
    (CHEF, édition manuelle d'un inconnu) sont déduits des quotas : un créneau
    pré-rempli par une personne standard compte déjà dans ses gardes faites,
    le déduire du quota le compterait deux fois.
    """
    std = [p for p in people_ctx["people"] if p["role"] == "standard"]
    std_ids = {p["id"] for p in std}
    weights = {p["id"]: _weight_factor(p, params) for p in std}
    targets: dict[str, dict[str, float]] = {p["id"]: {"L1": 0.0, "L2": 0.0} for p in std}
    for line in LINES:
        quota = people_ctx["quotas"][line]
        pre_used = {g: 0 for g in GROUPS}
        for week in schedule["weeks"]:
            slot = week[line]
            if (
                slot is not None
                and slot.get("group") in pre_used
                and slot.get("person") not in std_ids
            ):
                pre_used[slot["group"]] += 1
        hopa_slots = max(0, quota["HOPA"] - pre_used["HOPA"])
        hopb_slots = max(0, quota["HOPB"] - pre_used["HOPB"])
        for group, slots in (("HOPA", hopa_slots), ("HOPB", hopb_slots)):
            members = [p for p in std if p["group"] == group]
            total_weight = sum(weights[p["id"]] for p in members)
            if not members or total_weight <= 0:
                continue
            for person in members:
                targets[person["id"]][line] = slots * weights[person["id"]] / total_weight
    return targets


def run(period: dict, people_ctx: dict, schedule: dict, params: dict | None = None) -> dict:
    warnings: list[str] = []
    params = params or people_ctx.get("params") or {}
    holiday_weight = float(params.get("holiday_weight", 0.2))
    min_one_hopa = bool(params.get("min_one_hopa_per_week", True))

    std = [p for p in people_ctx["people"] if p["role"] == "standard"]
    if not std:
        raise DataError("Aucune personne standard à placer.")
    std_ids = {p["id"] for p in std}
    targets = _compute_targets(people_ctx, schedule, params)

    unavailable = {p["id"]: set(p["unavailable"]) for p in std}
    credit = {
        p["id"]: {"L1": float(p.get("credit_l1", 0)), "L2": float(p.get("credit_l2", 0))}
        for p in std
    }
    holiday_credit = {
        "L1": {p["id"]: float(p.get("holiday_credit_l1", 0)) for p in std},
        "L2": {p["id"]: float(p.get("holiday_credit_l2", 0)) for p in std},
    }
    weight = {p["id"]: _weight_factor(p, params) for p in std}
    group = {p["id"]: p["group"] for p in std}
    assigned = {p["id"]: {"L1": 0, "L2": 0} for p in std}
    holiday_done = {"L1": {p["id"]: 0 for p in std}, "L2": {p["id"]: 0 for p in std}}

    week_persons: dict[str, set[str]] = {w["iso"]: set() for w in schedule["weeks"]}
    for week in schedule["weeks"]:
        for line in LINES:
            slot = week[line]
            if slot is not None:
                pid = slot["person"]
                week_persons[week["iso"]].add(pid)
                if pid in std_ids:  # placement manuel éventuel
                    assigned[pid][line] += 1
                    if week["is_holiday"]:
                        holiday_done[line][pid] += 1

    # ------------------------------------------------------------------
    # Pré-affectation des semaines fériées (L1 et L2 ensemble)
    # ------------------------------------------------------------------
    def holiday_line(pid: str, line: str) -> float:
        return holiday_credit[line][pid] + holiday_done[line][pid]

    def holiday_total(pid: str) -> float:
        return holiday_line(pid, "L1") + holiday_line(pid, "L2")

    def line_used(line: str) -> dict[str, int]:
        counts = {g: 0 for g in GROUPS}
        for week in schedule["weeks"]:
            slot = week[line]
            if slot is not None:
                counts[slot["group"]] += 1
        return counts

    used = {"L1": line_used("L1"), "L2": line_used("L2")}

    def can_place(pid: str, line: str, week: dict) -> bool:
        if targets[pid][line] <= 0:
            return False
        if week["iso"] in unavailable[pid]:
            return False
        if pid in week_persons[week["iso"]]:
            return False
        if used[line][group[pid]] >= people_ctx["quotas"][line][group[pid]]:
            return False
        return True

    def score(pairs: list[tuple[str, str]]) -> tuple:
        totals = {pid: holiday_total(pid) for pid in std_ids}
        lines = {
            "L1": {pid: holiday_line(pid, "L1") for pid in std_ids},
            "L2": {pid: holiday_line(pid, "L2") for pid in std_ids},
        }
        for pid, line in pairs:
            totals[pid] += 1
            lines[line][pid] += 1
        max_total = max(totals.values())
        max_line = max(max(lines["L1"].values()), max(lines["L2"].values()))
        sumsq = sum(v * v for v in totals.values())
        fair = 0.0
        for pid, line in pairs:
            target = targets[pid][line]
            if target > 0:
                fair += abs(assigned[pid][line] + 1 + credit[pid][line] - target) / target
        return (max_total, max_line, sumsq, round(fair, 9), tuple(pairs))

    def place(week: dict, pairs: list[tuple[str, str]]) -> None:
        for pid, line in pairs:
            week[line] = {"person": pid, "group": group[pid], "source": "holiday"}
            week_persons[week["iso"]].add(pid)
            assigned[pid][line] += 1
            holiday_done[line][pid] += 1
            used[line][group[pid]] += 1

    holiday_weeks = [
        w for w in schedule["weeks"] if w["is_holiday"] and (w["L1"] is None or w["L2"] is None)
    ]
    if holiday_weeks:
        # Les semaines les plus contraintes (peu de monde disponible) d'abord.
        holiday_weeks.sort(
            key=lambda w: (
                sum(1 for p in std if w["iso"] not in unavailable[p["id"]]),
                w["index"],
            )
        )
        for week in holiday_weeks:
            iso = week["iso"]
            l1_open = week["L1"] is None
            l2_open = week["L2"] is None
            if not l1_open and not l2_open:
                continue

            if l1_open and l2_open:
                best = None
                for a in std:
                    if not can_place(a["id"], "L1", week):
                        continue
                    for b in std:
                        if b["id"] == a["id"]:
                            continue
                        if not can_place(b["id"], "L2", week):
                            continue
                        if (
                            min_one_hopa
                            and group[a["id"]] == "HOPB"
                            and group[b["id"]] == "HOPB"
                        ):
                            continue
                        pairs = [(a["id"], "L1"), (b["id"], "L2")]
                        scored = score(pairs)
                        if best is None or scored < best[0]:
                            best = (scored, pairs)
                if best is None:
                    warn(
                        warnings,
                        f"{iso} : aucune paire disponible pour pré-affecter la semaine fériée.",
                    )
                    continue
                pairs = best[1]
            else:
                line = "L1" if l1_open else "L2"
                other = "L2" if line == "L1" else "L1"
                force_group = None
                if (
                    min_one_hopa
                    and week[other] is not None
                    and week[other]["group"] == "HOPB"
                ):
                    force_group = "HOPA"
                best = None
                for person in std:
                    pid = person["id"]
                    if force_group is not None and group[pid] != force_group:
                        continue
                    if not can_place(pid, line, week):
                        continue
                    pairs = [(pid, line)]
                    scored = score(pairs)
                    if best is None or scored < best[0]:
                        best = (scored, pairs)
                if best is None:
                    warn(warnings, f"{iso} {line} : aucun candidat pour la semaine fériée.")
                    continue
                pairs = best[1]

            for pid, line in pairs:
                # On ne signale que les répétitions *dans ce fichier* : le cumul
                # des rounds précédents est déjà porté par les colonnes Crédit / Fériés.
                round_line = holiday_done[line][pid]
                round_total = holiday_done["L1"][pid] + holiday_done["L2"][pid]
                if round_line >= 1:
                    warn(
                        warnings,
                        f"{iso} {line} : {pid} prend un {round_line + 1}e férié sur cette "
                        "ligne dans ce fichier (aucune autre personne disponible ; "
                        "compteur fériés incrémenté).",
                    )
                elif round_total >= 1:
                    warn(
                        warnings,
                        f"{iso} {line} : {pid} prend un 2e férié dans ce fichier "
                        "(aucune autre personne disponible ; compteur fériés incrémenté).",
                    )
            place(week, pairs)

    # ------------------------------------------------------------------
    # L1 puis L2 sur les semaines restantes
    # ------------------------------------------------------------------
    for line in LINES:
        quota = people_ctx["quotas"][line]
        group_used = {g: 0 for g in GROUPS}
        for week in schedule["weeks"]:
            slot = week[line]
            if slot is not None:
                group_used[slot["group"]] += 1

        def candidates(
            week: dict, enforce_quota: bool, force_group: str | None = None
        ) -> list[dict]:
            out = []
            for person in std:
                pid = person["id"]
                if targets[pid][line] <= 0:
                    continue
                if force_group is not None and group[pid] != force_group:
                    continue
                if week["iso"] in unavailable[pid]:
                    continue
                if pid in week_persons[week["iso"]]:
                    continue
                if enforce_quota and group_used[group[pid]] >= quota[group[pid]]:
                    continue
                out.append(person)
            return out

        open_weeks = [w for w in schedule["weeks"] if w[line] is None]

        def needs_hopa(week: dict) -> bool:
            # Contrainte "au moins un HOPA par semaine": si la L1 est HOPB, la L2
            # doit être HOPA (l'inverse est couvert en remplissant la L1 d'abord).
            if not min_one_hopa or line != "L2":
                return False
            other = week.get("L1")
            return other is not None and other.get("group") == "HOPB"

        forced = [w for w in open_weeks if needs_hopa(w)]
        free = [w for w in open_weeks if not needs_hopa(w)]
        # Les semaines les plus contraintes (peu de candidats) sont traitées d'abord.
        forced.sort(key=lambda w: (len(candidates(w, False, "HOPA")), w["index"]))
        free.sort(key=lambda w: (len(candidates(w, False)), w["index"]))

        for week in forced + free:
            force_group = "HOPA" if needs_hopa(week) else None
            pool = candidates(week, True, force_group)
            relaxed = False
            if not pool and force_group is not None:
                # Garantir un HOPA est prioritaire sur le plafond de groupe.
                pool = candidates(week, False, force_group)
                relaxed = True
                if pool:
                    warn(
                        warnings,
                        f"{week['iso']} L2 : quota HOPA dépassé pour garantir un HOPA "
                        "sur la semaine.",
                    )
            if not pool:
                pool = candidates(week, True)
                relaxed = True
            if not pool:
                pool = candidates(week, False)
                relaxed = True
            if not pool:
                warn(
                    warnings,
                    f"{week['iso']} {line} : aucune personne disponible, créneau non pourvu.",
                )
                continue

            def score_person(person: dict):
                pid = person["id"]
                target = targets[pid][line]
                relative = (assigned[pid][line] + credit[pid][line] - target) / target
                holiday_penalty = 0.0
                if week["is_holiday"]:
                    holiday_penalty = holiday_weight * holiday_total(pid) / weight[pid]
                total_done = assigned[pid]["L1"] + assigned[pid]["L2"]
                return (round(relative + holiday_penalty, 9), total_done, pid)

            best = min(pool, key=score_person)
            pid = best["id"]
            week[line] = {"person": pid, "group": group[pid], "source": "auto"}
            week_persons[week["iso"]].add(pid)
            assigned[pid][line] += 1
            group_used[group[pid]] += 1
            if week["is_holiday"]:
                holiday_done[line][pid] += 1
            if force_group is not None and best["group"] != "HOPA":
                warn(
                    warnings,
                    f"{week['iso']} L2 : aucun HOPA disponible, semaine sans HOPA "
                    "(contrainte impossible avec ces disponibilités).",
                )
            if relaxed:
                warn(
                    warnings,
                    f"{week['iso']} {line} : quota de groupe relâché pour placer {pid} "
                    "(disponibilités insuffisantes).",
                )

        actual = {g: 0 for g in GROUPS}
        for week in schedule["weeks"]:
            slot = week[line]
            if slot is not None:
                actual[slot["group"]] += 1
        for g in GROUPS:
            if actual[g] != quota[g]:
                warn(
                    warnings,
                    f"{line} : {actual[g]} créneau(x) {g} pour un quota de {quota[g]}.",
                )

    missing = [
        (week["iso"], line) for week in schedule["weeks"] for line in LINES if week[line] is None
    ]
    if missing:
        warn(warnings, f"{len(missing)} créneau(x) non pourvu(s) : " + ", ".join(f"{w}/{l}" for w, l in missing))

    per_person = {}
    for person in people_ctx["people"]:
        pid = person["id"]
        holiday_l1 = sum(1 for w in schedule["weeks"] if w["is_holiday"] and (w["L1"] or {}).get("person") == pid)
        holiday_l2 = sum(1 for w in schedule["weeks"] if w["is_holiday"] and (w["L2"] or {}).get("person") == pid)
        if person["role"] == "chef":
            per_person[pid] = {
                "L1": sum(1 for w in schedule["weeks"] if w["L1"] and w["L1"]["person"] == pid),
                "L2": sum(1 for w in schedule["weeks"] if w["L2"] and w["L2"]["person"] == pid),
                "holiday": holiday_l1 + holiday_l2,
                "holiday_l1": holiday_l1,
                "holiday_l2": holiday_l2,
                "target_l1": None,
                "target_l2": None,
                "no_credit": True,
            }
        else:
            per_person[pid] = {
                "L1": assigned[pid]["L1"],
                "L2": assigned[pid]["L2"],
                "holiday": holiday_done["L1"][pid] + holiday_done["L2"][pid],
                "holiday_l1": holiday_done["L1"][pid],
                "holiday_l2": holiday_done["L2"][pid],
                "target_l1": targets[pid]["L1"],
                "target_l2": targets[pid]["L2"],
                "no_credit": False,
            }

    return {
        "round_id": period["round_id"],
        "label": period.get("label", period["round_id"]),
        "weeks": schedule["weeks"],
        "chef": schedule.get("chef"),
        "quotas": people_ctx["quotas"],
        "targets": targets,
        "per_person": per_person,
        "group_counts": {
            "L1": {g: sum(1 for w in schedule["weeks"] if w["L1"] and w["L1"]["group"] == g) for g in GROUPS},
            "L2": {g: sum(1 for w in schedule["weeks"] if w["L2"] and w["L2"]["group"] == g) for g in GROUPS},
        },
        "warnings": warnings,
    }
