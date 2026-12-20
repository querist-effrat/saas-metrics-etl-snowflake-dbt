import json

import compare as c
import report as r


def result(diffs=()):
    return {
        "as_of": "2026-12-20",
        "tolerance": {"rel": 1e-9, "abs": 1e-6},
        "pages": [
            {"slug": "a", "display_name": "Page A", "hidden": False, "queries_run": 3, "figures_compared": 10,
             "differences": list(diffs), "skipped": [], "errors": 0},
            {"slug": "b", "display_name": "Page B", "hidden": True, "queries_run": 1, "figures_compared": 2,
             "differences": [], "skipped": [{"visual": "v9", "reason": "field parameter", "coverage": "measures_only"}],
             "errors": 0},
        ],
    }


DIFF = {"query_id": "a-1", "visuals": ["v1"], "measure": "Bookings", "key": {"Region[Name]": "EMEA"},
        "prototype": 1.0, "production": 2.0, "kind": "value"}


def test_totals_and_exit_code():
    res = r.finalize(result())
    assert res["summary"] == {"pages": 2, "queries_run": 4, "figures_compared": 12, "differences": 0,
                              "skipped_visuals": 1, "pages_with_differences": 0}
    assert r.exit_code(res) == 0
    res = r.finalize(result([DIFF]))
    assert res["summary"]["differences"] == 1 and res["summary"]["pages_with_differences"] == 1
    assert r.exit_code(res) == 1


def test_writes_md_and_json_under_the_as_of_date(tmp_path):
    md, js = r.write_reports(r.finalize(result([DIFF])), tmp_path)
    assert md == tmp_path / "2026-12-20" / "page-parity.md"
    assert js == tmp_path / "2026-12-20" / "page-parity.json"
    data = json.loads(js.read_text(encoding="utf-8"))
    assert data["summary"]["differences"] == 1 and data["tolerance"]["rel"] == 1e-9
    text = md.read_text(encoding="utf-8")
    assert "| Page A |" in text and "| Page B |" in text
    assert "1e-09" in text and "Bookings" in text and "field parameter" in text
    assert "DIFFERENCES FOUND" in text


def test_zero_difference_report_says_so(tmp_path):
    md, _ = r.write_reports(r.finalize(result()), tmp_path)
    assert "No differences" in md.read_text(encoding="utf-8")


def test_difference_listing_is_capped_per_page(tmp_path):
    many = [dict(DIFF, key={"Region[Name]": str(i)}) for i in range(50)]
    res = r.finalize(result(many), max_listed=5)
    md, js = r.write_reports(res, tmp_path)
    page = json.loads(js.read_text(encoding="utf-8"))["pages"][0]
    assert len(page["differences"]) == 5 and page["differences_total"] == 50


def test_redact_keys_hides_group_values():
    res = r.finalize(result([DIFF]), redact_keys=True)
    key = res["pages"][0]["differences"][0]["key"]
    assert "EMEA" not in json.dumps(key) and "Region[Name]" in key
