---
name: code-wrong-numbers
title: "Wrong values in the software: units, factors and overflow"
area: code
description: A value that the software calculates is wrong, jumps to an extreme value, is wrong by a factor, stops at a limit, or changes its sign, and the inputs are right.
---

## What it needs
The value in the recording, and its inputs. The source code that calculates it. The factor and offset of the signals in the DBC file.

## How to do it
1. **Statistics** and **Search events** for when the value is wrong, and how: a factor, an offset, a jump, a limit, or a wrong sign.
2. Compare the numbers with the usual limits of types: 127, 255, 32767, 65535, and 2147483647, each with the factor of the signal.
3. **Search the code** for the variable, and follow it from the input to the output. **Read the code** of each function on the way.
4. In each line, write down the unit and the type of both sides. Look for:
   - different units, such as km/h and m/s (3.6), degrees and radians (57.3), bar and kPa (100), ms and s
   - a product or a sum that is larger than its type, also as a value in between
   - a division of integers, which cuts off the rest
   - signed and unsigned together, and a difference of unsigned values below 0
   - a cast to a smaller type, and a shift
   - a division by a value that can be 0
   - a factor or offset that is used twice or not at all, when receiving and when sending
5. Calculate the suspicious line with formulas, and compare it with the recorded value: **Check a rule** with "S1" and the calculation, or **Search events** with the difference of both.
6. Check the largest and smallest inputs of the recording with **Statistics**, and calculate whether the type is large enough for them.

## How to decide
- The value jumps by the whole range of a type at the moment when the calculation passes its limit: an overflow.
- The value is wrong by a constant factor that is the one between two units: a missing or double conversion.
- The value is right inside and wrong on the bus, or the other way round: the factor of the message, in the code or in the DBC file.
- The value stops at a round number: a limit in the code. Look whether it is meant.

## What to watch out for
- The size of `int` and `long` depends on the processor. Say it, if the result depends on it.
- An overflow of an unsigned type is allowed and is often meant, such as for counters and timers.
- If the wrong inputs do not come up in this recording, the line can be wrong and still not be the cause here.
