import json

import generate_queries as g
from conftest import cmp_filter, col, in_filter, lit, meas, src_col, visual


def run(make_report, tmp_path, pages, report_filters=None):
    defn = make_report(pages, report_filters)
    out = tmp_path / "queries"
    summary = g.generate(defn, out)
    return summary, out


def load(out, slug):
    return json.loads((out / f"{slug}.json").read_text(encoding="utf-8"))


def page(name="p1", title="Sales Page", visuals=(), **kw):
    return {"name": name, "displayName": title, "visuals": list(visuals), **kw}


BAR = visual("bar1", "clusteredBarChart", {
    "Category": [col("Region", "Name")],
    "Y": [meas("M", "Bookings"), meas("M", "Win Rate")]})
CARD = visual("card1", "cardVisual", {"Data": [meas("M", "Bookings")]})


def test_page_file_named_by_slug_and_hidden_pages_included(make_report, tmp_path):
    summary, out = run(make_report, tmp_path, [
        page("p1", "Win/loss", [BAR]), page("p2", "Card band tooltip", [CARD], hidden=True)])
    assert (out / "win-loss.json").exists()
    hidden = load(out, "card-band-tooltip")
    assert hidden["page"]["hidden"] is True
    assert summary["pages"] == 2


def test_grouped_visual_becomes_summarizecolumns(make_report, tmp_path):
    _, out = run(make_report, tmp_path, [page(visuals=[BAR])])
    q = next(q for q in load(out, "sales-page")["queries"] if "bar1" in q["visuals"])
    assert q["dax"].startswith("EVALUATE")
    assert "SUMMARIZECOLUMNS(" in q["dax"]
    assert "'Region'[Name]" in q["dax"]
    assert '"Bookings", [Bookings]' in q["dax"]
    assert q["group_by"] == ["Region[Name]"]
    assert q["measures"] == ["Bookings", "Win Rate"]
    assert q["page"] == "Sales Page" and q["visual_types"] == ["clusteredBarChart"]


def test_card_without_grouping_is_measures_only(make_report, tmp_path):
    _, out = run(make_report, tmp_path, [page(visuals=[CARD])])
    q = load(out, "sales-page")["queries"][0]
    assert q["group_by"] == []
    assert "ROW(" in q["dax"] and "[Bookings]" in q["dax"]


def test_default_query_has_every_distinct_measure_once(make_report, tmp_path):
    _, out = run(make_report, tmp_path, [page(visuals=[BAR, CARD])])
    default = [q for q in load(out, "sales-page")["queries"] if "default" in q["kinds"]]
    assert len(default) == 1
    assert default[0]["measures"] == ["Bookings", "Win Rate"]
    assert default[0]["group_by"] == []


def test_identical_queries_are_deduplicated_per_page(make_report, tmp_path):
    card2 = visual("card2", "cardVisual", {"Data": [meas("M", "Bookings")]})
    _, out = run(make_report, tmp_path, [page(visuals=[CARD, card2])])
    qs = load(out, "sales-page")["queries"]
    assert len(qs) == 1
    assert qs[0]["visuals"] == ["card1", "card2"]
    assert set(qs[0]["kinds"]) == {"default", "visual"}


def test_non_data_visuals_are_ignored_not_skipped(make_report, tmp_path):
    tb = visual("t1", "textbox")
    btn = visual("b1", "actionButton")
    shp = visual("s1", "shape")
    img = visual("i1", "image")
    _, out = run(make_report, tmp_path, [page(visuals=[tb, btn, shp, img, CARD])])
    data = load(out, "sales-page")
    assert data["skipped"] == []
    assert len(data["queries"]) == 1


def test_in_filter_on_visual_is_applied(make_report, tmp_path):
    v = visual("c", "cardVisual", {"Data": [meas("M", "Bookings")]},
               filters=[in_filter("Card Band", "Metric", ["'ARR'", "'NDR'"])])
    _, out = run(make_report, tmp_path, [page(visuals=[v])])
    q = next(q for q in load(out, "sales-page")["queries"] if q["visuals"] == ["c"])
    assert "KEEPFILTERS(" in q["dax"]
    assert "'Card Band'[Metric] IN {\"ARR\", \"NDR\"}" in q["dax"]


def test_comparison_literals_and_kinds(make_report, tmp_path):
    v = visual("c", "cardVisual", {"Data": [meas("M", "X")]}, filters=[
        cmp_filter("Month", "Offset", 2, "1L", "a"),
        cmp_filter("Month", "Rate", 3, "0.5D", "b"),
        cmp_filter("Month", "Day", 0, "datetime'2026-03-31T00:00:00'", "c")])
    _, out = run(make_report, tmp_path, [page(visuals=[v])])
    dax = next(q for q in load(out, "sales-page")["queries"] if q["visuals"] == ["c"])["dax"]
    assert "'Month'[Offset] >= 1" in dax
    assert "'Month'[Rate] < 0.5" in dax
    assert "'Month'[Day] = DATE(2026, 3, 31)" in dax


def test_not_and_and_conditions(make_report, tmp_path):
    f = {"name": "n", "field": col("T", "C"), "type": "Advanced", "filter": {
        "Version": 2, "From": [{"Name": "t", "Entity": "T", "Type": 0}],
        "Where": [{"Condition": {"And": {
            "Left": {"Comparison": {"ComparisonKind": 1, "Left": src_col("t", "C"), "Right": lit("1L")}},
            "Right": {"Not": {"Expression": {"Comparison": {
                "ComparisonKind": 0, "Left": src_col("t", "C"), "Right": lit("null")}}}}}}}]}}
    v = visual("c", "cardVisual", {"Data": [meas("M", "X")]}, filters=[f])
    _, out = run(make_report, tmp_path, [page(visuals=[v])])
    dax = next(q for q in load(out, "sales-page")["queries"] if q["visuals"] == ["c"])["dax"]
    assert "'T'[C] > 1" in dax and "NOT(ISBLANK('T'[C]))" in dax and "&&" in dax


def test_page_and_report_filters_apply_to_every_query(make_report, tmp_path):
    p = page(visuals=[CARD], filters=[in_filter("Drill Scope", "Scope", ["'Bookings'"], "pf")])
    _, out = run(make_report, tmp_path, [p], report_filters=[in_filter("Region", "Area", ["'EMEA'"], "rf")])
    for q in load(out, "sales-page")["queries"]:
        assert "'Drill Scope'[Scope] IN {\"Bookings\"}" in q["dax"]
        assert "'Region'[Area] IN {\"EMEA\"}" in q["dax"]


def slicer_selection(table, column, value):
    return {"Version": 2, "From": [{"Name": "g", "Entity": table, "Type": 0}],
            "Where": [{"Condition": {"Comparison": {
                "ComparisonKind": 0, "Left": src_col("g", column), "Right": lit(value)}}}]}


def test_slicer_default_selection_filters_other_visuals_not_nofilter_targets(make_report, tmp_path):
    sl = visual("sl", "slicer", {"Values": [col("CAC Lag", "Months")]},
                selection=slicer_selection("CAC Lag", "Months", "3L"))
    card2 = visual("card2", "cardVisual", {"Data": [meas("M", "Other")]})
    p = page(visuals=[sl, CARD, card2],
             interactions=[{"source": "sl", "target": "card2", "type": "NoFilter"}])
    summary, out = run(make_report, tmp_path, [p])
    data = load(out, "sales-page")
    by_visual = {tuple(q["visuals"]): q["dax"] for q in data["queries"] if q["kinds"] == ["visual"]}
    assert "'CAC Lag'[Months] = 3" in by_visual[("card1",)]
    assert "'CAC Lag'[Months]" not in by_visual[("card2",)]
    assert data["slicers_applied"] == ["sl"]
    assert all(q["visuals"] != ["sl"] for q in data["queries"])


def test_untranslatable_filter_is_dropped_and_recorded(make_report, tmp_path):
    topn = {"name": "t", "field": col("account", "Industry"), "type": "TopN", "filter": {
        "Version": 2, "From": [{"Name": "subquery", "Expression": {"Subquery": {}}, "Type": 2}],
        "Where": [{"Condition": {"In": {"Expressions": [src_col("a", "Industry")],
                                        "Table": {"SourceRef": {"Source": "subquery"}}}}}]}}
    v = visual("b", "clusteredBarChart", {"Category": [col("account", "Industry")],
                                          "Y": [meas("M", "X")]}, filters=[topn])
    _, out = run(make_report, tmp_path, [page(visuals=[v])])
    data = load(out, "sales-page")
    assert any(q["visuals"] == ["b"] for q in data["queries"])
    s = data["skipped"][0]
    assert s["visual"] == "b" and s["reason"] == "filter not translated" and s["coverage"] == "filter_dropped"


def test_field_parameter_visual_is_measures_only_and_recorded(make_report, tmp_path):
    v = visual("tbl", "tableEx", {"Values": [col("account", "Name"), meas("M", "X")]},
               extra_role_keys={"Values": {"fieldParameters": [{"parameterExpr": col("P", "P"), "index": 0, "length": 1}]}})
    _, out = run(make_report, tmp_path, [page(visuals=[v])])
    data = load(out, "sales-page")
    q = next(q for q in data["queries"] if q["visuals"] == ["tbl"])
    assert q["group_by"] == []
    assert data["skipped"][0]["reason"] == "field parameter"
    assert data["skipped"][0]["coverage"] == "measures_only"


def test_unknown_field_kind_is_recorded(make_report, tmp_path):
    odd = {"Aggregation": {"Expression": col("T", "C"), "Function": 0}}
    v = visual("b", "clusteredBarChart", {"Category": [col("R", "N")], "Y": [meas("M", "X"), odd]})
    _, out = run(make_report, tmp_path, [page(visuals=[v])])
    data = load(out, "sales-page")
    assert data["skipped"][0]["reason"] == "field kind not translated"
    q = next(q for q in data["queries"] if q["visuals"] == ["b"])
    assert q["measures"] == ["X"] and q["group_by"] == []


def test_visual_without_measure_is_recorded(make_report, tmp_path):
    v = visual("t", "tableEx", {"Values": [col("R", "N")]})
    _, out = run(make_report, tmp_path, [page(visuals=[v])])
    data = load(out, "sales-page")
    assert data["queries"] == []
    assert data["skipped"][0]["reason"] == "no measure bound"


def test_dax_escaping(make_report, tmp_path):
    v = visual("c", "cardVisual", {"Data": [meas("M", "S&M [x]")]},
               filters=[in_filter("O'Neil", "Na]me", ["'say \"hi\"'"])])
    _, out = run(make_report, tmp_path, [page(visuals=[v])])
    dax = next(q for q in load(out, "sales-page")["queries"] if q["visuals"] == ["c"])["dax"]
    assert "[S&M [x]]]" in dax
    assert "'O''Neil'[Na]]me]" in dax
    assert '"say ""hi"""' in dax


def test_ids_are_stable_across_runs(make_report, tmp_path):
    defn = make_report([page(visuals=[BAR, CARD])])
    g.generate(defn, tmp_path / "a")
    g.generate(defn, tmp_path / "b")
    a = (tmp_path / "a" / "sales-page.json").read_text(encoding="utf-8")
    b = (tmp_path / "b" / "sales-page.json").read_text(encoding="utf-8")
    assert a == b
    ids = [q["id"] for q in json.loads(a)["queries"]]
    assert len(set(ids)) == len(ids) and all(i.startswith("sales-page-") for i in ids)


def test_cli_needs_a_report_path(monkeypatch, capsys):
    monkeypatch.delenv("PARITY_REPORT_DEFINITION", raising=False)
    assert g.main([]) == 2
    assert "report definition" in capsys.readouterr().err.lower()
