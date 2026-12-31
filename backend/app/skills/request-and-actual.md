---
name: request-and-actual
title: An actual value does not follow its request
area: recording
description: Something reacts too late, too weakly, too strongly or swings, such as pressure, torque, steering angle, speed or temperature compared with its target, or a controller does not work well.
---

## What it needs
The request and the actual value of the same thing, in the same unit. The status of the controller, its limits, and what works against it, such as load, voltage or temperature.

## How to do it
1. **Find signals** for the request (target, desired, demand, setpoint, Soll) and for the actual value (measured, feedback, Ist). Check that both have the same unit and mean the same place.
2. **Search events** for the times when they are apart, with a formula such as "abs(S1 - S2)" above a limit, and a duration that leaves out the normal delay.
3. **Search events** for the request itself, such as below -1 m/s², and measure both signals in it. For the first events, the result says from when to when each of them falls and rises, and its largest value. So one step shows how much later the actual value begins and ends, whether it goes beyond the request (overshoot), and what is left between them at the end (offset).
4. Compare several events. The same delay each time belongs to the system. One event that is different needs a reason.
5. **Frequencies** of the actual value in a time with a constant request, if it swings.
6. Look whether the actual value has reached a limit: it stays at one value while the request goes on. Look for signals such as "limit", "saturated", "derating" and "max".
7. **What goes with it** during these times: voltage, temperature, load, another function that also asks for something. **Test a cause** with the best one, with the difference as the effect.
8. **Usual values** or **Search other recordings** to see whether the same difference is there in others.

## How to decide
- Later than usual, but then right: a long way of the message, a slow actuator, a low voltage, or cold oil.
- Always lower or higher by the same amount: an offset of the sensor, or a controller without an integral part.
- It stays below at high requests only: a limit is active, or the actuator is too weak.
- It swings with a constant request: the controller is too strong, or something mechanical has play. If the request swings first, look at who sends the request.
- It stays low, but the car does what was asked: something else does a part of the work, such as the electric motor instead of the brakes. Look for its power or torque at these times.
- It does not react at all, and the car does not do it either: the request does not arrive, the function is not enabled, or the actuator has failed.

## What to watch out for
- Several functions can send a request. The actuator follows the one with priority, and not the one that you look at.
- When the request itself is limited in its slope, compare with the limited one.
- The first reaction can be hidden by the cycle time of the message. Below about 0.1 s, a delay on the bus says little.
