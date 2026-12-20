import math

import compare as c

Q = {"id": "q1", "visuals": ["v"], "group_by": ["Region[Name]"], "measures": ["Bookings", "Wins"]}
QN = {"id": "q2", "visuals": ["v"], "group_by": [], "measures": ["Rate"]}
TOL = c.Tolerance()


def rows(*items):
    return [{"Region[Name]": n, "Bookings": b, "Wins": w} for n, b, w in items]


def cmp(a, b, q=Q, tol=TOL):
    return c.compare_results(q, a, b, tol)


def test_equal_results_have_no_differences_and_count_figures():
    n, diffs = cmp(rows(("EMEA", 10.5, 3), ("APAC", 2.0, 1)), rows(("APAC", 2.0, 1), ("EMEA", 10.5, 3)))
    assert diffs == [] and n == 4


def test_float_within_relative_tolerance_is_equal():
    _, d = cmp(rows(("EMEA", 1_000_000.0, 3)), rows(("EMEA", 1_000_000.0 * (1 + 1e-10), 3)))
    assert d == []


def test_float_outside_tolerance_is_a_difference_with_both_values():
    _, d = cmp(rows(("EMEA", 100.0, 3)), rows(("EMEA", 100.01, 3)))
    assert len(d) == 1
    assert d[0]["measure"] == "Bookings" and d[0]["kind"] == "value"
    assert d[0]["prototype"] == 100.0 and d[0]["production"] == 100.01
    assert d[0]["key"] == {"Region[Name]": "EMEA"}


def test_tolerance_is_configurable():
    loose = c.Tolerance(rel=1e-3, abs=0)
    _, d = cmp(rows(("EMEA", 100.0, 3)), rows(("EMEA", 100.01, 3)), tol=loose)
    assert d == []


def test_tiny_values_use_the_absolute_tolerance():
    _, d = cmp(rows(("EMEA", 0.0, 3)), rows(("EMEA", 5e-7, 3)))
    assert d == []


def test_integer_counts_must_be_equal_even_when_close():
    _, d = cmp(rows(("EMEA", 1.0, 1_000_000_000)), rows(("EMEA", 1.0, 1_000_000_001)))
    assert [x["measure"] for x in d] == ["Wins"] and d[0]["kind"] == "count"


def test_count_off_by_one_is_a_difference():
    _, d = cmp(rows(("EMEA", 1.0, 3)), rows(("EMEA", 1.0, 4)))
    assert len(d) == 1 and d[0]["kind"] == "count"


def test_blank_vs_zero():
    _, d = cmp(rows(("EMEA", None, 3)), rows(("EMEA", 0, 3)))
    assert d[0]["kind"] == "blank vs zero"
    _, d = cmp(rows(("EMEA", 0.0, 3)), rows(("EMEA", None, 3)))
    assert d[0]["kind"] == "blank vs zero"


def test_blank_vs_value_and_both_blank():
    _, d = cmp(rows(("EMEA", None, 3)), rows(("EMEA", 5.0, 3)))
    assert d[0]["kind"] == "blank vs value"
    _, d = cmp(rows(("EMEA", None, None)), rows(("EMEA", None, None)))
    assert d == []


def test_row_missing_on_one_side():
    _, d = cmp(rows(("EMEA", 1.0, 1), ("APAC", 2.0, 2)), rows(("EMEA", 1.0, 1)))
    assert [x["kind"] for x in d] == ["row only in prototype"]
    assert d[0]["key"] == {"Region[Name]": "APAC"}
    _, d = cmp(rows(("EMEA", 1.0, 1)), rows(("EMEA", 1.0, 1), ("APAC", 2.0, 2)))
    assert [x["kind"] for x in d] == ["row only in production"]


def test_keys_differing_only_by_case_or_trailing_space_are_flagged():
    _, d = cmp(rows(("EMEA", 1.0, 1)), rows(("emea ", 1.0, 1)))
    assert {x["kind"] for x in d} == {"row only in prototype", "row only in production"}
    assert all("case or trailing space" in x["hint"] for x in d)


def test_blank_group_key_is_a_valid_key():
    _, d = cmp(rows((None, 1.0, 1)), rows((None, 1.0, 1)))
    assert d == []


def test_no_grouping_compares_the_single_row():
    n, d = cmp([{"Rate": 0.5}], [{"Rate": 0.5000000000001}], QN)
    assert d == [] and n == 1
    _, d = cmp([{"Rate": 0.5}], [{"Rate": 0.6}], QN)
    assert d[0]["key"] == {}


def test_alias_columns_in_brackets_are_accepted():
    a = [{"Region[Name]": "EMEA", "[Bookings]": 1.0, "[Wins]": 1}]
    _, d = cmp(a, rows(("EMEA", 1.0, 1)))
    assert d == []


def test_text_and_nan_and_type_mismatch():
    q = {"id": "q", "visuals": [], "group_by": [], "measures": ["T"]}
    assert cmp([{"T": "a"}], [{"T": "a"}], q)[1] == []
    assert cmp([{"T": "a"}], [{"T": "A"}], q)[1][0]["kind"] == "value"
    assert cmp([{"T": math.nan}], [{"T": math.nan}], q)[1] == []
    assert cmp([{"T": "1"}], [{"T": 1}], q)[1][0]["kind"] == "type"


def test_missing_measure_column_on_one_side():
    a = [{"Region[Name]": "EMEA", "Bookings": 1.0}]
    _, d = cmp(a, rows(("EMEA", 1.0, 1)))
    assert d[0]["kind"] == "column missing" and d[0]["measure"] == "Wins"
