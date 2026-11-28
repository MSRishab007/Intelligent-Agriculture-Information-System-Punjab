"""
scoring.py - the field match rule and F1, applied identically to every system and agent.

Field match rule (from the Phase 2/3 protocol): an extracted field is correct only if crop,
location and period match the reference after normalisation; the value is exact for integers,
or within +/-1% relative for decimals; and the unit is correct.

Normalisation declared here (and in eval/README.md) is the ONLY normalisation used. It is applied
to predictions and references alike. Nothing is converted, defaulted or repaired on behalf of a
system: a right number with the wrong unit, period or district is wrong.
"""

import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from agents.unified_store import LGD_CODES, resolve_district  # noqa: E402

CROP_SYNONYMS = {
    "paddy": "rice (paddy)", "rice": "rice (paddy)", "basmati": "rice (paddy)", "basmati rice": "rice (paddy)",
    "raya": "rapeseed & mustard", "mustard": "rapeseed & mustard", "rapeseed and mustard": "rapeseed & mustard",
    "chickpea": "gram", "pearl millet": "bajra", "pigeon pea": "arhar", "sesame": "sesamum",
    "summer moong": "moong", "summer mash": "mash", "american cotton": "cotton", "desi cotton": "cotton",
}


def normalize(record: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Canonical comparison form of one field, or None if it has no usable identity."""
    if not isinstance(record, dict):
        return None
    crop = re.sub(r"\s+", " ", str(record.get("crop", ""))).strip().lower()
    crop = CROP_SYNONYMS.get(crop, crop)
    lgd = record.get("location_lgd")
    try:
        lgd = int(lgd)
    except (TypeError, ValueError):
        resolved = resolve_district(record.get("location_name"))
        lgd = resolved[0] if resolved else None
    if lgd not in LGD_CODES.values():
        lgd = None
    value = record.get("value")
    try:
        value = None if value is None else float(value)
    except (TypeError, ValueError):
        value = None
    if value is not None and value != value:
        value = None
    return {
        "crop": crop,
        "location_lgd": lgd,
        "period": str(record.get("period", "")).strip(),
        "variable": str(record.get("variable", "")).strip().upper(),
        "unit": str(record.get("unit", "")).strip().lower(),
        "value": value,
    }


def values_match(pred: Optional[float], ref: Optional[float]) -> bool:
    if ref is None or pred is None:
        return ref is None and pred is None  # both explicitly coded missing
    if float(ref).is_integer():
        return abs(pred - ref) < 1e-6
    return abs(pred - ref) <= 0.01 * abs(ref)


def field_matches(pred: Dict[str, Any], ref: Dict[str, Any]) -> bool:
    return (pred["crop"] == ref["crop"] and pred["location_lgd"] == ref["location_lgd"]
            and pred["location_lgd"] is not None and pred["period"] == ref["period"]
            and pred["variable"] == ref["variable"] and pred["unit"] == ref["unit"]
            and values_match(pred["value"], ref["value"]))


def identity(field: Dict[str, Any]) -> Tuple[Any, ...]:
    return (field["crop"], field["location_lgd"], field["period"], field["variable"])


def score(predictions: List[Dict[str, Any]], references: List[Dict[str, Any]], coverage: str = "full") -> Dict[str, Any]:
    """
    Greedy one-to-one matching. Recall is over ALL reference fields.
    coverage="full"   : the reference lists every field on the input; precision is over all predictions.
    coverage="sample" : the reference is a checked sample of a larger table (like the instructor's
                        10-15 field answer key); a prediction can only be judged if the key holds a
                        field with the same crop, location, period and variable, so precision is
                        over those predictions.
    """
    preds = [p for p in (normalize(x) for x in predictions) if p]
    refs = [r for r in (normalize(x) for x in references) if r]
    if coverage == "sample":
        keyed = {identity(r) for r in refs}
        preds = [p for p in preds if identity(p) in keyed]
    used, correct = set(), 0
    for pred in preds:
        for index, ref in enumerate(refs):
            if index not in used and field_matches(pred, ref):
                used.add(index)
                correct += 1
                break
    precision = correct / len(preds) if preds else (1.0 if not refs else 0.0)
    recall = correct / len(refs) if refs else (1.0 if not preds else 0.0)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"correct": correct, "predicted": len(preds), "reference": len(refs),
            "precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4)}


def macro(scores: List[Dict[str, Any]], key: str = "f1") -> float:
    return round(sum(s[key] for s in scores) / len(scores), 4) if scores else 0.0


def parse_model_json(raw_text: str) -> List[Dict[str, Any]]:
    """Read the JSON a model printed. No repair beyond stripping a code fence and trailing commas."""
    if not raw_text:
        return []
    text = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    text = re.sub(r",\s*([\]}])", r"\1", text)
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        parsed = []
        for match in re.finditer(r"\{[^{}]+\}", text, re.DOTALL):
            try:
                parsed.append(json.loads(re.sub(r",\s*}", "}", match.group(0))))
            except json.JSONDecodeError:
                continue
    if isinstance(parsed, dict):
        parsed = [parsed]
    return [p for p in parsed if isinstance(p, dict)]
