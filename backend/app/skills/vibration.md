---
name: vibration
title: Vibration, noise and swinging
area: recording
description: Something vibrates, shakes, hums or swings, or a signal goes up and down regularly, and the question is what it comes from.
---

## What it needs
A signal that shows it and is sampled fast enough: at least twice as fast as the vibration, better ten times. The speed of the car and the speeds of engine, motor and wheels.

## How to do it
1. **Find signals** for accelerations, yaw rate, wheel speeds, torque, steering torque, and the signal of the question.
2. **Search events** or **What goes with it** for when it is there: at which speed, engine speed, load, while braking or in a turn.
3. **Frequencies** in a time in which it is clearly there, with a steady speed. Note the strongest frequency, and up to which one the samples can show something.
4. **Frequencies** again at another speed. This is the most important step: does the frequency move with the speed or not?
5. Calculate what turns with this frequency:
   - a wheel: speed in m/s divided by the circumference of the tire. With 2 m, this is 13.9 Hz at 100 km/h
   - engine, motor or shaft: revolutions per minute divided by 60
   - ignition of a four-stroke engine: that value times the number of cylinders, divided by 2
6. Compare the wheels with each other, for example with "S1 - S2", to find the one that is different.
7. **Test a cause** for what seems to start it, such as the brake or a speed range, with the vibration as the effect.
8. **Usual values**, to see how strong it usually is.

## How to decide
- It moves with the speed of the car and fits to one turn of a wheel: balance, a flat spot or a bent rim. Two or more times for each turn: tire, brake disc or bearing.
- It moves with the engine speed, whatever the gear: engine, its mounts or what it drives.
- It is only there while braking: brake disc, or the ABS, which also makes the pressure pulse.
- The frequency stays the same at all speeds: a natural frequency of a part, or a controller that swings. In the second case, a request swings too.
- It is there while the car stands and nothing turns: a fan, a pump, a controller, or noise of the measurement.

## What to watch out for
- A frequency above half of the sampling rate appears as a wrong, lower one. If the result is near this limit, say that it can be wrong.
- During acceleration, the frequency moves, and the result is blurred. Use a short time with a steady speed. Over a whole drive, the strongest "frequencies" are below 1 Hz and are only the driving itself.
- A bus message with a cycle of 20 ms cannot show more than 25 Hz.
