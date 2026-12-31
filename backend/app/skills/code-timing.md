---
name: code-timing
title: "Timing in the software: delays, order and old values"
area: code
description: The software reacts too late, too early, only sometimes or for too short a time, ignores a short event, or works with an old value after a message was lost.
---

## What it needs
The times of the event and of the reaction in the recording. The source code with its counters, timers and the functions that run in cycles. The cycle times of the messages and tasks, if they are known.

## How to do it
1. **Search events** for the event with its duration, and for the reaction. Note the time between them, for several events if there are more.
2. **Search the code** for what delays or holds: "debounce", "timer", "counter", "cnt", "delay", "timeout", "filter", "hyst", "cycle", "prev" and "old".
3. **Read the code** of these functions. Multiply the number of cycles by the cycle time, to get seconds.
4. Compare it with the recording. **Check a rule** with a duration as the delay that is allowed shows whether the delay explains all differences.
5. Follow the order inside one cycle: is a value read before it is calculated? Then it is always one cycle old.
6. Look for what happens when a message is missing: is there a timeout, which value is used then, and when is it reset?
7. Look at the start and at every reset of counters and timers: are they set back in all branches, also when the condition was only short?
8. Read the result of **Bus health** for messages that are missing at the time of the problem. **Search events** with "cycle_time(S1)" above the usual cycle finds the gaps of one message.

## How to decide
- The event is shorter than the debounce time: the software ignores it as it was meant. Then the question is whether the time is right.
- The delay is the sum of debounce, filter and cycles: no fault, but maybe a wrong limit.
- The reaction depends on when in the cycle the event comes: the order of the tasks, or a value that is shared without protection.
- After a lost message, the old value is used for long: a missing or too long timeout.
- A counter that is not set back: short events add up, until the software reacts to none of them.

## What to watch out for
- The cycle time of a task is often not in the code. If you assume one, say it.
- The recording shows when a message was sent, not when the software has decided.
- A faster debounce can make a function react to disturbances. Name this when you propose it.
