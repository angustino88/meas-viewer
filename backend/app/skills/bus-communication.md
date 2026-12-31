---
name: bus-communication
title: Faults in the communication on the bus
area: recording
description: Messages are missing or late, a control unit reports a lost communication or a U code, there are error frames, wrong counters or checksums, or many signals fail at the same time.
---

## What it needs
A bus log with frames. A DBC or ARXML file, if the content of the messages matters. Trouble codes that begin with U are a good first hint.

## How to do it
1. Read the result of **Bus health**: missing messages, live counters, checksums, invalid values and error frames, each with its times. Only if it is not there yet, do it now.
2. The same for **Trouble codes**. Codes that begin with U say which control unit misses which other one.
3. Sort the findings by their times. Look for the first one, because one fault often causes many others.
4. Find out how much is affected: one message, all messages of one control unit, or everything on a channel. **Search events** with a formula such as "cycle_time(S1) > 0.3", with a signal of the message and a limit above its usual cycle, finds each gap. An event is where the message comes back.
5. **What changed** right before the first finding, above all supply voltages, ignition and states of control units.
6. Check whether the control unit that is missing comes back, and with which values. A live counter that begins again, or start values, mean that it has started again.
7. **What goes with it** when it happens several times: voltage, temperature, bad road, a certain operation. Then **Test a cause** with the best one.

## How to decide
- One message is missing, others of the same control unit are there: its software or its sending condition, or a gateway.
- All messages of one control unit are missing at once: its supply, a reset, or its connection to the bus.
- Everything on one channel is gone or full of error frames: the wiring, the termination or a control unit that disturbs. Or the recording has ended there.
- A live counter stands still, but the message still comes: the task that fills it does not run any more.
- A live counter jumps, and there is a gap in the time: frames are lost on the way or in the recording. It jumps without a gap: the sender itself has left out values.
- A wrong checksum in single frames is a disturbance. In all frames, the algorithm or its range is set wrong here, and the car can be fine.

## What to watch out for
- At the start and the end of a recording, and when the ignition goes off, missing messages are normal.
- "Invalid" is often no fault, but says that there is nothing to measure: no time to a collision while nothing comes closer, no lane while there are no lines. It counts when it is new, or when the thing was there.
- Messages that are only sent when something changes have no fixed time between them. A gap says nothing there.
- The device that records can lose frames too. When all channels have a gap at the same moment, suspect the recording.
