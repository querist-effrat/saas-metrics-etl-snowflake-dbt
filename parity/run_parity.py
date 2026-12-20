"""Run the page-parity query list against two Power BI Desktop models and compare the results.

    python run_parity.py --prototype localhost:51234 --production localhost:51999
    python run_parity.py --list-instances          # find the ports of running Desktop models

Exit code: 0 no differences, 1 differences found, 2 the run could not start or was refused
(for example the two models report different as-of dates).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Callable

import compare
import report

ASOF_DAX = 'EVALUATE ROW("d", MAX(\'As Of\'[Date]))'
CATALOGS_DMV = "SELECT [CATALOG_NAME] FROM $SYSTEM.DBSCHEMA_CATALOGS"
WORKSPACES = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Power BI Desktop" / "AnalysisServicesWorkspaces"
ADOMD_CANDIDATES = [
    r"C:\Program Files\Microsoft Power BI Desktop\bin\Microsoft.PowerBI.AdomdClient.dll",
    r"C:\Program Files (x86)\Microsoft Power BI Desktop\bin\Microsoft.PowerBI.AdomdClient.dll",
]


class AsOfMismatch(Exception):
    pass


# --------------------------------------------------------------------------- the one client function

_ADOMD = None
_OPEN: dict = {}


def _load_adomd():
    """Load the ADOMD.NET client that ships with Power BI Desktop through pythonnet (lazy: tests never get here)."""
    global _ADOMD
    if _ADOMD:
        return _ADOMD
    import importlib
    import clr  # noqa: F401  (pythonnet)
    from System.Reflection import Assembly
    dll = os.environ.get("ADOMD_DLL") or next((p for p in ADOMD_CANDIDATES if os.path.exists(p)), None)
    if not dll:
        raise RuntimeError("ADOMD client not found: set ADOMD_DLL to Microsoft.PowerBI.AdomdClient.dll "
                           "(Power BI Desktop bin folder) or Microsoft.AnalysisServices.AdomdClient.dll")
    sys.path.append(os.path.dirname(dll))
    asm = Assembly.LoadFrom(dll)
    clr.AddReference(asm.GetName().Name)
    ns = next(t.Namespace for t in asm.GetExportedTypes() if t.Name == "AdomdConnection")
    mod = importlib.import_module(ns)
    _ADOMD = (mod.AdomdConnection, mod.AdomdCommand)
    return _ADOMD


def _clean(v):
    """Turn a .NET value into a plain Python value (None for blank)."""
    if v is None:
        return None
    t = type(v).__name__
    if t == "DBNull":
        return None
    if hasattr(v, "Year") and hasattr(v, "Month") and hasattr(v, "Day"):
        return datetime(v.Year, v.Month, v.Day, v.Hour, v.Minute, v.Second)
    if t == "Decimal":
        return float(str(v))
    return v


def execute(connection: str, dax: str) -> list[dict]:
    """Run one DAX (or DMV) query on a model; return rows as dicts keyed by column name.

    Group-by columns come back as 'Table[Column]', named expressions as '[Name]'.
    This is the only function that touches the model, so tests replace it.
    """
    conn_cls, cmd_cls = _load_adomd()
    cs = normalize_connection(connection)
    conn = _OPEN.get(cs)
    if conn is None:
        conn = conn_cls(cs)
        conn.Open()
        _OPEN[cs] = conn
    reader = cmd_cls(dax, conn).ExecuteReader()
    try:
        names = [reader.GetName(i) for i in range(reader.FieldCount)]
        rows = []
        while reader.Read():
            rows.append({n: _clean(reader.GetValue(i)) for i, n in enumerate(names)})
        return rows
    finally:
        reader.Close()


# --------------------------------------------------------------------------- connections

def normalize_connection(text: str) -> str:
    text = text.strip()
    if "=" in text:
        return text
    if text.isdigit():
        text = f"localhost:{text}"
    return f"Data Source={text};"


def discover_instances(root: Path | None = None) -> list[dict]:
    """Ports of running Power BI Desktop models, from msmdsrv.port.txt (UTF-16) in each workspace."""
    root = Path(root) if root else WORKSPACES
    found = []
    for f in sorted(root.glob("*/Data/msmdsrv.port.txt")):
        raw = f.read_bytes()
        for enc in ("utf-16", "utf-8"):
            try:
                m = re.search(r"\d+", raw.decode(enc))
            except UnicodeDecodeError:
                continue
            if m:
                found.append({"port": int(m.group()), "workspace": f.parent.parent.name, "modified": f.stat().st_mtime})
                break
    return found


def list_instances(run: Callable = execute) -> int:
    inst = discover_instances()
    if not inst:
        print("No Power BI Desktop models found.")
    for i in inst:
        conn = f"localhost:{i['port']}"
        try:
            cats = ", ".join(str(next(iter(r.values()))) for r in run(conn, CATALOGS_DMV))
            asof = _asof(run, conn)
            print(f"{conn}  database: {cats}  as-of: {asof}  workspace: {i['workspace']}")
        except Exception as e:  # a closed Desktop leaves its folder behind
            print(f"{conn}  not responding ({str(e)[:80]})")
    return 0


# --------------------------------------------------------------------------- the run

def _asof(execute_fn, connection) -> str:
    rows = execute_fn(connection, ASOF_DAX)
    value = next(iter(rows[0].values())) if rows else None
    if value is None:
        raise RuntimeError("model returned no as-of date")
    return str(value)[:10]


def _short(e: Exception) -> str:
    return re.sub(r"\s+", " ", str(e))[:200]


def run(queries_dir, prototype: str, production: str, execute_fn: Callable = execute,
        tol: compare.Tolerance | None = None, pages: list[str] | None = None,
        max_listed: int = 20, redact_keys: bool = False) -> dict:
    tol = tol or compare.Tolerance()
    a, b = _asof(execute_fn, prototype), _asof(execute_fn, production)
    if a != b:
        raise AsOfMismatch(f"as-of dates differ (prototype {a}, production {b}); refresh both for the same date")
    result = {"as_of": a, "tolerance": tol.as_dict(), "pages": []}
    for f in sorted(Path(queries_dir).glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        slug = data["page"]["slug"]
        if pages and slug not in pages:
            continue
        page = {"slug": slug, "display_name": data["page"]["displayName"], "hidden": data["page"]["hidden"],
                "queries_run": 0, "figures_compared": 0, "differences": [], "errors": 0, "skipped": data["skipped"]}
        for q in data["queries"]:
            page["queries_run"] += 1
            out, err = {}, {}
            for side, conn in (("prototype", prototype), ("production", production)):
                try:
                    out[side] = execute_fn(conn, q["dax"])
                except Exception as e:
                    err[side] = _short(e)
            if err:
                page["errors"] += 1
                page["differences"].append({
                    "query_id": q["id"], "visuals": q["visuals"], "measure": None, "key": {},
                    "prototype": err.get("prototype", "ok"), "production": err.get("production", "ok"),
                    "kind": "query error", "hint": "failed on " + " and ".join(sorted(err))})
                continue
            n, diffs = compare.compare_results(q, out["prototype"], out["production"], tol)
            page["figures_compared"] += n
            page["differences"] += diffs
        result["pages"].append(page)
    return report.finalize(result, max_listed, redact_keys)


exit_code = report.exit_code


def main(argv: list[str] | None = None) -> int:
    here = Path(__file__).parent
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--prototype", default=os.environ.get("PARITY_PROTOTYPE"), help="localhost:<port> or connection string")
    ap.add_argument("--production", default=os.environ.get("PARITY_PRODUCTION"))
    ap.add_argument("--queries", default=str(here / "queries"))
    ap.add_argument("--out", default=str(here / "reports"))
    ap.add_argument("--rel-tol", type=float, default=1e-9)
    ap.add_argument("--abs-tol", type=float, default=1e-6)
    ap.add_argument("--pages", help="comma-separated page slugs (default: all)")
    ap.add_argument("--max-listed", type=int, default=20, help="differences listed per page in the report")
    ap.add_argument("--redact-keys", action="store_true", help="hash group-key values in listed differences")
    ap.add_argument("--list-instances", action="store_true")
    args = ap.parse_args(argv)
    if args.list_instances:
        return list_instances()
    if not (args.prototype and args.production):
        print("error: give --prototype and --production (or PARITY_PROTOTYPE / PARITY_PRODUCTION); "
              "use --list-instances to find ports", file=sys.stderr)
        return 2
    try:
        result = run(args.queries, args.prototype, args.production,
                     tol=compare.Tolerance(args.rel_tol, args.abs_tol),
                     pages=args.pages.split(",") if args.pages else None,
                     max_listed=args.max_listed, redact_keys=args.redact_keys)
    except AsOfMismatch as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    md, js = report.write_reports(result, Path(args.out))
    print(f"{result['summary']}\nwritten: {md}\n         {js}")
    return exit_code(result)


if __name__ == "__main__":
    sys.exit(main())
