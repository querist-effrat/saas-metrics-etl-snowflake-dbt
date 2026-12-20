import json
from datetime import datetime

import pytest

import run_parity as rp

Q_PAGE = {
    "page": {"id": "p1", "slug": "sales", "displayName": "Sales", "hidden": False},
    "slicers_applied": [],
    "queries": [
        {"id": "sales-aaa", "kinds": ["visual"], "page": "Sales", "visuals": ["bar"], "visual_types": ["bar"],
         "group_by": ["Region[Name]"], "measures": ["Bookings", "Wins"], "filters": [], "dax": "Q-GROUPED"},
        {"id": "sales-bbb", "kinds": ["default"], "page": "Sales", "visuals": [], "visual_types": [],
         "group_by": [], "measures": ["Bookings"], "filters": [], "dax": "Q-DEFAULT"},
    ],
    "skipped": [{"visual": "fp", "reason": "field parameter", "coverage": "measures_only"}],
}

BASE = {
    "Q-GROUPED": [{"Region[Name]": "EMEA", "[Bookings]": 10.0, "[Wins]": 3},
                  {"Region[Name]": "APAC", "[Bookings]": 5.0, "[Wins]": 1}],
    "Q-DEFAULT": [{"[Bookings]": 15.0}],
}


class Fake:
    """Fake execute(): each connection name has its own answers; records what was run."""

    def __init__(self, models, asof=None):
        self.models = models
        self.asof = asof or {}
        self.calls = []

    def __call__(self, connection, dax):
        self.calls.append((connection, dax))
        if "As Of" in dax:
            return [{"[d]": datetime(2026, 12, 20) if not self.asof.get(connection) else self.asof[connection]}]
        data = self.models[connection][dax]
        if isinstance(data, Exception):
            raise data
        return data


@pytest.fixture
def qdir(tmp_path):
    d = tmp_path / "queries"
    d.mkdir()
    (d / "sales.json").write_text(json.dumps(Q_PAGE), encoding="utf-8")
    return d


def test_identical_models_give_zero_differences(qdir):
    fake = Fake({"P": BASE, "D": BASE})
    res = rp.run(qdir, "P", "D", fake)
    assert res["as_of"] == "2026-12-20"
    assert res["summary"]["differences"] == 0
    assert res["summary"]["queries_run"] == 2 and res["summary"]["figures_compared"] == 5
    assert rp.exit_code(res) == 0
    assert res["pages"][0]["skipped"][0]["reason"] == "field parameter"
    assert sum(1 for c, d in fake.calls if d == "Q-GROUPED") == 2  # once per model


def test_changed_measure_in_one_model_is_reported(qdir):
    changed = {**BASE, "Q-GROUPED": [{"Region[Name]": "EMEA", "[Bookings]": 11.0, "[Wins]": 3},
                                    {"Region[Name]": "APAC", "[Bookings]": 5.0, "[Wins]": 1}]}
    res = rp.run(qdir, "P", "D", Fake({"P": BASE, "D": changed}))
    diffs = res["pages"][0]["differences"]
    assert len(diffs) == 1
    assert diffs[0]["measure"] == "Bookings" and diffs[0]["prototype"] == 10.0 and diffs[0]["production"] == 11.0
    assert rp.exit_code(res) == 1


def test_different_as_of_dates_refuse_to_compare(qdir):
    fake = Fake({"P": BASE, "D": BASE}, asof={"D": datetime(2026, 12, 19)})
    with pytest.raises(rp.AsOfMismatch) as e:
        rp.run(qdir, "P", "D", fake)
    assert "2026-12-20" in str(e.value) and "2026-12-19" in str(e.value)
    assert not any(d in ("Q-GROUPED", "Q-DEFAULT") for _, d in fake.calls)


def test_query_error_on_one_side_is_a_difference(qdir):
    broken = {**BASE, "Q-DEFAULT": RuntimeError("measure not found")}
    res = rp.run(qdir, "P", "D", Fake({"P": BASE, "D": broken}))
    d = res["pages"][0]["differences"]
    assert d[0]["kind"] == "query error" and "production" in d[0]["hint"]
    assert res["pages"][0]["errors"] == 1 and rp.exit_code(res) == 1


def test_page_filter_runs_only_named_pages(qdir):
    other = dict(Q_PAGE, page={"id": "p2", "slug": "other", "displayName": "Other", "hidden": False})
    (qdir / "other.json").write_text(json.dumps(other), encoding="utf-8")
    res = rp.run(qdir, "P", "D", Fake({"P": BASE, "D": BASE}), pages=["sales"])
    assert [p["slug"] for p in res["pages"]] == ["sales"]


def test_normalize_connection():
    assert rp.normalize_connection("localhost:51234") == "Data Source=localhost:51234;"
    assert rp.normalize_connection("Data Source=localhost:1;Initial Catalog=x") == "Data Source=localhost:1;Initial Catalog=x"
    assert rp.normalize_connection("51234") == "Data Source=localhost:51234;"


def test_discover_instances_reads_utf16_port_files(tmp_path):
    ws = tmp_path / "AnalysisServicesWorkspace_abc" / "Data"
    ws.mkdir(parents=True)
    (ws / "msmdsrv.port.txt").write_bytes("51234".encode("utf-16"))
    ws2 = tmp_path / "AnalysisServicesWorkspace_def" / "Data"
    ws2.mkdir(parents=True)
    (ws2 / "msmdsrv.port.txt").write_bytes("51999".encode("utf-16-le"))
    found = rp.discover_instances(tmp_path)
    assert sorted(i["port"] for i in found) == [51234, 51999]


def test_cli_without_connections_exits_2(monkeypatch, capsys):
    monkeypatch.delenv("PARITY_PROTOTYPE", raising=False)
    monkeypatch.delenv("PARITY_PRODUCTION", raising=False)
    assert rp.main([]) == 2
    assert "prototype" in capsys.readouterr().err.lower()
