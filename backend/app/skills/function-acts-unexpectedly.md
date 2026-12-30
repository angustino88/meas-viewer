---
name: function-acts-unexpectedly
title: A function acts although it should not
area: recording
description: The car or a control unit does something that nobody has asked for, such as braking, steering, a warning, less power or a lamp, and the question is why.
---

## What it needs
The signal that shows the action, such as a status, a request or a lamp. What the driver does: pedals, steering wheel, buttons. The inputs of the function, such as objects of a radar, speeds or temperatures.

## How to do it
1. **Find signals** for the action, and for its request and its status. The request says who has asked for it.
2. **Changes of states** or **Search events** for the exact time when it begins and ends, and how often it happens.
3. Find out who has asked for it. Look at the pedals and buttons, and at the requests of all functions that can do the same. For braking, these are for example AEB, ACC, brake assist, ESP and recuperation.
4. **What changed** at the start of the first event. What changed right before the request is closer to the cause than what changed after it.
5. Look at the inputs of the function that has asked, in the last 2 s before it. Was the reason real, such as an object ahead that is really close, or was an input wrong?
6. Compare each important input with a second one that must fit to it, for example the distance of an object with its relative speed.
7. If it happens several times, use **What goes with it**. An input that is different in all events counts more than one of a single event.
8. If it is there the whole time, nothing changes at its start, so do not look for a change. Look with **Statistics** for a value that is unusual the whole time. A function that limits something protects a part. So look at everything that this part does not like: too hot and too cold, a high or low voltage, a nearly empty or full battery, a fault.
9. **Changes of states** for every signal that could be the cause, and compare its times with those of the action: is it there each time, also at the beginning?
10. **Search other recordings** with the same conditions, to see whether it is new or always there.

## How to decide
- The driver has done it: a pedal, a button or the steering wheel moved before the request.
- The function has worked as it was meant: its inputs were right, and they are beyond its limit. Then the cause is the situation or the limit, and no fault.
- An input was wrong: it jumps, freezes or does not fit to a second signal. Then the cause is this sensor or its message, not the function.
- The action was there while the supposed cause was not: this is not the cause.
- A lamp, a warning or a message comes together with the action: this is mostly another effect of the same cause. Go on to what both depend on.
- All inputs are right and within their limits, and it still acts: a wrong condition or calibration in the software.
- No request, but the action is there: look for another function, or for the actuator itself.

## What to watch out for
- What comes after the action is an effect. When the car brakes, the speed, the pitch and the distance change because of it.
- A bus sends in cycles. Two signals that change within 0.1 s can have changed in the other order.
- A status can change later than the request that has caused it.
- When the car is switched off, many things end at the same moment. This says nothing about why they were there.
