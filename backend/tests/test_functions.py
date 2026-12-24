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
    ("AES_Status", "", "aes.state"), ("AES_Key", "", None),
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
    assert (x["BSW_Status"] == FAULT).any()  # a rear radar


def test_the_roadworks(does):
    t, x, speed = does["roadworks"]
    # The car signals while somebody is beside it, so the lamp in the mirror flashes.
    assert (x["BSW_WarnRight"][t < 6] == 2).any() and (x["LCA_WarnRight"][t < 6] == 2).any()
    assert (x["BSW_WarnLeft"][(t > 14) & (t < 18)] == 2).any()
    # The driver switches the functions on, and steers against the one that keeps the lane.
    for name in ("ACC", "FCW", "LDW", "LKA", "BSW"):
        assert x[f"{name}_Status"][0] == 0 and x[f"{name}_Status"][900] != 0
    assert first(t, x["LDW_WarnLeft"] > 0) == pytest.approx(46.5, abs=1)
    override = x["LKA_Status"][(t > 47.2) & (t < 48.5)]
    assert (override == 3).all()
    # It warns before it helps to steer, and does not brake then.
    steers = x["AES_Status"] == ACTIVE
    assert first(t, steers) > first(t, x["FCW_Warning"] == 2)
    assert (x["AEB_Status"][steers] == 3).all() and not x["AEB_DecelRequest"].any()
    assert (x["LDW_Status"][(t > 71) & (t < 79)] == FAULT).all()  # the camera
    # Somebody comes too fast from behind while the car stands: an early warning, then an acute one
    early, acute = (first(t, x["RCW_Warning"] == level) for level in (1, 2))
    assert 94 < early < acute < 98 and speed[int(early * 100)] < 0.01
    assert set(x["ACC_TimeGap"]) == {0, 2.2, 1.8, 1.4}


def test_the_car_park(does):
    t, x, speed = does["parking"]
    # Backwards out of its place: a car comes from the right, and the car stops by itself.
    brakes = x["RearAEB_Status"] == ACTIVE
    assert first(t, x["RCTA_WarnRight"] == 2) < first(t, brakes) and (t[brakes] < 10).all()
    assert (speed[(t > 8.8) & (t < 13.9)] > -0.05).all()
    assert (x["RCTA_WarnLeft"][(t > 9) & (t < 14)] == 1).any()  # then a bicycle, while it stands
    # A door opens in front of a bicycle, and later a car passes before the driver gets out.
    assert first(t, x["DOW_WarnRight"] == 1) < first(t, x["DOW_WarnRight"] == 2) < 63
    left = t[x["DOW_WarnLeft"] > 0]
    assert 93 < left.min() and left.max() < 100
    # Close to the cars ahead and behind, while it parks
    slot = (t > 85) & (t < 93)
    assert {1, 2} <= set(x["PDC_Warning"][slot]) and not x["PDC_Warning"][speed > 3].any()
    assert (x["PDC_Status"][(t > 36) & (t < 43)] == 0).all()


def test_every_function_does_something(does):
    """In at least one of the recordings. Otherwise nobody can try it."""
    for name in samples_functions.MESSAGES.split():
        if name.endswith("_Status"):
            assert any((x[name] == ACTIVE).any() for _, x, _ in does.values()), name
        elif "_Warn" in name:
            assert any((x[name] > 0).any() for _, x, _ in does.values()), name


def test_the_driver_brakes_or_the_car(does):
    t = np.arange(0, 120, 0.01)
    trip = Trip(SCENARIOS["city"])
    pressed = samples_functions.pedal(t, trip.own, samples_functions.CITY)
    child = (t > 60.2) & (t < 60.8)
    assert trip.own["brake"][child].all() and not pressed[child].any()
    assert pressed[(t > 11) & (t < 12.5)].all()  # for the pedestrian crossing
    trip = Trip(SCENARIOS["parking"])
    pressed = samples_functions.pedal(t, trip.own, samples_functions.PARKING)
    parks = trip.own["gear"] == 15
    assert not pressed[parks & (t > 97)].any() and pressed[int(68.1 * 100)]


def test_the_view(client, drive):  # noqa: F811
    setup = client.get(f"/api/v1/measurements/{drive}/vehicle-setup?suggest=true").json()
    signals = {k: v for k, v in setup["signals"].items() if k.startswith("function.")}
    r = around(client, drive, signals)
    assert r["notes"] == [] and r["objects"] == []
    assert set(r["functions"]) == set(vocabulary.FUNCTIONS)
    at = int(np.searchsorted(np.array(r["t_ns"]) / NS, 66))

    def says(function, value):
        n = r["functions"][function][value][at]
        return None if n is None else (r["texts"][int(n)], r["means"][int(n)])

    assert says("fcw", "warning")[1] == "strong warning"
    assert says("aeb", "state") == ("Standby", "standby")
    speeds = [x for x in r["functions"]["acc"]["set_speed"] if x]
    assert speeds and max(speeds) < 60  # m/s
