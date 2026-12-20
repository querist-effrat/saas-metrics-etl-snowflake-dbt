"""Comparison rules for page parity. Pure functions, no model access.

Rules (see README):
  * result rows are joined on the group-by columns; text keys are compared exactly;
  * integer vs integer: must be equal (counts);
  * any other numbers: equal within  abs(a-b) <= abs_tol + rel_tol * max(|a|, |b|);
  * blank vs 0 is its own kind, "blank vs zero";
  * a row on one side only is a difference.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import date, datetime
from decimal import Decimal


@dataclass(frozen=True)
class Tolerance:
    rel: float = 1e-9
    abs: float = 1e-6

    def as_dict(self) -> dict:
        return asdict(self)


def norm_name(name: str) -> str:
    """ADOMD returns measure aliases as '[Name]'; group columns as 'Table[Column]'."""
    return name[1:-1] if name.startswith("[") and name.endswith("]") else name


def _jsonable(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, float) and not math.isfinite(v):
        return str(v)
    return v


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, (float, Decimal)):
        return float(v)
    return None


def _is_blank(v) -> bool:
    return v is None


def _fold(key: tuple) -> tuple:
    return tuple(k.strip().casefold() if isinstance(k, str) else k for k in key)


def compare_values(a, b, tol: Tolerance) -> str | None:
    """Returns the kind of difference, or None when equal."""
    if _is_blank(a) and _is_blank(b):
        return None
    if _is_blank(a) or _is_blank(b):
        other = b if _is_blank(a) else a
        n = _num(other)
        return "blank vs zero" if n is not None and n == 0 else "blank vs value"
    na, nb = _num(a), _num(b)
    if na is not None and nb is not None:
        if isinstance(na, int) and isinstance(nb, int):
            return None if na == nb else "count"
        if math.isnan(na) and math.isnan(nb):
            return None
        return None if math.isclose(na, nb, rel_tol=tol.rel, abs_tol=tol.abs) else "value"
    if (na is None) != (nb is None):
        return "type"
    return None if a == b else "value"


def _index(rows, group_by, measures):
    out, missing = {}, set()
    for r in rows:
        r = {norm_name(k): v for k, v in r.items()}
        key = tuple(r.get(g) for g in group_by)
        out[key] = r
        for m in measures:
            if m not in r:
                missing.add(m)
    return out, missing


def compare_results(query: dict, proto_rows: list[dict], prod_rows: list[dict], tol: Tolerance) -> tuple[int, list[dict]]:
    """Returns (figures compared, differences). A figure is one measure value in one matched row."""
    group_by, measures = query["group_by"], query["measures"]
    base = {"query_id": query["id"], "visuals": query.get("visuals", [])}
    pa, miss_a = _index(proto_rows, group_by, measures)
    pb, miss_b = _index(prod_rows, group_by, measures)
    diffs: list[dict] = []

    def keydict(key):
        return {g: _jsonable(k) for g, k in zip(group_by, key)}

    only_a = [k for k in pa if k not in pb]
    only_b = [k for k in pb if k not in pa]
    folded_a, folded_b = {_fold(k) for k in only_a}, {_fold(k) for k in only_b}
    hint = "keys differ only by case or trailing space"
    for k in only_a:
        d = {**base, "measure": None, "key": keydict(k), "prototype": "present", "production": "absent",
             "kind": "row only in prototype"}
        if _fold(k) in folded_b:
            d["hint"] = hint
        diffs.append(d)
    for k in only_b:
        d = {**base, "measure": None, "key": keydict(k), "prototype": "absent", "production": "present",
             "kind": "row only in production"}
        if _fold(k) in folded_a:
            d["hint"] = hint
        diffs.append(d)

    for m in measures:
        if m in miss_a or m in miss_b:
            side = "prototype" if m in miss_a else "production"
            diffs.append({**base, "measure": m, "key": {}, "prototype": None, "production": None,
                          "kind": "column missing", "hint": f"not returned by {side}"})

    figures = 0
    for key in pa:
        if key not in pb:
            continue
        for m in measures:
            if m in miss_a or m in miss_b:
                continue
            figures += 1
            va, vb = pa[key].get(m), pb[key].get(m)
            kind = compare_values(va, vb, tol)
            if kind:
                diffs.append({**base, "measure": m, "key": keydict(key), "prototype": _jsonable(va),
                              "production": _jsonable(vb), "kind": kind})
    return figures, diffs
