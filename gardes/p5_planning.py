"""Pipeline 5 — produire le planning final "qui fait quelle semaine".

Entrées : 01_period.json, 02_people.json, 04_schedule.json
Sorties : 05_planning.json (+ planning.csv écrit par l'orchestrateur)

Le JSON est volontairement lisible: une entrée par semaine, avec la personne de
1re ligne et celle de 2e ligne. C'est LE fichier à regarder pour vérifier la
répartition.
"""

from __future__ import annotations

from . import GROUPS, LINES


def _slot_out(slot: dict | None, people_by_id: dict, unavailable: dict[str, set[str]], iso: str, line: str, chef_available: set[str], errors: list[str]) -> dict | None:
    if slot is None:
        return None
    pid = slot.get("person")
    person = people_by_id.get(pid)
    if person is None:
        errors.append(f"{iso} {line} : personne inconnue ({pid}).")
        return {"person": pid, "group": slot.get("group"), "percent": None, "source": slot.get("source")}
    if iso in unavailable.get(pid, set()):
        errors.append(f"{iso} {line} : {pid} est déclaré indisponible cette semaine.")
    if person["role"] == "chef" and iso not in chef_available:
        errors.append(f"{iso} {line} : {pid} (CHEF) n'a pas déclaré cette semaine disponible.")
    return {
        "person": pid,
        "name": person.get("name", pid),
        "group": person["group"],
        "percent": person["percent"],
        "source": slot.get("source", "auto"),
    }


def run(period: dict, people_ctx: dict, schedule: dict) -> dict:
    errors: list[str] = []
    notes: list[str] = []
    people_by_id = {p["id"]: p for p in people_ctx["people"]}
    unavailable = {p["id"]: set(p["unavailable"]) for p in people_ctx["people"]}
    chef_id = people_ctx["chef"]["id"]
    chef_available = set(people_ctx["chef"].get("available_weeks") or [])
    min_one_hopa = bool((people_ctx.get("params") or {}).get("min_one_hopa_per_week", True))

    weeks_out = []
    for week in schedule["weeks"]:
        out = {
            "iso": week["iso"],
            "index": week["index"],
            "monday": week["monday"],
            "sunday": week["sunday"],
            "is_holiday": week["is_holiday"],
            "holidays": week["holidays"],
        }
        for line in LINES:
            out[line] = _slot_out(
                week[line], people_by_id, unavailable, week["iso"], line, chef_available, errors
            )
        if out["L1"] and out["L2"] and out["L1"]["person"] == out["L2"]["person"]:
            errors.append(f"{week['iso']} : la même personne ({out['L1']['person']}) fait L1 et L2.")
        if (
            min_one_hopa
            and out["L1"]
            and out["L2"]
            and out["L1"].get("group") == "HOPB"
            and out["L2"].get("group") == "HOPB"
        ):
            errors.append(f"{week['iso']} : aucun HOPA sur la semaine (L1 et L2 HOPB).")
        for line in LINES:
            if out[line] is None:
                errors.append(f"{week['iso']} {line} : créneau vide.")
        weeks_out.append(out)

    # --- compteurs par personne -------------------------------------------
    by_person = []
    for person in people_ctx["people"]:
        pid = person["id"]
        weeks_done = [
            w["iso"]
            for w in weeks_out
            if (w["L1"] and w["L1"]["person"] == pid) or (w["L2"] and w["L2"]["person"] == pid)
        ]
        l1 = sum(1 for w in weeks_out if w["L1"] and w["L1"]["person"] == pid)
        l2 = sum(1 for w in weeks_out if w["L2"] and w["L2"]["person"] == pid)
        holiday = sum(
            1
            for w in weeks_out
            if w["is_holiday"]
            and ((w["L1"] and w["L1"]["person"] == pid) or (w["L2"] and w["L2"]["person"] == pid))
        )
        by_person.append(
            {
                "person": pid,
                "name": person.get("name", pid),
                "group": person["group"],
                "percent": person["percent"],
                "role": person["role"],
                "L1": l1,
                "L2": l2,
                "total": l1 + l2,
                "holiday": holiday,
                "weeks": weeks_done,
            }
        )

    # --- stats & contrôles -------------------------------------------------
    filled = sum(1 for w in weeks_out for line in LINES if w[line] is not None)
    hopa_slots = sum(1 for w in weeks_out for line in LINES if w[line] and w[line]["group"] == "HOPA")
    hopb_slots = sum(1 for w in weeks_out for line in LINES if w[line] and w[line]["group"] == "HOPB")
    holiday_slots = sum(
        1 for w in weeks_out if w["is_holiday"] for line in LINES if w[line] is not None
    )
    for line in LINES:
        actual = {g: sum(1 for w in weeks_out if w[line] and w[line]["group"] == g) for g in GROUPS}
        quota = people_ctx["quotas"][line]
        if actual != {"HOPA": quota["HOPA"], "HOPB": quota["HOPB"]}:
            notes.append(
                f"{line} : groupe HOPA {actual['HOPA']}/{quota['HOPA']}, HOPB {actual['HOPB']}/{quota['HOPB']}."
            )

    stats = {
        "n_weeks": len(weeks_out),
        "slots_total": 2 * len(weeks_out),
        "filled": filled,
        "hopa_slots": hopa_slots,
        "hopb_slots": hopb_slots,
        "hopa_share": round(hopa_slots / filled, 4) if filled else None,
        "holiday_slots": holiday_slots,
        "chef_slots": sum(1 for w in weeks_out for line in LINES if w[line] and w[line]["person"] == chef_id),
    }

    return {
        "round_id": period["round_id"],
        "label": period.get("label", period["round_id"]),
        "weeks": weeks_out,
        "by_person": by_person,
        "targets": schedule.get("targets") or {},
        "stats": stats,
        "validation": {"ok": not errors, "errors": errors, "notes": notes},
        "warnings": [f"planning invalide : {message}" for message in errors],
    }
