"""Pipeline 6 — calculer les crédits de garde et le rapport du round.

Entrées : 01_period.json, 02_people.json, 05_planning.json, crédits d'entrée
Sortie  : 06_credits.json (+ rapport texte écrit par l'orchestrateur)

Crédit = (gardes réellement faites) - (cible). Un crédit positif signifie "a fait
plus que sa part" et sera retiré au round suivant; un crédit négatif signifie
"doit des gardes" et sera priorisé. Les crédits sont séparés L1 / L2 (la 1re
ligne est prioritaire). Les fériés sont comptés **par ligne** (colonnes
"Fériés Premiere/Deuxieme Ligne" dans l'Excel) et cumulés d'un fichier à
l'autre. En fin de round, on retire à tout le monde le minimum : seul l'écart
entre personnes a un sens, et le fichier reste lisible.

CHEF n'est pas crédité (règle du cahier des charges).

Plus de compteurs cumulés de groupe : chaque fichier Excel est autonome, et le
quota HOPA/HOPB est calculé sur ses seuls créneaux.
"""

from __future__ import annotations

from . import LINES
from .io import fmt_signed, round_floats, warn


NO_CREDIT_STATUS = "non crédité (CHEF)"


def _status(value: float, threshold: float = 1.0) -> str:
    if value <= -threshold:
        return "retard"
    if value >= threshold:
        return "avance"
    return "ok"


def _count_round(planning: dict, people_ctx: dict) -> dict[str, dict]:
    counts = {}
    for person in people_ctx["people"]:
        pid = person["id"]
        l1 = sum(1 for w in planning["weeks"] if w["L1"] and w["L1"]["person"] == pid)
        l2 = sum(1 for w in planning["weeks"] if w["L2"] and w["L2"]["person"] == pid)
        holiday_l1 = sum(
            1 for w in planning["weeks"] if w["is_holiday"] and w["L1"] and w["L1"]["person"] == pid
        )
        holiday_l2 = sum(
            1 for w in planning["weeks"] if w["is_holiday"] and w["L2"] and w["L2"]["person"] == pid
        )
        counts[pid] = {
            "L1": l1,
            "L2": l2,
            "holiday": holiday_l1 + holiday_l2,
            "holiday_l1": holiday_l1,
            "holiday_l2": holiday_l2,
        }
    return counts


def _prev_holiday_credits(previous: dict) -> tuple[float, float]:
    """Crédits fériés L1/L2 précédents, avec rétro-compatibilité."""
    h1 = previous.get("holiday_credit_l1")
    h2 = previous.get("holiday_credit_l2")
    if h1 is None and h2 is None:
        h1 = previous.get("holiday_credit", 0)
        h2 = 0
    return float(h1 or 0), float(h2 or 0)


def run(period: dict, people_ctx: dict, planning: dict, credits_in: dict) -> dict:
    warnings: list[str] = []
    n_weeks = len(period["weeks"])
    prev_people = (credits_in or {}).get("people") or {}
    prev_chef = (credits_in or {}).get("chef_history") or {}
    chef_id = people_ctx["chef"]["id"]

    week_counts = _count_round(planning, people_ctx)
    targets = planning.get("targets") or {}
    if not targets:
        warn(
            warnings,
            "05_planning.json ne contient pas de 'targets' : les crédits de ce round "
            "ne sont pas fiables (relancer p4/p5).",
        )

    people_out: dict[str, dict] = {}
    under_target: list[str] = []
    below_round: list[dict] = []
    above_round: list[dict] = []
    for person in people_ctx["people"]:
        pid = person["id"]
        counts = week_counts[pid]
        previous = prev_people.get(pid) or {}
        prev_done_l1 = int(previous.get("done_l1", 0) or 0)
        prev_done_l2 = int(previous.get("done_l2", 0) or 0)
        prev_done_holiday = int(previous.get("done_holiday", 0) or 0)
        prev_done_h1 = int(previous.get("done_holiday_l1", 0) or 0)
        prev_done_h2 = int(previous.get("done_holiday_l2", 0) or 0)
        prev_l1 = float(previous.get("credit_l1", 0) or 0)
        prev_l2 = float(previous.get("credit_l2", 0) or 0)
        prev_h1, prev_h2 = _prev_holiday_credits(previous)

        base = {
            "name": person.get("name", pid),
            "group": person["group"],
            "percent": person["percent"],
            "role": person["role"],
            "done_l1": prev_done_l1 + counts["L1"],
            "done_l2": prev_done_l2 + counts["L2"],
            "done_holiday": prev_done_holiday + counts["holiday"],
            "done_holiday_l1": prev_done_h1 + counts["holiday_l1"],
            "done_holiday_l2": prev_done_h2 + counts["holiday_l2"],
            "round_l1": counts["L1"],
            "round_l2": counts["L2"],
            "round_holiday": counts["holiday"],
            "round_holiday_l1": counts["holiday_l1"],
            "round_holiday_l2": counts["holiday_l2"],
        }

        if person["role"] == "chef":
            people_out[pid] = {
                **base,
                "credit_l1": 0.0,
                "credit_l2": 0.0,
                "holiday_credit_l1": 0.0,
                "holiday_credit_l2": 0.0,
                "holiday_credit": 0.0,
                "target_l1": None,
                "target_l2": None,
                "round_delta_l1": None,
                "round_delta_l2": None,
                "status_l1": NO_CREDIT_STATUS,
                "status_l2": NO_CREDIT_STATUS,
            }
            continue

        target_l1 = float((targets.get(pid) or {}).get("L1", 0.0))
        target_l2 = float((targets.get(pid) or {}).get("L2", 0.0))
        delta_l1 = counts["L1"] - target_l1
        delta_l2 = counts["L2"] - target_l2
        credit_l1 = prev_l1 + delta_l1
        credit_l2 = prev_l2 + delta_l2
        holiday_credit_l1 = prev_h1 + counts["holiday_l1"]
        holiday_credit_l2 = prev_h2 + counts["holiday_l2"]
        status_l1 = _status(credit_l1)
        status_l2 = _status(credit_l2)
        if status_l1 == "retard" or status_l2 == "retard":
            under_target.append(pid)
        round_delta = delta_l1 + delta_l2
        if round_delta < -0.01:
            below_round.append({"person": pid, "L1": round(delta_l1, 2), "L2": round(delta_l2, 2)})
        elif round_delta > 0.01:
            above_round.append({"person": pid, "L1": round(delta_l1, 2), "L2": round(delta_l2, 2)})
        people_out[pid] = {
            **base,
            "credit_l1": credit_l1,
            "credit_l2": credit_l2,
            "holiday_credit_l1": holiday_credit_l1,
            "holiday_credit_l2": holiday_credit_l2,
            "holiday_credit": holiday_credit_l1 + holiday_credit_l2,
            "target_l1": target_l1,
            "target_l2": target_l2,
            "round_delta_l1": delta_l1,
            "round_delta_l2": delta_l2,
            "status_l1": status_l1,
            "status_l2": status_l2,
        }

    # --- normalisation du compteur fériés -----------------------------------
    # Un compteur de fériés ne vaut que par ses écarts : retirer à tout le
    # monde les fériés de la personne la moins servie ne change aucune décision
    # de placement, et évite d'afficher 8 au lieu de 1. CHEF est exclu (toujours
    # à 0) et personne ne peut passer sous 0, puisque `floor` est le minimum.
    std = [p for p in people_ctx["people"] if p["role"] != "chef"]
    if std:
        floor = min(
            min(info["holiday_credit_l1"], info["holiday_credit_l2"])
            for info in (people_out[p["id"]] for p in std)
        )
        if floor >= 1:
            for person in std:
                info = people_out[person["id"]]
                info["holiday_credit_l1"] -= floor
                info["holiday_credit_l2"] -= floor
                info["holiday_credit"] = info["holiday_credit_l1"] + info["holiday_credit_l2"]

    hopa_l1 = sum(1 for w in planning["weeks"] if w["L1"] and w["L1"]["group"] == "HOPA")
    hopa_l2 = sum(1 for w in planning["weeks"] if w["L2"] and w["L2"]["group"] == "HOPA")
    chef_slots = sum(
        1 for w in planning["weeks"] for line in LINES if w[line] and w[line]["person"] == chef_id
    )
    holiday_slots = sum(
        1 for w in planning["weeks"] if w["is_holiday"] for line in LINES if w[line] is not None
    )

    unassigned = sum(1 for w in planning["weeks"] for line in LINES if w[line] is None)
    if unassigned:
        warn(warnings, f"{unassigned} créneau(x) non pourvu(s) ce round.")
    for pid in under_target:
        info = people_out[pid]
        warn(
            warnings,
            f"{pid} est en retard (crédit L1 {info['credit_l1']:+.2f}, "
            f"L2 {info['credit_l2']:+.2f}) : à prioriser au prochain round.",
        )
    chef_history = {
        "l1": int(prev_chef.get("l1", 0) or 0) + week_counts[chef_id]["L1"],
        "l2": int(prev_chef.get("l2", 0) or 0) + week_counts[chef_id]["L2"],
    }
    total_slots = 2 * n_weeks
    summary = {
        "round_id": period["round_id"],
        "n_weeks": n_weeks,
        "slots": total_slots,
        "hopa_slots": hopa_l1 + hopa_l2,
        "hopb_slots": total_slots - (hopa_l1 + hopa_l2),
        "hopa_share": round((hopa_l1 + hopa_l2) / total_slots, 4) if total_slots else None,
        "holiday_slots": holiday_slots,
        "chef_slots": chef_slots,
        "unassigned": unassigned,
    }

    return round_floats(
        {
            "round_id": period["round_id"],
            "label": period.get("label", period["round_id"]),
            "summary": summary,
            "people": people_out,
            "chef_history": chef_history,
            "under_target": sorted(under_target),
            "below_target_round": below_round,
            "above_target_round": above_round,
            "warnings": warnings,
        }
    )


def render_text(credits_doc: dict) -> str:
    """Rapport lisible du round, en texte brut (pas de Markdown)."""
    s = credits_doc["summary"]
    title = f"RAPPORT GARDES — {credits_doc.get('label', credits_doc['round_id'])}"
    lines = [
        title,
        "=" * len(title),
        f"Semaines : {s['n_weeks']} — créneaux : {s['slots']}",
        f"HOPA : {s['hopa_slots']} créneaux ({s['hopa_share']:.1%}) — HOPB : {s['hopb_slots']} créneaux",
        f"Semaines fériées : {s['holiday_slots']} créneaux — CHEF : {s['chef_slots']} garde(s)",
        f"Créneaux non pourvus : {s['unassigned']}",
        "",
        "CRÉDITS",
        "-" * 122,
        f"{'Personne':<10}{'Groupe':<7}{'%':>4}  {'L1 fait/cible':<14}"
        f"{'L2 fait/cible':<14}{'Fériés':>7}{'Crédit L1':>11}{'Crédit L2':>11}"
        f"{'Fériés L1/L2':>21}  Statut",
        "-" * 122,
    ]
    order = {"HOPA": 0, "HOPB": 1}
    people = sorted(
        credits_doc["people"].items(),
        key=lambda kv: (order.get(kv[1]["group"], 9), 0 if kv[1]["role"] == "chef" else 1, kv[0]),
    )
    for pid, info in people:
        t1 = info.get("target_l1")
        t2 = info.get("target_l2")
        t1_txt = f"{info['round_l1']}/{t1:.2f}" if t1 is not None else f"{info['round_l1']}/—"
        t2_txt = f"{info['round_l2']}/{t2:.2f}" if t2 is not None else f"{info['round_l2']}/—"
        if info.get("role") == "chef":
            status = NO_CREDIT_STATUS
            c1 = c2 = cum_hol = "—"
        else:
            statuses = [info.get("status_l1", ""), info.get("status_l2", "")]
            status = "retard" if "retard" in statuses else ("avance" if "avance" in statuses else "ok")
            c1 = fmt_signed(info["credit_l1"])
            c2 = fmt_signed(info["credit_l2"])
            cum_hol = (
                f"{int(round(info['holiday_credit_l1']))}/"
                f"{int(round(info['holiday_credit_l2']))}"
            )
        lines.append(
            f"{pid:<10}{info['group']:<7}{info['percent']:>4.0f}  {t1_txt:<14}"
            f"{t2_txt:<14}{info['round_holiday']:>7}{c1:>11}{c2:>11}{cum_hol:>21}  {status}"
        )
    lines += ["", "RÉPARTITION DES FÉRIÉS", ""]
    lines.append(f"{'Personne':<10}{'Groupe':<7}{'Ce fichier':>11}{'L1':>5}{'L2':>5}{'Fériés L1/L2':>14}")
    lines.append("-" * 52)
    for pid, info in people:
        if info.get("role") == "chef":
            continue
        lines.append(
            f"{pid:<10}{info['group']:<7}{info['round_holiday']:>11}"
            f"{info['round_holiday_l1']:>5}{info['round_holiday_l2']:>5}"
            f"{int(round(info['holiday_credit_l1'])):>7}/{int(round(info['holiday_credit_l2'])):<6}"
        )
    lines += [
        "",
        "Les semaines fériées sont pré-affectées en premier ; le programme minimise",
        "le nombre de fériés par personne. Le compteur Fériés L1/L2 est remis à",
        "zéro quand tout le monde a fait au moins un férié : on ne lit donc que",
        "l'écart entre personnes, jamais un total qui grossit.",
    ]
    lines += ["", "PERSONNES SOUS LA CIBLE SUR CE ROUND", ""]
    if credits_doc.get("below_target_round"):
        for entry in credits_doc["below_target_round"]:
            lines.append(
                f"- {entry['person']} : L1 {fmt_signed(entry['L1'])}, "
                f"L2 {fmt_signed(entry['L2'])} par rapport à la cible du round."
            )
    else:
        lines.append("Personne sous sa cible.")
    lines += ["", "À REPORTER AU PROCHAIN ROUND (RETARD CUMULÉ)", ""]
    if credits_doc["under_target"]:
        for pid in credits_doc["under_target"]:
            info = credits_doc["people"][pid]
            lines.append(
                f"- {pid} : crédit L1 {fmt_signed(info['credit_l1'])}, "
                f"crédit L2 {fmt_signed(info['credit_l2'])} "
                "→ devra faire plus de gardes au prochain round."
            )
    else:
        lines.append("Personne en retard sur ce round.")
    lines += ["", "AVERTISSEMENTS", ""]
    if credits_doc["warnings"]:
        for message in credits_doc["warnings"]:
            lines.append(f"- {message}")
    else:
        lines.append("Aucun.")
    lines += [
        "",
        "CHEF (chef de service HOPA) est placé en premier et n'accumule pas de crédit.",
        "Un crédit positif = gardes faites en trop ; un crédit négatif = gardes à rattraper.",
        "Fériés L1/L2 = nombre de semaines fériées de plus que la personne la moins servie.",
        "",
    ]
    return "\n".join(lines)
