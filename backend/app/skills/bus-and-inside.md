---
name: bus-and-inside
title: Follow a value through a control unit
area: recording
description: A bus log and a measurement file from inside a control unit are in the same window, and the question is where a value becomes wrong, late or lost between input, calculation and output.
---

## What it needs
At least two files in one window: the bus log, and what the control unit has recorded inside during the same drive. Both have to be on the same time axis.

## How to do it
1. **Compare the files** without signals for all that have the same name. When most of them are apart by the same time, the files are not aligned exactly. Then do not trust an order of events that is shorter than this time.
2. **Find signals** for the value of the question in both files. On the bus it is often called by its message, and inside by its variable.
3. Make the chain, and give each part a signal: input on the bus, received value inside, checked or filtered value, result of the calculation, sent value inside, output on the bus.
4. **Compare the files** for each pair of the chain that must be the same: the input on the bus and the received value, and the sent value and the output on the bus.
5. Find the first part of the chain that is wrong at the time of the problem.
6. For this part, use **What changed** or **What goes with it** with the signals from inside: status, quality, timeout, substitute value, and mode.
7. **Test a cause** with the best of them, such as the timeout, and the wrong value as the effect.

## How to decide
- The input on the bus is already wrong: the sender. This control unit is not the cause.
- The input is right on the bus and wrong inside: receiving it. Factor, offset, unit, byte order, a timeout or a check that has refused it.
- The inputs are right inside and the result is wrong: the calculation, its parameters or its state.
- The result is right inside and wrong on the bus: sending it. Factor, limit, rounding, or an old value.
- All values are right, but late: add up the cycles and filters of the chain, and compare them with the delay.

## What to watch out for
- One cycle of the message plus one cycle of the task is a normal delay.
- When a message is missing, a control unit goes on with its last value for some time, or takes a substitute value. Inside this looks like a real measurement.
- A signal on the bus has steps, because it has few bits. A difference of one step is none.
