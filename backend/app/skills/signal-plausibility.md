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
   - frozen: it does not change while others that must move with it do. **Search events** with "true_for(delta(S1) == 0)" above 1, and with the other one moving, such as the speed above 10 km/h
   - jump: it changes faster than the thing itself can, such as a car that changes its speed by 30 km/h in 0.1 s. Ask how heavy the thing is: a wheel is much lighter than the car. When it locks or slips, it can change its speed by 100 km/h per second and more, and it is back just as fast. But not from one sample to the next
   - offset: the difference to a second signal is always the same
   - wrong factor: the ratio to a second signal is always the same. **Statistics** of "S1 / S2" shows it: its deviation is small, and its mean is not 1
   - drift: the difference grows slowly, often with the temperature
   - noise: **Frequencies**, or a large deviation while the thing is at rest
5. Compare it with a second source. For the speeds of the wheels and the car, the accelerations, the yaw rate and the steering, **Check a sensor** does this, also with what is possible for a real wheel. For others, use a formula such as "S1 - S2". Good pairs are two channels of a pedal, or a temperature and its neighbor after a cold start.
6. When only one of several equal parts is different, such as one wheel, ask what could do this to it for real. Look at what works on this part at this moment, for example the pressure of its brake, a torque, a load or the road. **Statistics** for a short time around the moment, or **Search events** with these signals, say whether they rise or fall there.
7. **Search events** for the same thing in the whole recording. A loose contact or a broken sensor does not wait for hard braking. So look whether it also happens when nothing works on this part.
8. **Usual values** to see whether it looks the same in other recordings.
9. **What goes with it** during the wrong times, for example a low voltage, a high temperature or a bad road. Then **Test a cause** with what could do it for real, such as the pressure of the brake, and the difference as the effect. When it is there at none of them, the sensor is more likely.

## How to decide
- Only this signal is different, and this happens only while something works hard on this one part: it was most likely real, also when the equal parts do not show it. It is clearer when a controller answers at the same moment, such as an ABS that lets out the pressure of the brake while the driver still presses the pedal.
- Only this signal is different, and it also happens when nothing works on this part, or the value is impossible: the sensor, its wiring or its calculation.
- All signals of the same control unit or message are wrong at the same time: the control unit, its supply or the bus.
- The others show it too, each in its own way: it was real. Then ask what has caused it.
- It is wrong by a fixed factor or offset: a wrong unit, factor or offset in the DBC file, or a calibration. The sensor is usually fine.
- It keeps its last value or shows a fixed one, and its messages are missing or their live counter stands still: the communication and not the sensor.

## What to watch out for
- A place in a list of objects gets another object, with another ID. Its distance then jumps, and this is no fault.
- Two signals can have the same source. Then they agree although both are wrong.
- Two signals that mostly agree can be apart for a good reason, such as the pressure of the pedal and of the brakes in an electric car, while its motor slows it down. When it is the same each time, look for what else works then, before you call one of them wrong.
- Differences while the car turns, brakes hard or the wheels slip are real.
- A recording often has no signal for "sensor OK" or "ABS works now". That it is missing speaks neither for nor against a cause.
- A filtered signal is later than the one that it comes from. Compare them in a steady time.
