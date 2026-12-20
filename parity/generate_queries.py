"""Generate the page-parity query list from a Power BI report definition (PBIR).

For every page (hidden pages included) the generator writes ``queries/<page-slug>.json`` with:
  * one DAX ``EVALUATE`` per distinct data-visual shape: the visual's group-by columns,
    its static filters and its measures;
  * one "default state" query per page: every distinct measure the page binds, no grouping;
  * a ``skipped`` list: every visual (or filter) the generator could not translate fully.

Only the report definition is read. Nothing is executed and no model is touched.
Usage:  python generate_queries.py <report-definition-folder> [--out DIR]
        (or set PARITY_REPORT_DEFINITION)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

NON_DATA_TYPES = {
    "textbox", "shape", "basicShape", "image", "actionButton", "pageNavigator",
    "bookmarkNavigator", "button",
}
COMPARISON = {0: "=", 1: ">", 2: ">=", 3: "<", 4: "<="}


class Untranslatable(Exception):
    """A field or filter the generator cannot turn into DAX."""


# --------------------------------------------------------------------------- DAX text

def dax_table(name: str) -> str:
    return "'" + name.replace("'", "''") + "'"


def dax_column(table: str, column: str) -> str:
    return f"{dax_table(table)}[{column.replace(']', ']]')}]"


def dax_measure(name: str) -> str:
    return f"[{name.replace(']', ']]')}]"


def dax_string(text: str) -> str:
    return '"' + text.replace('"', '""') + '"'


_NUM = re.compile(r"^(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)([LDM])$")
_DATETIME = re.compile(r"^datetime'(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?)?'$")


def literal_to_dax(value: str) -> str:
    if value == "null":
        return "BLANK()"
    if value in ("true", "false"):
        return value.upper()
    if len(value) >= 2 and value[0] == "'" and value[-1] == "'":
        return dax_string(value[1:-1].replace("''", "'"))
    m = _NUM.match(value)
    if m:
        return m.group(1)
    m = _DATETIME.match(value)
    if m:
        y, mo, d, h, mi, s = (int(x) if x else 0 for x in m.groups())
        base = f"DATE({y}, {mo}, {d})"
        return base if (h, mi, s) == (0, 0, 0) else f"{base} + TIME({h}, {mi}, {s})"
    raise Untranslatable(f"literal {value!r}")


# --------------------------------------------------------------------------- filters

def _entity(source_ref: dict, sources: dict[str, str]) -> str:
    if "Entity" in source_ref:
        return source_ref["Entity"]
    if "Source" in source_ref:
        try:
            return sources[source_ref["Source"]]
        except KeyError:
            raise Untranslatable(f"unknown source {source_ref['Source']}")
    raise Untranslatable("source reference")


def _column_expr(node: dict, sources, cols: set) -> str:
    if "Column" not in node:
        raise Untranslatable("filter on " + next(iter(node), "?"))  # e.g. a measure
    c = node["Column"]
    table = _entity(c["Expression"]["SourceRef"], sources)
    cols.add((table, c["Property"]))
    return dax_column(table, c["Property"])


def _literal(node: dict) -> str:
    if "Literal" not in node:
        raise Untranslatable("non-literal comparison value")
    return node["Literal"]["Value"]


def condition_to_dax(cond: dict, sources: dict[str, str], cols: set) -> str:
    (kind, body), = cond.items()
    if kind == "In":
        if "Table" in body:
            raise Untranslatable("In over a subquery")
        exprs = [_column_expr(e, sources, cols) for e in body["Expressions"]]
        rows = body["Values"]
        has_null = any(len(r) == 1 and _literal(r[0]) == "null" for r in rows)
        rows = [r for r in rows if not (len(r) == 1 and _literal(r[0]) == "null")]
        if len(exprs) == 1:
            vals = ", ".join(literal_to_dax(_literal(r[0])) for r in rows)
            out = f"{exprs[0]} IN {{{vals}}}"
            return f"({out} || ISBLANK({exprs[0]}))" if has_null else out
        if has_null:
            raise Untranslatable("null inside a multi-column In")
        tuples = ", ".join("(" + ", ".join(literal_to_dax(_literal(v)) for v in r) + ")" for r in rows)
        return f"({', '.join(exprs)}) IN {{{tuples}}}"
    if kind == "Comparison":
        left = _column_expr(body["Left"], sources, cols)
        right = _literal(body["Right"])
        if body["ComparisonKind"] not in COMPARISON:
            raise Untranslatable(f"comparison kind {body['ComparisonKind']}")
        if right == "null":
            if body["ComparisonKind"] != 0:
                raise Untranslatable("ordered comparison with null")
            return f"ISBLANK({left})"
        return f"{left} {COMPARISON[body['ComparisonKind']]} {literal_to_dax(right)}"
    if kind == "Not":
        return f"NOT({condition_to_dax(body['Expression'], sources, cols)})"
    if kind in ("And", "Or"):
        op = "&&" if kind == "And" else "||"
        return f"({condition_to_dax(body['Left'], sources, cols)} {op} {condition_to_dax(body['Right'], sources, cols)})"
    raise Untranslatable(f"condition {kind}")


def filter_body_to_dax(body: dict) -> str:
    """One filter body ({From, Where}) -> a DAX table filter argument."""
    sources = {s["Name"]: s["Entity"] for s in body.get("From", []) if "Entity" in s}
    parts, cols = [], set()
    for w in body.get("Where", []):
        parts.append(condition_to_dax(w["Condition"], sources, cols))
    if not parts:
        raise Untranslatable("filter without a condition")
    tables = {t for t, _ in cols}
    if len(tables) != 1:
        raise Untranslatable("filter spans several tables")
    table = next(iter(tables))
    all_cols = ", ".join(dax_column(table, c) for c in sorted({c for _, c in cols}))
    return f"KEEPFILTERS(FILTER(ALL({all_cols}), {' && '.join(parts)}))"


def translate_filters(filter_config: dict | None, where: str) -> tuple[list[str], list[dict]]:
    """Returns (dax filters, problems). A problem is {reason, detail}."""
    out, problems = [], []
    for f in (filter_config or {}).get("filters", []):
        if "filter" not in f:  # drillthrough / passthrough with no stored values
            problems.append({"reason": "filter without values", "detail": f.get("name", "")})
            continue
        try:
            if f.get("type") in ("TopN", "RelativeDate", "RelativeTime", "Tuple"):
                raise Untranslatable(f"filter type {f['type']}")
            out.append(filter_body_to_dax(f["filter"]))
        except Untranslatable as e:
            problems.append({"reason": "filter not translated", "detail": f"{f.get('name', '')}: {e}"})
    return out, problems


# --------------------------------------------------------------------------- visuals

def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "page"


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def is_slicer(v: dict) -> bool:
    return "slicer" in v.get("visualType", "").lower()


def slicer_selection(v: dict) -> dict | None:
    for g in (v.get("objects") or {}).get("general", []) or []:
        f = ((g.get("properties") or {}).get("filter") or {}).get("filter")
        if f:
            return f
    return None


def classify_fields(v: dict) -> dict:
    """Split a data visual's projections into group-by columns and measures."""
    cols, measures, bad = [], [], []
    has_param = False
    for role, state in (v.get("query") or {}).get("queryState", {}).items():
        if state.get("fieldParameters"):
            has_param = True
        for p in state.get("projections", []):
            field = p["field"]
            kind = next(iter(field))
            if kind == "Column":
                ref = (field["Column"]["Expression"]["SourceRef"]["Entity"], field["Column"]["Property"])
                if ref not in cols:
                    cols.append(ref)
            elif kind == "Measure":
                name = field["Measure"]["Property"]
                if name not in measures:
                    measures.append(name)
            else:
                bad.append(kind)
    return {"columns": cols, "measures": measures, "bad_kinds": bad, "field_parameter": has_param}


def build_dax(columns: list[tuple[str, str]], measures: list[str], filters: list[str]) -> str:
    cells = ",\n    ".join(f"{dax_string(m)}, {dax_measure(m)}" for m in measures)
    flt = "".join(f",\n    {f}" for f in filters)
    if columns:
        gb = ",\n    ".join(dax_column(t, c) for t, c in columns)
        return f"EVALUATE\nSUMMARIZECOLUMNS(\n    {gb}{flt},\n    {cells}\n)"
    row = f"ROW(\n    {cells}\n)"
    if filters:
        return f"EVALUATE\nCALCULATETABLE(\n    {row}{flt}\n)"
    return f"EVALUATE\n{row}"


def _query_id(slug: str, dax: str) -> str:
    return f"{slug}-{hashlib.sha1(dax.encode('utf-8')).hexdigest()[:10]}"


def build_page(page_dir: Path, report_filters: list[str], report_problems: list[dict]) -> dict:
    page = _read(page_dir / "page.json")
    slug = slugify(page.get("displayName", page["name"]))
    page_filters, page_problems = translate_filters(page.get("filterConfig"), "page")
    base_filters = report_filters + page_filters
    skipped = [{"visual": "(report filters)", "visual_type": "", **p, "coverage": "filter_dropped"} for p in report_problems]
    skipped += [{"visual": "(page filters)", "visual_type": "", **p, "coverage": "filter_dropped"} for p in page_problems]
    interactions = {(i["source"], i["target"]): i["type"] for i in page.get("visualInteractions", [])}

    visuals = []
    for vf in sorted((page_dir / "visuals").glob("*/visual.json")):
        d = _read(vf)
        if "visual" in d:
            visuals.append((d["name"], d["visual"], d))

    slicer_filters, slicers_applied = {}, []
    for name, v, d in visuals:
        if is_slicer(v):
            sel = slicer_selection(v)
            if sel is None:
                continue
            try:
                slicer_filters[name] = filter_body_to_dax(sel)
                slicers_applied.append(name)
            except Untranslatable as e:
                skipped.append({"visual": name, "visual_type": v["visualType"], "reason": "slicer selection not translated",
                                "detail": str(e), "coverage": "slicer_selection_not_applied"})

    def filters_for(target: str | None, own: list[str]) -> list[str]:
        applied = [f for s, f in slicer_filters.items()
                   if target is None or interactions.get((s, target)) != "NoFilter"]
        return sorted(set(base_filters + applied + own))

    queries: dict[str, dict] = {}

    def add(kind: str, visual_name: str, vtype: str, cols, measures, filters):
        dax = build_dax(cols, measures, filters)
        q = queries.setdefault(dax, {
            "id": _query_id(slug, dax), "kinds": [], "page": page.get("displayName", page["name"]),
            "visuals": [], "visual_types": [], "group_by": [f"{t}[{c}]" for t, c in cols],
            "measures": list(measures), "filters": list(filters), "dax": dax})
        if kind not in q["kinds"]:
            q["kinds"].append(kind)
        if visual_name and visual_name not in q["visuals"]:
            q["visuals"].append(visual_name)
        if vtype and vtype not in q["visual_types"]:
            q["visual_types"].append(vtype)

    page_measures: list[str] = []
    for name, v, d in visuals:
        if is_slicer(v) or v.get("visualType") in NON_DATA_TYPES or not (v.get("query") or {}).get("queryState"):
            continue
        vtype = v["visualType"]
        own, own_problems = translate_filters(d.get("filterConfig"), "visual")
        for p in own_problems:
            skipped.append({"visual": name, "visual_type": vtype, **p, "coverage": "filter_dropped"})
        fields = classify_fields(v)
        if not fields["measures"]:
            skipped.append({"visual": name, "visual_type": vtype, "reason": "no measure bound", "detail": "",
                            "coverage": "none"})
            continue
        cols = fields["columns"]
        if fields["field_parameter"]:
            skipped.append({"visual": name, "visual_type": vtype, "reason": "field parameter",
                            "detail": "the measure or column shown depends on the reader's pick", "coverage": "measures_only"})
            cols = []
        if fields["bad_kinds"]:
            skipped.append({"visual": name, "visual_type": vtype, "reason": "field kind not translated",
                            "detail": ", ".join(sorted(set(fields["bad_kinds"]))), "coverage": "measures_only"})
            cols = []
        add("visual", name, vtype, cols, fields["measures"], filters_for(name, own))
        for m in fields["measures"]:
            if m not in page_measures:
                page_measures.append(m)

    if page_measures:
        add("default", "", "", [], page_measures, filters_for(None, []))

    return {
        "page": {"id": page["name"], "slug": slug, "displayName": page.get("displayName", page["name"]),
                 "hidden": page.get("visibility") == "HiddenInViewMode"},
        "slicers_applied": slicers_applied,
        "queries": sorted(queries.values(), key=lambda q: q["id"]),
        "skipped": skipped,
    }


def generate(report_definition: Path, out_dir: Path) -> dict:
    """Write one JSON file per page; returns counts for the run summary."""
    report_definition, out_dir = Path(report_definition), Path(out_dir)
    pages_dir = report_definition / "pages"
    rpath = report_definition / "report.json"
    report_filters, report_problems = translate_filters(_read(rpath).get("filterConfig") if rpath.exists() else None, "report")
    order = []
    pj = pages_dir / "pages.json"
    if pj.exists():
        order = _read(pj).get("pageOrder", [])
    dirs = sorted(d for d in pages_dir.iterdir() if (d / "page.json").exists())
    dirs.sort(key=lambda d: (order.index(d.name) if d.name in order else len(order), d.name))
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.json"):
        old.unlink()
    summary = {"pages": 0, "queries": 0, "skipped": 0, "per_page": {}, "skipped_by_reason": {}}
    used: set[str] = set()
    for d in dirs:
        data = build_page(d, report_filters, report_problems)
        if data["page"]["slug"] in used:
            data["page"]["slug"] += "-" + d.name[:6]
            for q in data["queries"]:
                q["id"] = _query_id(data["page"]["slug"], q["dax"])
        used.add(data["page"]["slug"])
        (out_dir / f"{data['page']['slug']}.json").write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        summary["pages"] += 1
        summary["queries"] += len(data["queries"])
        summary["skipped"] += len(data["skipped"])
        summary["per_page"][data["page"]["displayName"]] = len(data["queries"])
        for s in data["skipped"]:
            key = f"{s['reason']} ({s['coverage']})"
            summary["skipped_by_reason"][key] = summary["skipped_by_reason"].get(key, 0) + 1
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("report_definition", nargs="?", default=os.environ.get("PARITY_REPORT_DEFINITION"),
                    help="the report's definition folder (contains pages/); or env PARITY_REPORT_DEFINITION")
    ap.add_argument("--out", default=str(Path(__file__).parent / "queries"))
    args = ap.parse_args(argv)
    if not args.report_definition:
        print("error: give the report definition folder or set PARITY_REPORT_DEFINITION", file=sys.stderr)
        return 2
    summary = generate(Path(args.report_definition), Path(args.out))
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
