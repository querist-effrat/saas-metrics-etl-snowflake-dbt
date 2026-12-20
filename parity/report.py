"""Parity report: aggregated figures only, written as Markdown and JSON."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


def _redact(key: dict) -> dict:
    return {k: "<" + hashlib.sha1(str(v).encode("utf-8")).hexdigest()[:8] + ">" for k, v in key.items()}


def finalize(result: dict, max_listed: int = 20, redact_keys: bool = False) -> dict:
    """Add totals; cap the listed differences per page; optionally hide group-key values."""
    for p in result["pages"]:
        p["differences_total"] = len(p["differences"])
        p["differences"] = p["differences"][:max_listed]
        if redact_keys:
            for d in p["differences"]:
                d["key"] = _redact(d["key"])
    pages = result["pages"]
    result["max_listed_per_page"] = max_listed
    result["keys_redacted"] = redact_keys
    result["summary"] = {
        "pages": len(pages),
        "queries_run": sum(p["queries_run"] for p in pages),
        "figures_compared": sum(p["figures_compared"] for p in pages),
        "differences": sum(p["differences_total"] for p in pages),
        "skipped_visuals": sum(len(p["skipped"]) for p in pages),
        "pages_with_differences": sum(1 for p in pages if p["differences_total"]),
    }
    return result


def exit_code(result: dict) -> int:
    return 1 if result["summary"]["differences"] else 0


def _cell(v) -> str:
    return str(v).replace("|", "\\|").replace("\n", " ")


def render_markdown(result: dict) -> str:
    s, tol = result["summary"], result["tolerance"]
    status = "DIFFERENCES FOUND" if s["differences"] else "No differences"
    out = [
        f"# Page parity report, as-of date {result['as_of']}",
        "",
        f"**Result: {status}.** Prototype and production compared on the same as-of date.",
        "",
        f"Tolerance: counts (integers) must be equal; other numbers equal within relative {tol['rel']:g} "
        f"and absolute {tol['abs']:g}. Aggregated figures only.",
        "",
        "| Page | Hidden | Queries run | Figures compared | Differences | Skipped visuals |",
        "|---|---|---|---|---|---|",
    ]
    for p in result["pages"]:
        out.append(f"| {_cell(p['display_name'])} | {'yes' if p['hidden'] else 'no'} | {p['queries_run']} | "
                   f"{p['figures_compared']} | {p['differences_total']} | {len(p['skipped'])} |")
    out.append(f"| **Total ({s['pages']} pages)** | | {s['queries_run']} | {s['figures_compared']} | "
               f"{s['differences']} | {s['skipped_visuals']} |")
    for p in result["pages"]:
        if not (p["differences_total"] or p["skipped"]):
            continue
        out += ["", f"## {p['display_name']}"]
        if p["differences_total"]:
            shown = len(p["differences"])
            out += ["", f"Differences: {p['differences_total']}" + (f" (first {shown} listed)" if shown < p["differences_total"] else ""),
                    "", "| Measure | Group key | Prototype | Production | Kind | Note |", "|---|---|---|---|---|---|"]
            for d in p["differences"]:
                key = ", ".join(f"{k}={v}" for k, v in d["key"].items()) or "(page default)"
                out.append(f"| {_cell(d['measure'] or '(row)')} | {_cell(key)} | {_cell(d['prototype'])} | "
                           f"{_cell(d['production'])} | {d['kind']} | {_cell(d.get('hint', ''))} |")
        if p["skipped"]:
            out += ["", "Skipped or partly covered visuals:", ""]
            for k in p["skipped"]:
                out.append(f"- `{k['visual']}`: {k['reason']} ({k['coverage']})")
    return "\n".join(out) + "\n"


def write_reports(result: dict, root: Path) -> tuple[Path, Path]:
    folder = Path(root) / result["as_of"]
    folder.mkdir(parents=True, exist_ok=True)
    md, js = folder / "page-parity.md", folder / "page-parity.json"
    md.write_text(render_markdown(result), encoding="utf-8")
    js.write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    return md, js
