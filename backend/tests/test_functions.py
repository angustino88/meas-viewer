"""The functions of the car: their names, what their texts mean, and what they do in the samples."""

import re

import numpy as np
import pytest
from test_vehicle import NS, around, drive  # noqa: F401

from app import samples, samples_functions
from app.processing import meanings, vocabulary
from app.samples_scenarios import SCENARIOS, Trip
from app.services.around import suggest_around
from app.services.matching import Row

STANDBY, ACTIVE, OVERRIDE, MISSING, FAULT = 1, 2, 3, 4, 5


def row(name, unit="", texts=None, message=""):
    return Row(name, name, unit, "", "numeric", texts, message, "CAN 1", 9)


@pytest.mark.parametrize("name, unit, key", [
    # Names of real cars, from the databases of opendbc
    ("ACC_Status_ACC", "", "acc.state"), ("ACCMode", "", "acc.state"),
    ("MainMode_ACC", "", "acc.enabled"), ("ACC_Wunschgeschw", "km/h", "acc.set_speed"),
    ("DAS_accState", "", "acc.state"), ("AWV_Warnung", "", "fcw.warning"),
    ("FCA_CmdAct", "", "aeb.active"), ("FCA_Status", "", "aeb.state"),
    ("FCA_TimetoCollision", "ms", "aeb.ttc"), ("DI_aebState", "", "aeb.state"),
    ("LDW_Warnung_links", "", "ldw.warning_left"), ("CF_Lca_IndLeft", "", "lca.warning_left"),
    ("CF_RCTA_IndRight", "", "rcta.warning_right"), ("CF_RCW_Warning", "", "rcw.warning"),
    # Other usual names
    ("FCW", "", "fcw.warning"), ("AEB_DecelRequest", "m/s²", "aeb.acceleration"),
    ("EAB_Status", "", "eba.state"), ("EmergencyBrakeAssistActive", "", "eba.active"),
    ("BlindSpotWarningRight", "", "bsw.warning_right"), ("BSD_Left", "", "bsw.warning_left"),
    ("AccTimeGap", "s", "acc.time_gap"), ("RearCrossTrafficAlertLeft", "", "rcta.warning_left"),
    # Something else
    ("LongAcc", "m/s²", None), ("ACC_X", "m/s²", None), ("AccPedal", "%", None),
    ("AEB_Counter", "", None), ("AEB_CRC", "", None), ("LKA_Torque", "Nm", None),
    ("FcwSetSpeed", "km/h", None), ("Accuracy", "", None),
])  # fmt: skip
def test_names(name, unit, key):
    found, _ = suggest_around([row(name, unit)])
    assert {k for k in found if k.startswith("function.")} == (
        {f"function.{key}"} if key else set()
    )


def test_what_no_function_can_say_is_not_suggested():
    names = "ACC FCW AEB EBA LDW LKA BSW LCA RCTA RCW DOW PDC RAEB".split()
    parts = "Status Active Enabled Fault Override Warning WarnLeft WarnRight SetSpeed TimeGap TTC"
    found, _ = suggest_around([row(f"{n}_{p}") for n in names for p in parts.split()])
    keys = [k for k in found if k.startswith("function.")]
    assert len(keys) > 60 and all(re.match(vocabulary.AROUND, k) for k in keys)


@pytest.mark.parametrize("key, texts, means", [
    ("state", "Off|Disabled|Ausgeschaltet", "off"), ("state", "Standby|Ready|Passive", "standby"),
    ("state", "Active|Engaged|ACC_active|Braking", "active"),
    ("state", "Not Available|Unavailable|Initializing", "unavailable"),
    ("state", "Driver override|Overridden", "override"), ("state", "Fault|Error", "fault"),
    ("state", "Not active|Inactive", "not active"), ("state", "Enabled|On", ""),
    ("state", "SNA|Reserved", "invalid"),
    ("warning", "No warning|None|Off", "no warning"), ("warning", "Early warning|On", "warning"),
    ("warning", "Acute warning|Level 2", "strong warning"),
    ("warning", "Warning left", "warning left"), ("warning", "Warning_Right", "warning right"),
    ("warning_left", "Lit", "warning"), ("warning_left", "Flashing", "strong warning"),
])  # fmt: skip
def test_texts(key, texts, means):
    for text in texts.split("|"):
        assert meanings.meaning(f"function.aeb.{key}", text) == means, text


def first(t, when):
    return t[int(np.argmax(when))] if np.any(when) else None


@pytest.fixture(scope="module")
def does():
    """What the functions do in each sample, with its times."""
    found = {}
    t = np.arange(0, 120, 0.01)
    d = samples.vehicle_drive(t)
    traffic = samples.vehicle_traffic(t, d)
    lamps = samples.vehicle_lamps(t % 100, samples.LAMPS)
    messages = samples_functions.functions(
        t, d, samples_functions.VEHICLE, lamps, samples.vehicle_radar(t, d, traffic),
        samples.by_rear(samples.vehicle_seen_by(t, d, traffic)),
    )  # fmt: skip
    found["vehicle"] = t, messages, d["speed"]
    for name, scenario in SCENARIOS.items():
        trip = Trip(scenario)
        lamps = samples.vehicle_lamps(trip.t, trip.plan.lamps)
        messages = trip.functions(lamps, trip.radar(), trip.seen_by_others())
        found[name] = trip.t, messages, trip.own["speed"]
    return {
        name: (t, {k: np.asarray(v) for x in messages.values() for k, v in x.items()}, speed)
        for name, (t, messages, speed) in found.items()
    }


def test_the_warning_comes_before_the_car_brakes(does):
    """UN R152: at the latest 0.8 s before it, and it asks for at least 5 m/s²."""
    t, x, _ = does["city"]
    brakes = x["AEB_Status"] == ACTIVE
    start = first(t, brakes)
    assert start == pytest.approx(60, abs=0.5)
    assert start - first(t, (x["FCW_Warning"] > 0) & (t > start - 5)) >= 0.8 - 1e-6
    assert np.abs(x["AEB_DecelRequest"][brakes]).max() >= 5
    assert not x["AEB_DecelRequest"][~brakes].any()
    # In the other drives the driver brakes, and is only helped.
    for name in ("vehicle", "country_road"):
        assert not (does[name][1]["AEB_Status"] == ACTIVE).any()
        assert (does[name][1]["EBA_Status"] == ACTIVE).any()


def test_behind_the_car(does):
    t, x, speed = does["vehicle"]
    crosses = x["RCTA_WarnRight"] > 0
    assert crosses.any() and (speed[crosses] < 0).all()  # only while it drives backwards
    assert (x["RCTA_Status"][speed > 2] != ACTIVE).all()
    _, x, _ = does["motorway"]
    assert (x["BSW_WarnLeft"] > 0).any() and (x["BSW_WarnRight"] > 0).any()
    assert (x["LCA_WarnLeft"] > 0).any()


def test_the_lane_and_a_radar_that_fails(does):
    t, x, _ = does["motorway"]
    assert first(t, x["LDW_WarnLeft"] > 0) == pytest.approx(50, abs=1)
    _, x, _ = does["country_road"]
    assert all((x[f"{f}_Status"] >= MISSING).any() for f in ("ACC", "FCW", "AEB"))
    assert not (x["FCW_Warning"][x["FCW_Status"] == FAULT] > 0).any()


def test_the_view(client, drive):  # noqa: F811
    setup = client.get(f"/api/v1/measurements/{drive}/vehicle-setup?suggest=true").json()
    signals = {k: v for k, v in setup["signals"].items() if k.startswith("function.")}
    r = around(client, drive, signals)
    assert r["notes"] == [] and r["objects"] == []
    assert set(r["functions"]) == {"acc", "fcw", "aeb", "eba", "ldw", "lka", "bsw", "lca", "rcta"}
    at = int(np.searchsorted(np.array(r["t_ns"]) / NS, 66))

    def says(function, value):
        n = r["functions"][function][value][at]
        return None if n is None else (r["texts"][int(n)], r["means"][int(n)])

    assert says("fcw", "warning")[1] == "strong warning"
    assert says("aeb", "state") == ("Standby", "standby")
    speeds = [x for x in r["functions"]["acc"]["set_speed"] if x]
    assert speeds and max(speeds) < 60  # m/s
