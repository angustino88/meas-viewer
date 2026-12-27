# Knowledge for Meadas

Write down here what you know, also without Meadas. Then a person who can edit the workspace adds it. The examples are invented: delete them first.

## Cases

One table for each problem that is solved. Only write a cause that was confirmed, because the assistant relies on it.

### What to write

| Field | What to write |
|:---------------|:-------------------------------------------------------------------|
| **Title** | What happens and when, in up to 10 words |
| **Symptom** | What you see: signals with values and times, trouble codes, and under which conditions |
| **Cause** | What it really was |
| **How it was proved** | The measurement or test that shows it, with values. You can leave this empty |
| **What it was not** | What else you checked, and why it was not the cause. You can leave this empty |
| **Fix** | What you changed, and how you checked that it helped |
| **Lesson learned** | What to look at first the next time, or how to avoid the problem. You can leave this empty |
| **Pattern in the recording** | The search that finds this problem again: 2 to 4 conditions that are only true together when the problem is there, and how long they last. You can leave this empty |
| **Tags** | The vehicle, project or version, with commas between them. Leave this empty if it is true for all |

### Example: radar drops out after a cold start

| Field | Example |
|:---------------|:-------------------------------------------------------------------|
| **Title** | Radar drops out after a cold start |
| **Symptom** | RadarStatus shows Failed for about 3 s after the engine start. Only below 0 °C |
| **Cause** | BatteryVoltage fell to 6.4 V during the start, because the battery was old. The radar resets below 7 V |
| **How it was proved** | 5 cold starts with a new battery: the lowest voltage was 8.9 V, and the radar stayed on |
| **What it was not** | The plug of the radar: it was dry, and moving it changed nothing |
| **Fix** | New battery |
| **Lesson learned** | When a control unit drops out during the start, look at BatteryVoltage first |
| **Pattern in the recording** | BatteryVoltage < 7 and RadarStatus = Failed, for at least 0.5 s |
| **Tags** | Model A, Release 3 |

### Case 1

| Field | Your text |
|:---------------|:-------------------------------------------------------------------|
| **Title** |  |
| **Symptom** |  |
| **Cause** |  |
| **How it was proved** |  |
| **What it was not** |  |
| **Fix** |  |
| **Lesson learned** |  |
| **Pattern in the recording** |  |
| **Tags** |  |

### Case 2

| Field | Your text |
|:---------------|:-------------------------------------------------------------------|
| **Title** |  |
| **Symptom** |  |
| **Cause** |  |
| **How it was proved** |  |
| **What it was not** |  |
| **Fix** |  |
| **Lesson learned** |  |
| **Pattern in the recording** |  |
| **Tags** |  |

### Case 3

| Field | Your text |
|:---------------|:-------------------------------------------------------------------|
| **Title** |  |
| **Symptom** |  |
| **Cause** |  |
| **How it was proved** |  |
| **What it was not** |  |
| **Fix** |  |
| **Lesson learned** |  |
| **Pattern in the recording** |  |
| **Tags** |  |

For more cases, copy an empty table.

## Rules

One row for each limit, or for what is normal.

| Title | Rule | Tags |
|:-------------------|:-----------------------------------------|:------------|
| Example: supply voltage while driving | BatteryVoltage must be 11 to 15 V while the engine runs. Below 11 V for more than 1 s, control units can reset | Model A |
|  |  |  |
|  |  |  |
|  |  |  |
|  |  |  |
|  |  |  |

## Terms

One row for each abbreviation or word that a new colleague does not know.

| Title | What it means | Tags |
|:-------------------|:-----------------------------------------|:------------|
| Example: BMS | Battery management system. The control unit that watches the cells of the high-voltage battery | Model A |
|  |  |  |
|  |  |  |
|  |  |  |
|  |  |  |
|  |  |  |

## Before you send it

- Every number has a unit and a condition: “below 11 V for more than 1 s”, not “voltage too low”.
- The signals have the same names as in the recording. Everyday words are there too.
- Each case is about one problem only.
- There are no names of people or customers, and nothing that the AI of your company must not see.
- The examples are deleted.

## Add it in Meadas

1. Open the workspace, click **Share**, then **Knowledge**.
2. Click **New case**, **New rule** or **New term**, and copy the texts into the fields with the same names.
3. For a case with a pattern, open a recording with the problem instead. Search for the pattern in **Events**, then click **Save as case**.
