"""Synthèse multi-rounds (les 3 ans / 6 semestres)."""

from __future__ import annotations

from pathlib import Path

from .io import fmt_signed, round_floats, save_json, warn


def build(round_results: list[dict]) -> dict:
    if not round_results:
        raise ValueError("Aucun round à synthétiser.")
    last_credits = round_results[-1]["docs"]["p6"]
    people_ctx = round_results[-1]["docs"]["p2"]
    rounds = []
    warnings: list[str] = []
    seen_warnings: set[str] = set()
    for result in round_results:
        summary = result["docs"]["p6"]["summary"]
        rounds.append(
            {
                "round_id": summary["round_id"],
                "n_weeks": summary["n_weeks"],
                "hopa_slots": summary["hopa_slots"],
                "hopb_slots": summary["hopb_slots"],
                "hopa_share": summary["hopa_share"],
                "holiday_slots": summary["holiday_slots"],
                "chef_slots": summary["chef_slots"],
                "unassigned": summary["unassigned"],
                "under_target": result["docs"]["p6"].get("under_target", []),
            }
        )
        if summary["unassigned"]:
            warn(warnings, f"{summary['round_id']} : {summary['unassigned']} créneau(x) non pourvu(s).")
        for message in result.get("warnings", []):
            if message in seen_warnings:
                continue
            seen_warnings.add(message)
            warn(warnings, f"{summary['round_id']} : {message}")

    people: dict[str, dict] = {}
    for person in people_ctx["people"]:
        pid = person["id"]
        info = last_credits["people"].get(pid, {})
        done_l1 = info.get("done_l1", 0)
        done_l2 = info.get("done_l2", 0)
        credit_l1 = float(info.get("credit_l1", 0) or 0)
        credit_l2 = float(info.get("credit_l2", 0) or 0)
        people[pid] = {
            "name": person.get("name", pid),
            "group": person["group"],
            "percent": person["percent"],
            "role": person["role"],
            "done_l1": done_l1,
            "done_l2": done_l2,
            "done_total": done_l1 + done_l2,
            "done_holiday": info.get("done_holiday", 0),
            "target_l1_cum": done_l1 - credit_l1,
            "target_l2_cum": done_l2 - credit_l2,
            "credit_l1": credit_l1,
            "credit_l2": credit_l2,
            "holiday_credit": float(info.get("holiday_credit", 0) or 0),
        }
        if abs(credit_l1) > 1.0 or abs(credit_l2) > 1.0:
            warn(
                warnings,
                f"{pid} : crédit résiduel important L1 {fmt_signed(credit_l1)} / L2 {fmt_signed(credit_l2)} "
                "après le dernier round (la répartition n'est pas parfaitement équilibrée).",
            )

    cumulative = {
        "rounds_done": len(rounds),
        "slots": sum(r["n_weeks"] for r in rounds) * 2,
        "hopa_slots": sum(r["hopa_slots"] for r in rounds),
        "hopb_slots": sum(r["hopb_slots"] for r in rounds),
        "chef_slots": sum(r["chef_slots"] for r in rounds),
        "holiday_slots": sum(r["holiday_slots"] for r in rounds),
    }
    total_slots = cumulative["slots"]
    hopa_slots = cumulative["hopa_slots"]
    balance = {}
    for group in ("HOPA", "HOPB"):
        members = [
            p
            for p in people.values()
            if p["group"] == group and p["role"] == "standard" and p["percent"] > 0
        ]
        for line in ("l1", "l2"):
            values = [p[f"done_{line}"] for p in members]
            per_fte = [p[f"done_{line}"] / (p["percent"] / 100.0) for p in members]
            balance[f"{group}_{line}"] = {
                "min": min(values) if values else None,
                "max": max(values) if values else None,
                "spread": (max(values) - min(values)) if values else None,
                "per_fte_min": min(per_fte) if per_fte else None,
                "per_fte_max": max(per_fte) if per_fte else None,
                "per_fte_spread": (max(per_fte) - min(per_fte)) if per_fte else None,
            }

    return round_floats(
        {
            "rounds": rounds,
            "cumulative": cumulative,
            "hopa_share": round(hopa_slots / total_slots, 4) if total_slots else None,
            "target_hopa_share": people_ctx.get("hopa_share"),
            "balance": balance,
            "people": people,
            "warnings": warnings,
        }
    )


def render_markdown(summary: dict) -> str:
    cum = summary["cumulative"]
    lines = [
        "# Synthèse des 6 rounds (2027–2029)",
        "",
        f"- Rounds traités : {cum['rounds_done']} ({cum['slots']} créneaux)",
        f"- Part HOPA réelle : {summary['hopa_share']:.2%}"
        f" (cible {summary['target_hopa_share']:.0%})",
        f"- Créneaux fériés : {cum['holiday_slots']} — gardes CHEF : {cum['chef_slots']}",
        "",
        "## Équilibre par groupe",
        "",
        "| Groupe | L1 brut min–max (écart) | L1 par 100 % | L2 brut min–max (écart) | L2 par 100 % |",
        "|---|---|---|---|---|",
    ]
    for group in ("HOPA", "HOPB"):
        b1 = summary["balance"][f"{group}_l1"]
        b2 = summary["balance"][f"{group}_l2"]
        lines.append(
            f"| {group} | {b1['min']}–{b1['max']} ({b1['spread']}) | "
            f"{b1['per_fte_min']:.2f}–{b1['per_fte_max']:.2f} (écart {b1['per_fte_spread']:.2f}) | "
            f"{b2['min']}–{b2['max']} ({b2['spread']}) | "
            f"{b2['per_fte_min']:.2f}–{b2['per_fte_max']:.2f} (écart {b2['per_fte_spread']:.2f}) |"
        )
    lines += [
        "",
        "Lecture : « par 100 % » = gardes / taux d'activité. Les écarts résiduels "
        "de fin de round (≤ 1 garde) sont repris automatiquement au round suivant.",
        "",
        "## Détail par personne",
        "",
        "| Personne | Groupe | % | L1 fait/cible | L2 fait/cible | Total | Fériés | Crédit L1 / L2 |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    order = {"HOPA": 0, "HOPB": 1}
    for pid, p in sorted(
        summary["people"].items(),
        key=lambda kv: (order.get(kv[1]["group"], 9), 0 if kv[1]["role"] == "chef" else 1, kv[0]),
    ):
        if p["role"] == "chef":
            l1_txt = f"{p['done_l1']} / —"
            l2_txt = f"{p['done_l2']} / —"
            credit_txt = "— / —"
        else:
            l1_txt = f"{p['done_l1']} / {p['target_l1_cum']:.1f}"
            l2_txt = f"{p['done_l2']} / {p['target_l2_cum']:.1f}"
            credit_txt = f"{fmt_signed(p['credit_l1'])} / {fmt_signed(p['credit_l2'])}"
        lines.append(
            f"| {pid} | {p['group']} | {p['percent']:.0f}% | {l1_txt} | {l2_txt} | "
            f"{p['done_total']} | {p['done_holiday']} | {credit_txt} |"
        )
    lines += [
        "",
        "## Rounds",
        "",
        "| Round | Semaines | HOPA | HOPB | Part HOPA | Fériés | CHEF | Non pourvus | En retard |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in summary["rounds"]:
        lines.append(
            f"| {r['round_id']} | {r['n_weeks']} | {r['hopa_slots']} | {r['hopb_slots']} | "
            f"{r['hopa_share']:.1%} | {r['holiday_slots']} | {r['chef_slots']} | {r['unassigned']} | "
            f"{', '.join(r['under_target']) or '—'} |"
        )
    residuals = [
        (pid, p)
        for pid, p in summary["people"].items()
        if p["role"] != "chef" and (abs(p["credit_l1"]) > 0.01 or abs(p["credit_l2"]) > 0.01)
    ]
    residuals.sort(key=lambda item: item[1]["credit_l1"] + item[1]["credit_l2"])
    lines += ["", "## Crédits résiduels", ""]
    if residuals:
        lines.append(
            "Écarts de fin de round (arrondis entiers + rattrapage) : ils sont repris "
            "automatiquement au round suivant."
        )
        lines.append("")
        for pid, p in residuals:
            lines.append(f"- {pid} : L1 {fmt_signed(p['credit_l1'])}, L2 {fmt_signed(p['credit_l2'])}")
    else:
        lines.append("Aucun écart résiduel.")
    lines += ["", "## Points d'attention", ""]
    if summary["warnings"]:
        for message in summary["warnings"]:
            lines.append(f"- {message}")
    else:
        lines.append("Aucun.")
    lines.append("")
    return "\n".join(lines)


def write(summary: dict, json_path, md_path) -> None:
    save_json(json_path, summary)
    Path(md_path).write_text(render_markdown(summary), encoding="utf-8")
