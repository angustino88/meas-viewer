---
name: code-new-version
title: What a new software version has changed
area: code
description: Something has worked with an older software version and does not work with the new one, or the question is what a change of the version means for this recording.
---

## What it needs
Both versions of the source code. The one of the recording is chosen, and the older one is imported in the same project.

## How to do it
1. Find out what is different for people, and when it is in the recording: **Changes of states** or **Search events**.
2. **Compare the versions** with the names that belong to the problem, such as the function and its signals. Then once more without names, so that no change in shared parts is missed.
3. Sort the changes: conditions and operators, constants and limits, calculations and types, order and timing, new or removed checks, and what only looks different, such as comments and names.
4. For each change that can matter, say what it does differently, and in which situation this can be seen.
5. **Check a rule** with the conditions as they are now, against what the recording shows.
6. **Check a rule** again with the conditions as they were before. The times where only the old rule differs are those where this change matters.
7. Compare these times with the time of the problem.
8. **Read the code** around the change that is left, and look who else uses it.

## How to decide
- The new rule fits to the whole recording, the old one differs exactly at the time of the problem: this change is the reason.
- Both rules give the same at this time: the change is not the reason, however suspicious it looks.
- The new rule does not fit to the recording: the recording is of another version, or another place decides.
- No change explains it: a calibration, another control unit, or a fault that was there before and is only seen now.

## What to watch out for
- A changed constant is easy to miss, and is a frequent reason. Look at all of them.
- A change can be right in itself and still break something that has relied on the old behavior.
- The change that is the reason is not always wrong. The requirement can have changed too, so look for its number in the comments.
