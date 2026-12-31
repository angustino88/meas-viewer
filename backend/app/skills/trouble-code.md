---
name: trouble-code
title: From a trouble code to its cause
area: recording
description: The question names a trouble code (DTC), such as P0301 or U0121, or asks why a control unit has stored a fault or why a warning lamp is on.
---

## What it needs
A recording in which a tester reads trouble codes, or the code from the question. The conditions of the code, from the knowledge: what is monitored, with which limit and for how long.

## How to do it
1. Read the result of **Trouble codes** for all codes, with whether each fault is there now or only stored. Only if it is not there yet, do it now.
2. **Search the knowledge** for the code and its text: what sets it, the limit, the time until it is set, and what heals it.
3. The first letter says where to look: P is the powertrain, C the chassis, B the body, and U the network.
4. **Find signals** for what the code monitors.
5. **Search events** with the condition of the code, such as "voltage below 9 V for 0.5 s". This gives the time of the fault. The time when the tester has read it is much later.
6. **What changed** at this time, to find what has made the condition true.
7. If several codes are there, order them by the time of their conditions, and begin with the first one. Many others can follow from one cause, such as a low voltage or a control unit that is missing. **Test a cause** shows whether the first one was there each time when another one began.
8. If a code comes back after it was cleared, look for what happens between the clearing and its return.

## How to decide
- The condition was true in this recording: go on to what has caused it. The code itself is only the message about it.
- The condition was never true here, and the code is only stored: it was set before. Say that this recording cannot show the cause, and under which conditions to record again.
- Codes of many control units at the same time: look for the supply voltage or the network first.
- The code says "no signal" or "signal not plausible": check the signal and its communication before the part is replaced.

## What to watch out for
- A stored code is no fault of now. Read its status in words.
- The text of a code names what was noticed, and not what is broken.
- A code can wait for two drives before it is confirmed. Then the fault can be from an earlier one.
