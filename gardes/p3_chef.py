"""Pipeline 3 — placer le chef de service (CHEF) en premier.

Entrées : 01_period.json, 02_people.json
Sortie  : 03_schedule_chef.json

Règle : CHEF choisit ses semaines de disponibilité. On lui donne sa cible
(calculée au pipeline 2), répartie moitié L1 / moitié L2 sur le cumul. On évite
les semaines fériées pour lui (elles sont mieux réparties via le crédit férié).
Si sa disponibilité ne permet pas la cible, on prend le maximum possible.
"""

from __future__ import annotations

from .io import warn


def _spread_indices(n: int, k: int) -> list[int]:
    """k indices répartis le plus régulièrement possible dans [0, n)."""
    if k <= 0 or n <= 0:
        return []
    k = min(k, n)
    return [min(n - 1, int((i + 0.5) * n / k)) for i in range(k)]


def run(period: dict, people_ctx: dict) -> dict:
    warnings: list[str] = []
    chef = people_ctx["chef"]
    chef_id = chef["id"]
    target = int(chef.get("target_slots") or 0)
    lines = list(chef.get("preferred_lines") or [])
    if len(lines) != target:
        warn(
            warnings,
            f"CHEF : cible {target} mais {len(lines)} ligne(s) planifiée(s), on garde {len(lines)}.",
        )
        target = len(lines)

    weeks_by_iso = {w["iso"]: w for w in period["weeks"]}
    available = [w for w in chef.get("available_weeks", []) if w in weeks_by_iso]
    if len(available) < target:
        warn(
            warnings,
            f"CHEF : seulement {len(available)} semaine(s) disponible(s) pour {target} garde(s).",
        )
        target = len(available)
        lines = lines[:target]

    params = people_ctx.get("params") or {}
    prefer_non_holiday = bool(params.get("chef_prefer_non_holiday", True))
    pool = available
    if prefer_non_holiday:
        non_holiday = [w for w in available if not weeks_by_iso[w]["is_holiday"]]
        if len(non_holiday) >= target:
            pool = non_holiday
        else:
            warn(
                warnings,
                "CHEF : pas assez de semaines non fériées disponibles, "
                "certaines gardes CHEF tombent sur un férié.",
            )

    chosen = [pool[i] for i in _spread_indices(len(pool), target)]
    chosen.sort()

    schedule_weeks = []
    for week in period["weeks"]:
        schedule_weeks.append(
            {
                "iso": week["iso"],
                "index": week["index"],
                "monday": week["monday"],
                "sunday": week["sunday"],
                "is_holiday": week["is_holiday"],
                "holidays": week["holidays"],
                "L1": None,
                "L2": None,
            }
        )
    by_iso = {w["iso"]: w for w in schedule_weeks}

    placed = []
    for week_iso, line in zip(chosen, lines):
        slot = by_iso[week_iso][line]
        if slot is not None:  # ne devrait pas arriver (une semaine = une seule garde CHEF)
            warn(warnings, f"CHEF : {week_iso} {line} déjà occupé, garde ignorée.")
            continue
        by_iso[week_iso][line] = {"person": chef_id, "group": "HOPA", "source": "chef"}
        placed.append({"week": week_iso, "line": line})

    if len(placed) < target:
        warn(warnings, f"CHEF : {len(placed)} garde(s) placée(s) sur {target} demandée(s).")

    return {
        "round_id": period["round_id"],
        "label": period.get("label", period["round_id"]),
        "weeks": schedule_weeks,
        "chef": {
            "id": chef_id,
            "target_slots": target,
            "placed": len(placed),
            "placements": placed,
        },
        "warnings": warnings,
    }
