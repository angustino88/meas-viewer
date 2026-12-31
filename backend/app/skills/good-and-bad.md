---
name: good-and-bad
title: Compare a bad case with a good one
area: recording
description: The same thing works in one recording, vehicle, version or at one time, and does not work in another, and the question is what is different.
---

## What it needs
A time or a recording in which it works, and one in which it does not, with the same operation if possible.

## How to do it
1. Say in one sentence what is different for people, such as "in the second braking, the pressure comes 0.3 s later".
2. Find the same operation in both, with **Search events** in this recording, and **Search other recordings** for the others.
3. First compare the situation: speed, temperature, load, voltage, gear, and state of charge. A difference there can explain everything.
4. Follow the operation from its beginning, in the order in which things happen: driver, request, control unit, actuator, reaction of the car. **Statistics** of each signal in both times.
5. Stop at the first signal in this order that is different. What comes after it follows from it.
6. **Usual values** for this signal, to see whether the good or the bad one is the exception.
7. **What changed** around the moment of the first difference. If the bad case is there more than once, **Test a cause** with this difference.
8. With two files in one window, use **Compare the files** for signals that must be the same.

## How to decide
- The situation is different, and the reaction is right for each of them: no fault.
- The same situation, and an input is different: go on with this sensor or this message.
- The same inputs, and the output of a control unit is different: another software, calibration or variant, or a state inside that is not recorded.
- The same request, and the reaction of the car is different: the actuator or a mechanical part.

## What to watch out for
- Two drives are never the same. A small difference is no finding. Compare it with how much good recordings differ from each other.
- Check that signals with the same name have the same unit and meaning in both recordings.
- The software version can be the real difference. If it is recorded, compare it first.
