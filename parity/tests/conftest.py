"""Test helpers: write small PBIR report folders by hand (nothing copied from a real report)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def col(table, name):
    return {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": name}}


def meas(table, name):
    return {"Measure": {"Expression": {"SourceRef": {"Entity": table}}, "Property": name}}


def proj(field):
    kind = next(iter(field))
    if kind not in ("Column", "Measure"):
        return {"field": field, "queryRef": "odd"}
    ent = field[kind]["Expression"]["SourceRef"]["Entity"]
    return {"field": field, "queryRef": f"{ent}.{field[kind]['Property']}"}


def lit(v):
    return {"Literal": {"Value": v}}


def src_col(alias, name):
    return {"Column": {"Expression": {"SourceRef": {"Source": alias}}, "Property": name}}


def in_filter(table, column, values, name="f1", type_="Categorical"):
    return {
        "name": name,
        "field": col(table, column),
        "type": type_,
        "filter": {
            "Version": 2,
            "From": [{"Name": "t", "Entity": table, "Type": 0}],
            "Where": [{"Condition": {"In": {
                "Expressions": [src_col("t", column)],
                "Values": [[lit(v)] for v in values]}}}],
        },
    }


def cmp_filter(table, column, kind, value, name="f2"):
    return {
        "name": name,
        "field": col(table, column),
        "type": "Advanced",
        "filter": {
            "Version": 2,
            "From": [{"Name": "t", "Entity": table, "Type": 0}],
            "Where": [{"Condition": {"Comparison": {
                "ComparisonKind": kind, "Left": src_col("t", column), "Right": lit(value)}}}],
        },
    }


def visual(name, vtype, roles=None, filters=None, selection=None, extra_role_keys=None):
    """roles: {role: [field, ...]}; selection: slicer filter body stored in objects.general."""
    v = {"visualType": vtype}
    if roles is not None:
        qs = {r: {"projections": [proj(f) for f in fs]} for r, fs in roles.items()}
        for r, extra in (extra_role_keys or {}).items():
            qs[r].update(extra)
        v["query"] = {"queryState": qs}
    if selection is not None:
        v["objects"] = {"general": [{"properties": {"filter": {"filter": selection}}}]}
    d = {"name": name, "position": {"x": 0, "y": 0, "width": 1, "height": 1}, "visual": v}
    if filters:
        d["filterConfig"] = {"filters": filters}
    return d


def write_report(root, pages, report_filters=None):
    """pages: list of dict(name, displayName, hidden=False, filters=None, interactions=None, visuals=[...])."""
    root = Path(root)
    defn = root / "definition"
    (defn / "pages").mkdir(parents=True)
    (defn / "pages" / "pages.json").write_text(
        json.dumps({"pageOrder": [p["name"] for p in pages]}), encoding="utf-8")
    rj = {}
    if report_filters:
        rj["filterConfig"] = {"filters": report_filters}
    (defn / "report.json").write_text(json.dumps(rj), encoding="utf-8")
    for p in pages:
        pd = defn / "pages" / p["name"]
        (pd / "visuals").mkdir(parents=True)
        pj = {"name": p["name"], "displayName": p["displayName"]}
        if p.get("hidden"):
            pj["visibility"] = "HiddenInViewMode"
        if p.get("filters"):
            pj["filterConfig"] = {"filters": p["filters"]}
        if p.get("interactions"):
            pj["visualInteractions"] = p["interactions"]
        (pd / "page.json").write_text(json.dumps(pj), encoding="utf-8")
        for v in p.get("visuals", []):
            vd = pd / "visuals" / v["name"]
            vd.mkdir()
            (vd / "visual.json").write_text(json.dumps(v), encoding="utf-8")
    return defn


@pytest.fixture
def make_report(tmp_path):
    def _make(pages, report_filters=None):
        return write_report(tmp_path / "report", pages, report_filters)
    return _make
