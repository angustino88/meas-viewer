"""Formulas in MDF files. Nothing of them may reach `eval`, see app/parsers/mdf_formula.py."""

import numpy as np
import pytest
from asammdf import MDF, Signal
from asammdf.blocks import v2_v3_blocks, v4_blocks

from app.parsers import mdf_formula
from app.parsers.mdf import MdfReader

VERSIONS = ["4.10", "3.30"]
RAW = np.arange(1, 7, dtype="uint16")


def written(folder, version, *formulas, time=None, raw=RAW):
    t = np.arange(len(raw)) / 10
    signals = [
        Signal(raw, t, name=f"s{i}", conversion={"formula": x}) for i, x in enumerate(formulas)
    ]
    with MDF(version=version) as mdf:
        mdf.append(signals, common_timebase=True)
        if time:
            mdf.groups[0].channels[0].conversion = v4_blocks.ChannelConversion(
                conversion_type=v4_blocks.v4c.CONVERSION_TYPE_ALG, formula=time
            )
        return mdf.save(folder / ("x.mf4" if version[0] == "4" else "x.mdf"), overwrite=True)


def read(folder, path):
    reader = MdfReader(path, folder)
    try:
        (group,) = reader.catalog().groups
        ids = [c.index for c in group.channels]
        return [c for _, part in reader.read(0, ids, group.samples, 10**9) for c in part]
    finally:
        reader.close()


@pytest.fixture(autouse=True)
def no_numexpr(monkeypatch):
    """Also notices when a new asammdf does it in another way."""

    def refuse(text, *_args, **_kwargs):
        raise AssertionError(f"numexpr was asked for {text}")

    for module in (v2_v3_blocks, v4_blocks):
        monkeypatch.setattr(module, "evaluate", refuse)


@pytest.mark.parametrize("version", VERSIONS)
@pytest.mark.parametrize(
    ("formula", "expected"),
    [
        ("X/2", RAW / 2),
        ("X * 0.5 - 40", RAW * 0.5 - 40),
        ("ln(X)", np.log(RAW)),
        ("exp(X/10)", np.exp(RAW / 10)),
        ("pow(X, 2) + X**2", RAW.astype(float) ** 2 * 2),
        ("(X & 3) << 1", (RAW & 3) << 1),
        ("where((X > 2) & (X < 5), X, -1)", [-1, -1, 3, 4, -1, -1]),
        ("5", [5] * 6),
    ],
)
def test_values(tmp_path, version, formula, expected):
    (c,) = read(tmp_path, written(tmp_path, version, formula))
    assert c.kind == "numeric"
    np.testing.assert_allclose(c.values.to_numpy(zero_copy_only=False), expected)


@pytest.mark.parametrize("version", VERSIONS)
@pytest.mark.parametrize(
    "formula",
    [
        "__import__('os').system('true')",
        "X.real",
        "X[0]",
        "(lambda: X)()",
        "[X for X in X]",
        "Y + 1",
        "unknown(X)",
        "abs(x=X)",
        "'text'",
        "X +",
        "-" * 1500 + "X" + "*",
        "",
    ],
)
def test_what_is_not_known_is_not_shown(tmp_path, version, formula):
    bad, good = read(tmp_path, written(tmp_path, version, formula, "X*2"))
    assert bad.kind == "unsupported"
    assert good.values.to_pylist() == (RAW * 2).tolist(), "the others are not affected"


def test_a_time_that_cannot_be_calculated(tmp_path):
    reader = MdfReader(written(tmp_path, "4.10", "X", time="unknown(X)"), tmp_path)
    catalog = reader.catalog()
    reader.close()
    assert not catalog.groups and "formula" in catalog.warnings[0]


def test_nothing_is_evaluated_without_an_end():
    x = np.arange(3)
    assert np.isinf(mdf_formula.evaluate("9**9**9**9", x)).all()
    for formula in ("X" + "+X" * 5000, "(" * 900 + "X" + ")" * 900, "1" * 1999 + "&X"):
        with pytest.raises(mdf_formula.NotSupported):
            mdf_formula.evaluate(formula, x)


def test_bits_of_large_numbers_are_exact():
    x = np.array([2**60 + 5], "int64")
    assert mdf_formula.evaluate("X & 0xFF", x).tolist() == [5]
    with pytest.raises(mdf_formula.NotSupported):
        mdf_formula.evaluate("X & 1", np.array([0.5, 1]))


def test_numexpr_would_be_noticed():
    """For rational conversions asammdf still uses it, but with a formula of its own."""
    names = [f"P{i}" for i in range(1, 7)]
    with pytest.raises(AssertionError, match="P1"):
        v4_blocks.ChannelConversion(
            conversion_type=v4_blocks.v4c.CONVERSION_TYPE_RAT, **dict.fromkeys(names, 1.0)
        ).convert(RAW)
