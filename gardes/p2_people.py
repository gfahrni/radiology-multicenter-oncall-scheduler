"""Pipeline 2 — personnes, disponibilités, crédits, quotas HOPA/HOPB, cible CHEF.

Entrées : 01_period.json, people.json, availability/<round>.json,
          chef_availability/<round>.json, credits (initial ou round précédent),
          params.json (optionnel).
Sortie  : 02_people.json

Rôle : consolider tous les inputs et calculer les quotas de groupe de la période
(67 % HOPA / 33 % HOPB). Chaque fichier est autonome : pas de compteurs cumulés
de groupe, les quotas portent sur ses seuls créneaux.
"""

from __future__ import annotations

from . import GROUPS
from .io import DataError, clamp, deep_merge, half_up, warn
from .weeks import normalize_week

DEFAULT_PARAMS = {
    "hopa_share": 0.67,
    "holiday_weight": 0.2,
    "chef_prefer_non_holiday": True,
    "min_one_hopa_per_week": True,
}


def _validate_people(people_doc: dict) -> list[dict]:
    if not isinstance(people_doc, dict):
        raise DataError("people.json doit être un objet JSON.")
    raw = people_doc.get("people")
    if not isinstance(raw, list) or not raw:
        raise DataError("people.json : champ 'people' manquant ou vide.")
    seen: set[str] = set()
    people: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            raise DataError(f"Personne invalide : {item!r}")
        pid = str(item.get("id") or "").strip()
        if not pid:
            raise DataError(f"Personne sans 'id' : {item!r}")
        if pid in seen:
            raise DataError(f"Identifiant de personne dupliqué : {pid}")
        seen.add(pid)
        group = str(item.get("group") or "").strip().upper()
        if group not in GROUPS:
            raise DataError(f"{pid} : groupe {group!r} inconnu (attendu HOPA ou HOPB).")
        role = str(item.get("role") or "standard").strip().lower()
        if role not in ("standard", "chef"):
            raise DataError(f"{pid} : rôle {role!r} inconnu (standard ou chef).")
        try:
            percent = float(item.get("percent"))
        except (TypeError, ValueError) as exc:
            raise DataError(f"{pid} : 'percent' manquant ou invalide.") from exc
        if percent < 0 or percent > 100:
            raise DataError(f"{pid} : 'percent' doit être dans [0, 100] (reçu {percent}).")
        people.append(
            {
                "id": pid,
                "name": str(item.get("name") or pid),
                "group": group,
                "percent": percent,
                "role": role,
            }
        )
    ads = [p for p in people if p["role"] == "chef"]
    if len(ads) != 1:
        raise DataError(f"people.json : il faut exactement une personne de rôle 'chef' (trouvé {len(ads)}).")
    if ads[0]["group"] != "HOPA":
        raise DataError("La personne 'chef' (chef de service) doit être dans le groupe HOPA.")
    return people


def _normalize_week_list(values, what: str, period_weeks: set[str], warnings: list[str]) -> list[str]:
    if values is None:
        return []
    if not isinstance(values, list):
        raise DataError(f"{what} : liste de semaines attendue.")
    out: list[str] = []
    for value in values:
        week = normalize_week(value)
        if week not in period_weeks:
            warn(warnings, f"{what} : semaine hors période ignorée ({week}).")
            continue
        if week not in out:
            out.append(week)
    return sorted(out)


def _credits_of(credits_doc: dict, pid: str) -> dict:
    entry = (credits_doc.get("people") or {}).get(pid) or {}
    # Rétro-compatibilité : les anciens fichiers n'avaient qu'un seul
    # holiday_credit, sans distinction L1/L2.
    h1 = entry.get("holiday_credit_l1")
    h2 = entry.get("holiday_credit_l2")
    if h1 is None and h2 is None:
        h1 = entry.get("holiday_credit", 0)
        h2 = 0
    return {
        "credit_l1": float(entry.get("credit_l1", 0) or 0),
        "credit_l2": float(entry.get("credit_l2", 0) or 0),
        "holiday_credit_l1": float(h1 or 0),
        "holiday_credit_l2": float(h2 or 0),
    }


def run(
    period: dict,
    people_doc: dict,
    availability_doc: dict,
    chef_availability_doc: dict,
    credits_doc: dict,
    params_doc: dict | None = None,
) -> dict:
    warnings: list[str] = []
    params = deep_merge(DEFAULT_PARAMS, params_doc or {})
    if not 0 < float(params["hopa_share"]) < 1:
        raise DataError("params.json : 'hopa_share' doit être strictement entre 0 et 1.")
    share = float(params["hopa_share"])

    n_weeks = int(period.get("n_weeks") or len(period["weeks"]))
    if n_weeks <= 0:
        raise DataError("Période vide.")
    period_weeks = [w["iso"] for w in period["weeks"]]
    period_week_set = set(period_weeks)

    people = _validate_people(people_doc)
    people_by_id = {p["id"]: p for p in people}
    for person in people:
        if person["percent"] == 0:
            warn(
                warnings,
                f"{person['id']} est à 0 % : aucune garde ne lui sera attribuée.",
            )

    # --- disponibilités -----------------------------------------------------
    if not isinstance(availability_doc, dict):
        raise DataError("availability : objet JSON attendu.")
    raw_unavailable = availability_doc.get("unavailable") or {}
    if not isinstance(raw_unavailable, dict):
        raise DataError("availability : champ 'unavailable' doit être un dictionnaire {id: [semaines]}.")
    for pid in raw_unavailable:
        if pid not in people_by_id:
            warn(warnings, f"availability : personne inconnue ignorée ({pid}).")
    unavailable: dict[str, list[str]] = {}
    for person in people:
        values = raw_unavailable.get(person["id"], [])
        unavailable[person["id"]] = _normalize_week_list(
            values, f"disponibilités de {person['id']}", period_week_set, warnings
        )

    # --- disponibilités CHEF --------------------------------------------------
    if not isinstance(chef_availability_doc, dict):
        raise DataError("chef_availability : objet JSON attendu.")
    chef_person = next(p for p in people if p["role"] == "chef")
    raw_ad_weeks = chef_availability_doc.get("available_weeks") or []
    chef_available = _normalize_week_list(
        raw_ad_weeks, "disponibilités CHEF", period_week_set, warnings
    )
    declared_chef = chef_availability_doc.get("chef_id")
    if declared_chef and declared_chef != chef_person["id"]:
        warn(
            warnings,
            f"chef_availability.chef_id ({declared_chef}) ne correspond pas au rôle chef ({chef_person['id']}).",
        )

    # --- état des crédits ---------------------------------------------------
    if not isinstance(credits_doc, dict):
        raise DataError("credits : objet JSON attendu.")
    known_people = set(people_by_id)
    for pid in (credits_doc.get("people") or {}):
        if pid not in known_people:
            warn(warnings, f"credits : personne inconnue ignorée ({pid}).")

    # --- quotas HOPA/HOPB par ligne (par fichier, sans historique) -----------
    # Chaque fichier Excel est autonome : le quota HOPA est simplement la part
    # HOPA des créneaux de la période. On ne tient plus de compteurs cumulés de
    # groupe (ils ne servaient qu'à rattraper des arrondis d'un round à l'autre).
    quota_total = half_up(share * 2 * n_weeks)
    if quota_total > 2 * n_weeks:
        warn(warnings, f"Quota HOPA total ({quota_total}) supérieur aux créneaux, ramené à {2 * n_weeks}.")
    quota_total = clamp(quota_total, 0, 2 * n_weeks)
    base, extra = divmod(quota_total, 2)
    quota_l1, quota_l2 = base, base
    if extra:
        quota_l1 += 1  # la 1re ligne est prioritaire
    quotas: dict[str, dict[str, int]] = {
        "L1": {"HOPA": quota_l1, "HOPB": n_weeks - quota_l1},
        "L2": {"HOPA": quota_l2, "HOPB": n_weeks - quota_l2},
    }

    # --- cible CHEF (placé en premier, non crédité) ---------------------------
    hopa_std = [p for p in people if p["group"] == "HOPA" and p["role"] == "standard"]
    if not hopa_std:
        raise DataError("Aucune personne HOPA standard.")
    hopa_weight = sum(p["percent"] for p in people if p["group"] == "HOPA")
    chef_share = chef_person["percent"] / hopa_weight if hopa_weight else 0.0
    planned_hopa = quotas["L1"]["HOPA"] + quotas["L2"]["HOPA"]
    chef_target = half_up(chef_share * planned_hopa)
    chef_target_uncapped = chef_target
    if chef_target > len(chef_available):
        warn(
            warnings,
            f"CHEF : {chef_target_uncapped} garde(s) souhaitée(s) mais seulement "
            f"{len(chef_available)} semaine(s) de disponibilité → {len(chef_available)} garde(s).",
        )
        chef_target = len(chef_available)
    chef_target = clamp(chef_target, 0, len(period_weeks))

    # répartition CHEF entre L1 et L2, moitié-moitié. On repart de l'historique
    # CHEF du fichier (colonnes "Première/Deuxième ligne" du Bilan médecins) pour
    # alterner d'un fichier à l'autre, sans compteurs cumulés de groupe.
    chef_history = (credits_doc.get("chef_history") or {}) if isinstance(credits_doc, dict) else {}
    preferred_lines: list[str] = []
    l1_count = int(chef_history.get("l1", 0) or 0)
    l2_count = int(chef_history.get("l2", 0) or 0)
    for _ in range(chef_target):
        can_l1 = l1_count < quotas["L1"]["HOPA"]
        can_l2 = l2_count < quotas["L2"]["HOPA"]
        if can_l1 and (not can_l2 or l1_count <= l2_count):
            preferred_lines.append("L1")
            l1_count += 1
        elif can_l2:
            preferred_lines.append("L2")
            l2_count += 1
        else:
            warn(warnings, "CHEF : impossible de répartir ses gardes entre L1 et L2 (quotas pleins).")
            break

    # --- document de sortie -------------------------------------------------
    people_out = []
    for person in people:
        credits = _credits_of(credits_doc, person["id"])
        if person["role"] == "chef":
            credits = {
                "credit_l1": 0.0,
                "credit_l2": 0.0,
                "holiday_credit_l1": 0.0,
                "holiday_credit_l2": 0.0,
            }
        people_out.append(
            {
                **person,
                "unavailable": unavailable[person["id"]],
                "n_unavailable": len(unavailable[person["id"]]),
                **credits,
            }
        )

    return {
        "round_id": period["round_id"],
        "label": period.get("label", period["round_id"]),
        "n_weeks": n_weeks,
        "params": params,
        "hopa_share": share,
        "quotas": quotas,
        "people": people_out,
        "chef": {
            "id": chef_person["id"],
            "name": chef_person["name"],
            "percent": chef_person["percent"],
            "available_weeks": chef_available,
            "target_slots": len(preferred_lines),
            "target_slots_uncapped": chef_target_uncapped,
            "preferred_lines": preferred_lines,
            "note": "CHEF est placé en premier, moitié L1/L2, sans crédit.",
        },
        "warnings": warnings,
    }
