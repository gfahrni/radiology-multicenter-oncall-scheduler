"""Lecture / écriture JSON et petits utilitaires communs."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any


class DataError(Exception):
    """Erreur de données lisible par l'utilisateur (fichier JSON invalide, etc.)."""


def load_json(path: str | Path) -> Any:
    path = Path(path)
    if not path.exists():
        raise DataError(f"Fichier introuvable : {path}")
    try:
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except json.JSONDecodeError as exc:
        raise DataError(f"JSON invalide dans {path} : {exc}") from exc


def save_json(path: str | Path, doc: Any) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    return path


def round_floats(value: Any, ndigits: int = 4) -> Any:
    """Arrondit récursivement les floats (sorties JSON plus lisibles)."""
    if isinstance(value, float):
        out = round(value, ndigits)
        return 0.0 if out == 0 else out
    if isinstance(value, dict):
        return {k: round_floats(v, ndigits) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [round_floats(v, ndigits) for v in value]
    return value


def fmt_signed(value: float, ndigits: int = 2) -> str:
    """Formate un nombre signé sans '-0.00'."""
    if abs(value) < 0.5 * 10 ** (-ndigits):
        value = 0.0
    return f"{value:+.{ndigits}f}"


def half_up(value: float) -> int:
    """Arrondi au plus proche, 0.5 vers le haut (au lieu du banker's rounding)."""
    if value >= 0:
        return int(math.floor(value + 0.5))
    return -int(math.floor(-value + 0.5))


def clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def warn(warnings: list[str], message: str) -> None:
    if message not in warnings:
        warnings.append(message)


def deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in (override or {}).items():
        out[key] = value
    return out
