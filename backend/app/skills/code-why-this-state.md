---
name: code-why-this-state
title: Why the software has decided this
area: code
description: The recording shows a state, a request or a reaction of a control unit, and the question is which condition in its source code has led to it, or which condition was missing.
---

## What it needs
The source code of the control unit that sends the signal, in the version of the recording. The moment when the state changes.

## How to do it
1. **Changes of states** or **Search events** for the exact moment. Write down the state before and after it.
2. **Search the code** for the name of the signal and of its message. The name on the bus is often only the last copy. Follow it back to the variable that the function itself sets.
3. **Where it is set** for this variable, with the value that it got. This lists all places, each with its conditions.
4. **Origin of the value** at this moment, with the conditions of all places. One place that looks right is not enough: the others have to be ruled out.
5. **Read the code** of the place that is left, and of the functions that calculate its inputs.
6. **Check the logic** with one check for each part of the condition, at the moment of the change. This says which part has decided.
7. Go one step back: take the part that has decided, and ask the same for it, until you reach an input from the bus, a sensor or a constant.
8. **Check a rule** over the whole recording, to see whether the explanation is also true at all other times.

## How to decide
- The conditions are true, and they are what a requirement or a comment wants: the software works as it was meant. The cause is the input.
- The conditions are true, but against the requirement: a fault in the software. Name the line and what it should be.
- The conditions are not true, and the state is still there: another place has set it, the version is another one, or a calibration has changed a constant.
- An input is not recorded: say which variable has to be recorded, and what each of its values would mean.

## What to watch out for
- A state that stays until something ends it was decided earlier. Look at the moment when it began, and at what could have ended it.
- The bus shows the result some cycles after the decision. Check the conditions a little before the change too.
- `else if` and `switch` have a hidden condition: all branches before were not true.
- Constants can be changed by a calibration, and lines with `#if` depend on the build.
