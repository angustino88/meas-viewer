import numpy as np
import pytest

from app.processing.formula import Formula, FormulaError, Series

NAN = np.nan


def series(values, step=0.1, start=0.0):
    t = np.rint((start + np.arange(len(values)) * step) * 1e9).astype("int64")
    return Series(t, np.array(values, "float64"))


def result(text, **inputs):
    return Formula(text).evaluate(inputs)


def values(text, **inputs):
    return result(text, **inputs).v.tolist()


def test_arithmetic_and_functions():
    a, b = series([1, 2, 4]), series([10, 20, 40])
    assert values("(a + b) / 2 - 1", a=a, b=b) == [4.5, 10, 21]
    assert values("-a ** 2 % 7", a=a) == [6, 3, 5]
    assert values("max(a, 3, b / 10)", a=a, b=b) == [3, 3, 4]
    assert values("where(a >= 2, a, 0)", a=a) == [0, 2, 4]
    assert values("round(sin(pi / 2) * a)", a=a) == [1, 2, 4]


def test_comparisons_give_states_and_keep_invalid_samples():
    a = series([1, NAN, 5])
    np.testing.assert_array_equal(values("a > 2", a=a), [0, NAN, 1])
    np.testing.assert_array_equal(values("not (0 < a < 3)", a=a), [0, NAN, 1])
    np.testing.assert_array_equal(values("a > 2 or a == 1", a=a), [1, NAN, 1])
    assert Formula("a > 2 and a < 9").is_state and not Formula("a * 2").is_state


def test_division_by_zero_is_invalid_and_not_an_error():
    r = values("1 / a", a=series([0, 2]))
    assert not np.isfinite(r[0]) and r[1] == 0.5


def test_different_sample_times_hold_the_last_value_where_both_exist():
    fast, slow = series(range(10), 0.1), series([100, 200], 0.3, start=0.2)
    r = result("fast + slow", fast=fast, slow=slow)
    assert (r.t / 1e8).tolist() == [2, 3, 4, 5]
    assert r.v.tolist() == [102, 103, 104, 205]


def test_derivative_uses_the_samples_of_its_own_signal():
    slow, fast = series([0, 1, 2, 3], 1.0), series(np.zeros(31), 0.1)
    # On the times of `fast`, a held `slow` would have slopes of 0 and 10.
    r = result("derivative(slow) + fast", slow=slow, fast=fast)
    assert len(r.t) == 31 and set(r.v) == {1.0}


def test_integral_mean_and_delta():
    a = series([2, 2, 4, NAN, 4])
    np.testing.assert_allclose(values("integral(a)", a=a), [0, 0.2, 0.5, 0.5, 0.5])
    np.testing.assert_allclose(values("mean(a, 0.2)", a=a), [2, 8 / 3, 3, 4, 4])
    np.testing.assert_allclose(values("delta(a)", a=a), [NAN, 0, 2, NAN, NAN])


def test_time_between_samples():
    a = Series(np.array([0, 10, 20, 150, 160]) * 1_000_000, np.zeros(5))
    np.testing.assert_allclose(values("cycle_time(a)", a=a), [NAN, 0.01, 0.01, 0.13, 0.01])
    np.testing.assert_array_equal(values("cycle_time(a) > 0.1", a=a), [NAN, 0, 0, 1, 0])


def test_how_long_and_how_often_a_condition_is_true():
    a = series([1, 1, 1, 0, 1, NAN, 1, 1])
    np.testing.assert_allclose(values("true_for(a)", a=a), [0, 0.1, 0.2, 0, 0, NAN, 0, 0.1])
    assert values("count_true(a)", a=a) == [1, 1, 1, 1, 2, 2, 3, 3]
    # A value that stands still
    b = series([5, 5, 5, 5, 6])
    np.testing.assert_array_equal(values("true_for(delta(b) == 0) > 0.15", b=b), [NAN, 0, 0, 1, 0])


def test_two_samples_at_one_time_have_no_slope():
    a = Series(np.array([0, 5, 5]), np.array([0.0, 1, 2]))
    assert np.isnan(values("derivative(a)", a=a)[2])


@pytest.mark.parametrize(
    "text",
    [
        "derivative(a)",
        "integral(a)",
        "delta(a)",
        "mean(a, 1)",
        "a+b",
        "cycle_time(a)",
        "true_for(a)",
        "count_true(a)",
    ],
)
def test_empty_signals(text):
    empty = Series(np.array([], "int64"), np.array([]))
    assert len(result(text, a=empty, b=series([1, 2])).v) in (0, 2)


@pytest.mark.parametrize(
    "text, message",
    [
        ("", "Enter a formula"),
        ("a +", "not complete"),
        ("a ^ 2", "with \\*\\*"),
        ("foo(a)", "no function foo"),
        ("max(a)", "needs 2 values"),
        ("abs", "is a function"),
        ("'text'", "no texts"),
        ("True", "1 and 0"),
        ("a.real", "not supported"),
        ("a[0]", "not supported"),
        ("(lambda: a)()", "not supported"),
        ("__import__('os')", "no function"),
        ("[x for x in a]", "not supported"),
        ("abs(x=a)", "not supported"),
        ("(" * 500 + "a" + ")" * 500, "complicated|complete"),
        ("a" * 2001, "2000"),
        ("a\0", "complicated|complete"),
    ],
)
def test_bad_formulas_have_a_clear_message(text, message):
    with pytest.raises(FormulaError, match=message):
        Formula(text)


def test_huge_powers_do_not_hang():
    assert values("a * 9 ** 9 ** 9 ** 9", a=series([1])) == [np.inf]


def test_a_formula_without_a_signal_is_refused():
    with pytest.raises(FormulaError, match="at least one signal"):
        Formula("1 + 2").evaluate({})
    with pytest.raises(FormulaError, match="needs a signal"):
        Formula("derivative(3) + a").evaluate({"a": series([1])})
