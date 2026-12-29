---
name: signal-plausibility
title: Check whether a signal or a sensor is right
area: recording
description: A value looks wrong, jumps, freezes, drifts, is noisy or does not fit to others, or the question is whether a sensor is broken or something real has happened.
---

## What it needs
The signal in question, and at least one other that measures the same or must fit to it. If there are any: the status, the live counter and the voltage of the sensor.

## How to do it
1. **Find signals** for the value, for its status or quality signal, and for others that depend on the same thing.
2. **Statistics** for the smallest and largest value with their times. Compare them with what is possible: an outside temperature of 215 °C or a speed of 655.35 km/h is no measurement but a code for "invalid" or a full range.
3. **Search events** with "invalid" for the signal, and with its status.
4. Check for the usual faults:
   - frozen: it does not change while others that must move with it do
   - jump: its derivative is larger than the thing itself can be, such as a car that changes its speed by 30 km/h in 0.1 s
   - offset: the difference to a second signal is always the same
   - wrong factor: the ratio to a second signal is always the same
   - drift: the difference grows slowly, often with the temperature
   - noise: **Frequencies**, or a large deviation while the thing is at rest
5. Compare it with a second source, with a formula such as "S1 - S2". Good pairs are the four wheel speeds, wheel speed and acceleration, two channels of a pedal, a temperature and its neighbor after a cold start.
6. **Usual values** to see whether it looks the same in other recordings.
7. **What goes with it** during the wrong times, for example a low voltage, a high temperature or a bad road.

## How to decide
- Only this signal is wrong, and all others that must fit to it agree: the sensor, its wiring or its calculation.
- All signals of the same control unit or message are wrong at the same time: the control unit, its supply or the bus.
- The others show it too, each in its own way: it was real. Then ask what has caused it.
- It is wrong by a fixed factor or offset: a wrong unit, factor or offset in the DBC file, or a calibration. The sensor is usually fine.
- It keeps its last value or shows a fixed one, and its messages are missing or their live counter stands still: the communication and not the sensor.

## What to watch out for
- Two signals can have the same source. Then they agree although both are wrong.
- Differences while the car turns, brakes hard or the wheels slip are real.
- A filtered signal is later than the one that it comes from. Compare them in a steady time.
