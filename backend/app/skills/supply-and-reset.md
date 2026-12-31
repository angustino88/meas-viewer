---
name: supply-and-reset
title: Supply voltage, and control units that start again
area: recording
description: Several functions fail at once, a control unit starts again or loses its values, a problem comes at the engine start or with large consumers, or the battery or a ground is suspected.
---

## What it needs
The voltage of the 12 V system, as many control units as possible that measure it, the state of the ignition and the engine, and messages with a live counter.

## How to do it
1. **Find signals** for voltages, such as "battery voltage", "KL30", "KL15", "UBat" and "supply", and for the engine and the ignition.
2. **Statistics** of all voltages: the lowest value and its time. Use the limits of the knowledge. Without any, about 9 V during the engine start and 11.5 V with a running engine are usual lower limits.
3. **Search events** for the times below the limit, with how long each one is.
4. Compare the voltage of several control units with a formula, such as "S1 - S2". They should be nearly the same.
5. Look for signs of a new start: messages that are missing for 0.05 to 2 s and live counters that begin again, in the result of **Bus health**, and states that go back to "Init".
6. **What changed** right before the lowest voltage: engine start, steering, a fan, a pump or a heater that was switched on.
7. Compare the order: does the voltage fall before the control unit is missing, or after it? When it happens several times, **Test a cause** with the low voltage says it for all of them, such as "S1 < 9".

## How to decide
- All control units measure the low voltage: the battery, the generator or the DC/DC converter, or a very large consumer.
- Only one control unit measures it: its own supply cable, fuse, connector or ground.
- The voltage is fine, and a control unit still starts again: its software or its hardware, for example a watchdog.
- The voltage falls after the control unit has failed: it is not the cause.
- The low voltage is only there while the engine starts, and all come back: normal, if it is within the limit of the specification.

## What to watch out for
- The voltage on the bus is often sent only every 0.1 to 1 s. A short dip can be missing in it. Then say that it has to be measured directly at the control unit.
- A resistance in a cable only shows when a current flows. Compare the voltages while a large consumer is on.
- While it starts again, a control unit sends nothing or start values. These are no measurements.
