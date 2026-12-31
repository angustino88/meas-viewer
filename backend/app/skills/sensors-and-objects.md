---
name: sensors-and-objects
title: What a radar or a camera has seen, or missed
area: recording
description: An object, a lane, a traffic sign or a traffic light is missing, seen too late, seen where nothing is, lost, or has a wrong distance or class, or a driver assistance function reacts to the wrong object.
---

## What it needs
The list of objects, lanes or signs with their ID, distance, speed, class and probability. The status of the sensor. If possible, a second sensor, the target of the function, or a video.

## How to do it
1. **Find signals** for the object of the question: ID, valid, distance, relative speed, class, probability, and which one is selected. Also for the sensor: status, blocked, blind, fail, temperature, confidence and quality.
2. Find its place in the list and its ID. **Search events** with "ID = 73", and with the distance, class and probability as what is measured, shows this one object from its first to its last moment. Its place in the list can change, so also look for the same ID in the other places.
3. Look at the sensor at this time: was it blocked, starting or too hot? Flags are often only 0 or 1, so use **Search events** with "= 1" for them, and **Changes of states** for a status with names.
4. Check whether the object fits to itself. The change of its distance has to be its relative speed: **Search events** with "abs(derivative(S1) - S2)" above 5 m/s for at least 0.3 s, with the same ID and only while the car drives straight, such as "abs(yaw rate)" below 5 deg/s.
5. Compare it with a second sensor, or with the car: something that stands still comes closer exactly as fast as the car drives.
6. For a function that reacts to it: which object is its target? The distance of the target is the one of the object that it follows. A jump there is mostly a change to another object.
7. If it is lost several times, **What goes with it**, and **Test a cause** for the best reason, such as a turn, the distance, a low sun, rain or a tunnel.

## How to decide
- The sensor reports blocked, blind or a fault at this time: go on with what has caused this. The function only follows it.
- The ID changes, but distance and speed go on: the same object, which was lost for a moment and found again.
- The ID and the distance change together: another object. This is normal.
- One sensor sees it and the other one does not: compare the range and the field of view of both, before you call one of them wrong.
- It is there with a low probability or only for a few cycles, and no other sensor has it: probably something that is not there, such as a reflection.
- Object and target were right, and the function reacted late or not at all: go on with the function, and not with the sensor.
- All objects or lanes are gone at once: the sensor, its message or its supply, and not the road.

## What to watch out for
- A place without an object has the value 0. A distance of 0 m with the ID 0 is no object, and no jump.
- An ID is used again later for another object. Look at one time only.
- A time to a collision is invalid while nothing comes closer. This is no fault.
- In a turn, the distance ahead also changes because the car turns. This is no fault of the sensor.
- "No lines" can mean that the road has none. Then it is right that a function is not available. But a camera that is blocked or too hot can say the same, so look at its status first.
- Whether something was really there, only a video or a second sensor can show. Without one, say so.
