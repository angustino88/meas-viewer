"""Which signals the dashboard gets by itself."""

import pytest

from app.api.schemas import VehicleRole
from app.processing import vocabulary
from app.services.instruments import role_of, suggest_instruments
from app.services.matching import Row


def row(name, unit="", table=None):
    return Row(name, name, unit, "", "numeric", table, "", "CAN 1", 9)


@pytest.mark.parametrize("role, unit, names", [
    ("engine_speed", "rpm", "EngineSpeed|EngSpd|Engine_RPM|nMot|Motordrehzahl|EngN_EngineSpeed"),
    ("power", "kW", "MotorPower|ElectricPower|Drive_Power|HV_InverterPower|TractionPower"),
    ("coolant_temperature", "degC", "CoolantTemp|EngCoolantTemp|ECT|Kuehlmitteltemperatur"
                                    "|Engine_Coolant_Temperature"),
    ("battery_temperature", "degC", "BatteryTemp|HV_BatteryTemperature|BMS_Temp|PackTemp"),
    ("outside_temperature", "degC", "OutsideTemp|AmbientAirTemp|Aussentemperatur|AmbTemp"),
    ("fuel_level", "%", "FuelLevel|Fuel_Tank_Level|FuelLvl|Tankinhalt"),
    ("battery_level", "%", "BatterySoC|SOC|StateOfCharge|ChargeLevel|HV_Battery_Level"),
    ("range", "km", "DistanceToEmpty|DTE|RemainingRange|Reichweite|ElectricRange"),
    ("odometer", "km", "Odometer|ODO|TotalDistance|Mileage|Kilometerstand|TotalVehicleDistance"),
    ("check_engine", "", "MIL|CheckEngine|EngineWarningLamp|MIL_On|Engine_MIL_Status"),
    ("oil_pressure", "", "OilPressureWarning|LowOilPressure|EngOilPressLamp"),
    ("coolant_hot", "", "CoolantWarning|EngineOverheat|CoolantTempWarningLamp"),
    ("charging", "", "ChargeWarningLamp|BatteryChargeWarning|AlternatorFault|Ladekontrolle"),
    ("brake_system", "", "BrakeWarningLamp|BrakeFluidLow|BrakeSystemFault"),
    ("parking_brake", "", "ParkingBrake|EPB_Status|ParkBrake_Active|Handbremse|Feststellbremse"),
    ("abs", "", "ABS_Warning|ABS_Fault|AbsWarningLamp"), ("esc", "", "ESC_Warning|ESP_Lamp"),
    ("airbag", "", "AirbagWarning|SRS_WarningLamp|Airbag_Lamp"),
    ("seat_belt", "", "SeatBeltWarning|BeltUnfastened|SeatbeltReminderLamp"),
    ("tyre_pressure", "", "TyrePressureWarning|TPMS_Warning|TirePressureLow"),
    ("fuel_low", "", "FuelLow|LowFuelWarning|FuelLowLamp"),
    ("door_open", "", "DoorOpen|DoorAjar|AnyDoorOpen"),
    ("door_fl", "", "DoorFL_Open|DoorOpenFL|Door_FL|DoorAjarFrontLeft|DriverDoorOpen"
                    "|BCM_DoorFL_Status|FrontLeftDoorState|Tuer_vorn_links_offen|FL_Door_Ajar"),
    ("door_fr", "", "DoorFR_Open|PassengerDoorOpen|DoorStatusFR"),
    ("door_rl", "", "DoorRL_Open|RearLeftDoorAjar|DoorStatRL"),
    ("door_rr", "", "DoorRR_Open|RearRightDoorOpen|Door_Rear_Right_Sts"),
    ("trunk", "", "TrunkOpen|TailgateStatus|Trunk_Ajar|Heckklappe_offen|TrunkLidOpen"),
    ("hood", "", "HoodOpen|BonnetStatus|EngineHoodAjar"),
    ("ready", "", "ReadyLamp|VehicleReady|HV_Ready|Ready"),
    ("power_limited", "", "PowerLimited|LimpHome|PowerReduced"),
    ("ev_system", "", "EV_SystemWarning|HV_System_Fault"),
])  # fmt: skip
def test_suggested_instruments(role, unit, names):
    names = names.split("|")
    assert {x: role_of(row(x, unit)) for x in names} == dict.fromkeys(names, role)
    assert suggest_instruments([row(x, unit) for x in names]) == {role: min(names, key=lambda x: (
        len(x), x))}  # fmt: skip


@pytest.mark.parametrize("unit, names", [
    ("rpm", "MotorSpeed|WheelSpeedFL|FanSpeed|EngineSpeedTarget|IdleSpeed|TurbineSpeed"),
    ("kW", "BatteryPower|MaxMotorPower|EnginePower|ChargePowerLimit|HeaterPower"),
    ("degC", "CabinTemp|OilTemp|BatteryTempMax|MotorTemp|CoolantTempTarget|InsideTemp"),
    ("%", "ThrottlePos|SoC_Target|SoC_Min|BrakePedal|EngineLoad|Humidity"),
    ("km", "TripDistance|TripMeter|ViewRange"), ("m", "Obj1_Range|LaneLeft_Range|RangeRate"),
    ("V", "BatterySoC|FuelLevel|EngineSpeed"), ("bar", "OilPressure|TyrePressureFL"),
    ("", "Range|MotorPower|BatteryVoltage|EngineState|DoorLock|DoorLockFL|DoorHandleFL|DoorClosedFL"
         "|DoorFL_Window|DoorFL_OpenRequest|DoorFL_Lamp|DoorModuleFL_Alive|Trunk|BootState"
         "|TrunkLight|TailgateMotor|HoodSwitchFault|BrakePressed|SeatBeltFastened"
         "|ParkingBrakeRequest|ABS_Active|Airbag_CRC|FuelType|BatteryStatus|EscTorque|Door|Cruise"
         "|ParkingBrakeSwitch|ReadyRequest|PowerLimit|TyreSize|AebWarning|FcwWarning|Generator"
         "|Obj1_DoorOpen|HighBeam|Absolute|Escape|Distance"),
])  # fmt: skip
def test_what_is_not_for_the_dashboard(unit, names):
    names = names.split("|")
    assert {x: role_of(row(x, unit)) for x in names} == dict.fromkeys(names)


@pytest.mark.parametrize("role, unit, names", [
    ("brake_pressure", "bar", "BrakePressure|BrakePress|ESP_Bremsdruck|BRK_Prs"),
    ("brake_pressure", "MPa", "BrakePressure"),
    ("pedal_pressure", "bar", "BrakePedalPressure|DriverBrakePressure|Fahrerbremsdruck|pMC"
     "|MasterCylinderPressure|Hauptbremszylinderdruck"),
    ("steering_speed", "deg/s", "SteeringWheelSpeed|SteeringAngleSpeed|SteeringRate|StrWhlAngSpd"
     "|Lenkwinkelgeschwindigkeit|LenkradGeschwindigkeit|LW_Geschw|SAS_Speed"),
    ("steering_speed", "", "SteeringWheelSpeed"),
    # Of one brake, of something else, or perhaps only a switch
    (None, "bar", "BrakePressureFL|BrakePressure_Rear|TargetBrakePressure|BrakeBoosterPressure"
     "|TyrePressure|OilPressure|ParkBrakePressure|FuelPressure"),
    (None, "", "BrakePress|BrakePressure|WheelSpeed|SteeringWheelTorque|SteeringWheelAngle"),
    (None, "deg/s", "YawRate|WheelSpeed|RearSteeringSpeed|SteeringAngleSpeedTarget"),
    (None, "km/h", "SteeringWheelSpeed|WheelRange"),
])  # fmt: skip
def test_how_hard_the_driver_acts(role, unit, names):
    assert {x: role_of(row(x, unit)) for x in names.split("|")} == dict.fromkeys(
        names.split("|"), role
    )


def test_a_level_with_texts_is_no_measured_one():
    assert role_of(row("FuelLevel")) == "fuel_level"
    assert role_of(row("FuelLevel", table={"0": "Low", "1": "High"})) is None


def test_every_input_of_the_dashboard_can_be_chosen():
    assert {*vocabulary.INSTRUMENTS, *vocabulary.TELLTALES} <= set(VehicleRole.__args__)
