---
name: function-not-available
title: A function does not act, switches off or reports a fault
area: recording
description: A function is not available, stays in standby, ends by itself, reports a fault or does not react, although somebody expects it, and the question is which condition is missing.
---

## What it needs
The status of the function, if possible with a reason why it is off. The conditions under which it works, from the knowledge or a specification. The status signals of the sensors and functions that it depends on.

## How to do it
1. **Search the knowledge** for the conditions of the function: speed range, sensors, doors, belts, gear, temperature, voltage.
2. **Changes of states** of its status. Note whether it never becomes active, ends while it works, or changes to a fault. These three have different causes.
3. **Find signals** for reasons, such as "inhibit", "reason", "error", "fail", "blocked", "not available" and "degraded". Such a signal often has the answer. When it is only 0 or 1 without names of states, use **Search events** with "= 1".
4. When it ends or changes to a fault: **What changed** at this moment.
5. When it never becomes active: check each condition of its list with **Search events** or **Statistics**, one after the other, and note which one is not true.
6. Look whether other functions change at the same moment. When several of them go at once, look for what they share: a sensor, a message, a control unit or the supply voltage.
7. Look whether the result is there anyway, because something else does the work. Then the first one is held back on purpose. An example is an electric car that slows down with its motor: the power of the motor is below 0, the car gets slower as the driver wants, and the brakes get pressure only when this is not enough.
8. Read the results of **Bus health** and **Trouble codes** for missing messages and stored faults of the sensors that it needs. Do these steps only if their results are not there yet.
9. **Test a cause** for the best reason, with the state of the function as the effect. If it was also not available without this reason, there is a second one.
10. Look when it is available again, and what was back right before.

## How to decide
- One condition is not true: that is the cause, if the function is off exactly as long as it is not true. Check it at every change, not only at one.
- Several functions at the same moment: the cause is in what they share.
- A sensor reports a fault first: go on with why it does. The function only does what it should.
- Something else does the same work at the same times: this is the cause and not a fault, above all when it is the same each time.
- The driver has done it: brake, button or steering against the function are normal reasons to end it.
- All known conditions are true: say this, and which signals of the internal status have to be recorded.

## What to watch out for
- A function often waits some time before it reports a fault, and before it takes it back. So look also up to 5 s before the change.
- Standby is no fault. Read what each state means before you call it one.
- That a function does not act can be right, because another one was faster, such as steering instead of braking.
