---
name: code-against-requirement
title: Does the software always do what it should
area: code
description: The question is whether a function works as it is required or specified, without a certain moment, or whether there is a fault in the software at all.
---

## What it needs
What the function should do: a requirement, a specification or a rule in the knowledge, or a comment in the code. The source code, and a recording in which the function had something to do.

## How to do it
1. **Search the knowledge** for the requirements of the function, and **Search the code** for their numbers and for comments that describe what is meant.
2. **Read the code** of the function, and write its rule as one condition for each state that it sets.
3. Write the rule of the requirement in the same way. Compare both, word by word: and or or, above or at least, the limits, the units, and what happens with invalid inputs.
4. **Check a rule** with the conditions of the code, over the whole recording. This says whether you have understood the code, and whether this version is in the car.
5. **Check a requirement**, if the knowledge has it with an ID. Else, **Check a rule** with its conditions. Each time when only this one differs is a time when the software was wrong.
6. For the first of these times, use **Check the logic**, to show which part of the condition is the reason.
7. Look for what is not handled: invalid values, a lost message, the first cycle after the start, and values exactly at the limit.
8. **Search other recordings** for the same situation, to see how often it happens.

## How to decide
- The code and the requirement are the same, and the recording fits: the software is right in this recording. Say which situations have not come up in it.
- The code differs from the requirement, and the recording shows a time when it matters: a fault that is proved.
- The code differs, but it never matters in this recording: a fault that is possible. Say which situation would show it.
- The code fits to the requirement, and the recording does not: another version, a calibration, or another place that sets the state.

## What to watch out for
- A comment can be older than the code. If both differ, say it, and do not decide alone which one is right.
- Without a requirement, there is only what the code does. Then say what you have assumed.
- Checking one moment proves nothing about the others. The whole recording counts.
