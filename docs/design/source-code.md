# Design: source code for the assistant

Status: steps 1 to 4 are built, and of step 5 the comparison of two versions. This text is the design from before, and `README.md` (**Source code**) says how it works now.
What was built in another way:

| In this design | Built |
|---|---|
| `AI_SOURCE_CODE=true` | `off`, `server` (only with the Meadas token) or `all` (also with personal and team tokens) |
| ZIP of 200 MB | 50 MB, because larger ones are easier as a folder |
| A folder that is chosen again only sends what has changed | Each version is sent completely |
| A worker reads the files | The API does it while it receives them, in small parts |
| Text and index in a folder | One SQLite file for each version, `DATA_DIR/code/<id>` |
| A checkbox adds the code to **Save report** | The code is never in it |
| A warning when the recording has another software version | Not built |
| Table `code_links`: signals that people have confirmed for a variable | Built. Most links need nobody: the code says them itself with `Com_SendSignal`, `Com_ReceiveSignal` and the ports of the RTE |
| **Source code** is next to **Knowledge**, in **AI Assistant** and under **Share** | It is above the list of files, next to **Databases**, and in **AI Assistant**. A folder or ZIP with a project in C or C++ can be dropped on the page like a recording |
| Source code is a part of one workspace | A project can also be shared with other workspaces, by who can edit both. See table `code_shares` |
| **Show in code** in the menu of a signal | **Show in the source code** in the properties of a signal, because there is no other menu |

**Not known yet:** how much better the answers are with a real model. The questions for it are in `benchmark_ai.py`, see [Steps to build it](#steps-to-build-it). Run it with and
without `--without-code`.

## The goal

Somebody debugs a recording, imports the source code of the control unit, and asks "Why does the AEB not brake at 57.4 s?".
Meadas answers with the logic in the software that decided it, shows which condition was true or false in this recording, and
says whether it looks like a fault in the software, and where.

## The proposal in short

1. **Source code** becomes a part of a workspace. Somebody opens a folder, as in VS Code, or a ZIP, with a project and a version. Meadas
   only reads it, and never builds or runs it.
2. **The assistant gets two more steps**, *Search the code* and *Read the code*. It uses them together with the steps that it has
   today, so there is no second AI feature.
3. **Conditions from the code are calculated on the recording.** The AI translates an `if` into a formula with signals, and the
   server calculates it on the original samples. True or false comes from the recording, not from the AI.
4. **Each statement about the code names a file and lines**, and the server only accepts places that the assistant has really read.

Point 3 is what a general coding assistant cannot do: it does not have the recording.

## An example

This uses the sample recording `roadworks.blf`. The C code is invented. The conditions were calculated with the formulas of Meadas
(`processing/formula.py`), so the values are real results.

```c
/* Aeb/Aeb_Decide.c */
118  if ((Fcw_Level == FCW_ACUTE)
119      && (Aeb_Ttc < AEB_TTC_BRAKE)      /* 1.4 s, Aeb_Cfg.h:22 */
120      && (Aes_State != AES_ACTIVE))
121  {
122      Aeb_RequestBrake();
```

| Condition in the code | Formula on the recording | At 58.2 s | When it is true |
|---|---|---|---|
| `Fcw_Level == FCW_ACUTE` | `FCW_Warning == 2` | **true** | 57.4 to 60.0 s |
| `Aeb_Ttc < AEB_TTC_BRAKE` | `AEB_TTC < 1.4` | **true** | 58.15 to 58.4 s |
| `Aes_State != AES_ACTIVE` | `AES_Status != 2` | **false** | not from 58.1 to 60.3 s |
| all of them | | **false** | never between 55 and 62 s |

The answer: the AEB is not broken. The driver steered, the AES became active at 58.1 s, and line 120 blocks the AEB from then on. That is
50 ms before the time to collision fell below the limit. Whether the AES should block it is a question for the specification.

## What was researched

### Meadas today

| What is there | What it means for this feature |
|---|---|
| The assistant works in steps, and each cause names its steps (`agent/loop.py`) | New steps fit in without another structure |
| Steps can calculate formulas with signals (`agent/tools`) | The check of conditions is mostly there already |
| Knowledge cuts documents into passages of 1,200 letters and searches by similar words | Wrong for code: it cuts functions apart, and `Aeb_Ttc` must be found exactly |
| A result can have a fifth of `AI_LIST_CHARS`, 8,000 characters by default | About 150 to 200 lines of code in one step, so long functions are read in parts |
| Workers read documents from a queue in the database | The same way works for code |
| Diagnostics know the DIDs `F189` and `F195` (software versions) | Meadas can warn when the code does not fit the software in the car |

### Finding the right code

- [Embeddings vs. Grep](https://arxiv.org/abs/2611.20455) compared search tools for coding agents. Another search tool changed the result little, and
  another model changed it a lot. A search by words became much better when the AI wrote the identifiers to look for. For search
  alone, words and embeddings together were best.
- So this design searches by words and needs **no embeddings and no other service**, like the knowledge today.
- [A study on faults in HiL recordings](https://arxiv.org/abs/2608.11277) turned signals into short evidence first, and let the AI only decide and explain.
  Its best model named the right place first in 90% and 94% of the cases, but with only 13 recordings. It did not use source code. We
  found no published work that combines recordings and ECU source code, so our own benchmark has to show whether this works.

### Measured here

Tried with two public projects, on this machine:

| Question | Result |
|---|---|
| Is a search without an index fast enough? | Yes. 73 MB of C and C++ (gRPC, 4,981 files) took 0.3 to 0.8 s |
| Does the parser tree-sitter understand AUTOSAR code? | Not reliably. In a small sample with `FUNC(void, BRK_CODE)` and an `#if` that opens a bracket in both branches, it **missed the main function** |
| Is an own scanner enough? | Yes, to find functions. It found all 3 in this sample. Where tree-sitter had no errors, both found the same 90 of 90 functions in opendbc, and 1,424 of 1,457 (98%) in the C files of gRPC. It took 5 s for 38 MB |
| Are signals found in code by their name? | **Often not.** In opendbc, 2% to 82% of the signals of a DBC file are in the code by name. For `vw_mqb.dbc` it is 159 of 1,348. Of its 113 messages, 45 are found by name or ID |

opendbc is no ECU software, and its DBC files describe whole cars, so the last numbers are only a rough guide. They still show that names alone are not
enough, see [From a signal to the code](#from-a-signal-to-the-code).

## What the user sees

### Import

**Source code** is next to **Knowledge**, in **AI Assistant** and under **Share**.

1. Click **Open folder** and choose the folder of the project, or **Import ZIP**, for example from `git archive`. Of a folder, the browser
   only sends the source files. When it is chosen again, it only sends what has changed.
2. Enter the **Project** (`Brake ECU`) and the **Version** (`4.12.0`).
3. Meadas says what it has read: `1,204 files, 310,000 lines, 8,140 functions`, and what it has left out and why.

A new version is added beside the old one. The code can be browsed with a search, so people can use it without an AI.

### Ask

A new choice above the question: **Source code**: `None` / `Brake ECU 4.12.0`. It stays for the next questions in this workspace. If the
recording has another software version in its diagnostics, a warning says so.

New examples below the question: "Which logic sets this signal?" and "Is this a fault in the software?".

### The answer

```text
Summary     The AEB is blocked by the AES. This is what the code says, no fault in the calculation.

Logic       Aeb_Decide.c:118-122  Aeb_MainFunction          at 58.2 s
            ✓ true    FCW_Warning is Acute warning            [Show]
            ✓ true    AEB_TTC < 1.4 s                         [Show]
            ✗ false   AES_Status is not Active                [Show]
            ? unknown Aeb_Inhibit_b is 0                      not in this recording

Causes      Likely    Software: line 120 blocks the AEB while the AES is active   E4 E6
Tests       Record Aeb_Inhibit_b with XCP, or check requirement ... for line 120
```

- **Logic** is new. Each condition has its place in the code and its result. **Show** draws the signals at this time.
- **Unknown** is an answer too. It lists the variables that must be recorded next time, which is often the most useful result.
- Each cause says where the problem is: **Software**, **Calibration**, **Vehicle or wiring**, **Bus or database**, or **Works as designed**.
- A click on a place opens the file at these lines.
- "Is it a fault?" often needs the specification. If the knowledge has no requirement for it, the answer says that the code
  does this, and not that it is wrong.

## How it works

```text
ZIP ─▶ worker: check, filter, convert to UTF-8, find functions and constants
          └─▶ DATA_DIR/code/<id>/ text and index          (never unpacked by its own paths)

Question ─▶ find_signals, what_changed        what happens in the recording
         ─▶ find_in_code("AEB_Status")         where it is written, C1, C2 ...
         ─▶ read_code("Aeb_MainFunction")      lines with numbers, and values of the constants
         ─▶ check_logic(conditions, 58.2 s)    the server calculates true, false or unknown
         ─▶ report                             only with places that were read
```

### New steps of the assistant

| Step | What the AI gives | What it gets |
|---|---|---|
| **Search the code** | Names or words, `*` allowed. No regular expressions, because a bad one can block the server | Up to 20 places with file, line and function. First where something is written, then where it is read |
| **Read the code** | A function, or a file with a line | The lines with their numbers, who calls it, and the constants in it with values: `AEB_TTC_BRAKE = 1.4 (Aeb_Cfg.h:22)` |
| **Check the logic** | Up to 10 conditions, each with its place and formula, and a time | True, false or unknown for each, and when it changes |
| **Where it is set** | A variable, and the value that it got | Every place that sets it, with all conditions to get there. The server finds them, so the AI cannot forget one |
| **Origin of the value** | The conditions of these places as formulas, and a time | For each place: can have set it, ruled out, not known or not checked |
| **Compare the versions** | Another version, and names if only a part is wanted | What has changed: constants with both values, functions with their lines |
| **Check a rule** | Conditions, and what is recorded when they are true | Every time in the whole recording when both differ, so that nobody has to know the time of the fault |

With source code, a question can have 16 steps instead of 12. Without it, nothing changes, also not what is sent.

### From a signal to the code

These ways are tried in this order. The step says which one has found a place, so that a weak one is not taken for a proof.

1. **Confirmed by people.** "`AEB_Status` is `Aeb_State_en`" is kept for the project, as with learned signals.
2. **The exact name**, also inside generated names, such as `ComConf_ComSignal_AEB_Status` or `Rte_Write_PP_AEB_Status`.
3. **The message:** its name, or its ID as `0x501` or `1281`. Needed for code that reads the bytes itself.
4. **A trouble code:** its number or name, up to where the fault is set.
5. **Similar words**, as `processing/names.py` does it for signals today. This is only a hint.

Internal variables in an MF4 file that was recorded with XCP often have the name of the C variable, so they are found by way 2.

### Reading the files

- **Languages:** functions are found in C and C++. Other text files are only searched.
- **An own scanner** instead of a parser: it hides comments and texts, takes the first branch of each `#if`, and matches brackets. The text that is
  shown stays as it was. The AI sees all branches and is told that the switches of the build are not known.
- **Left out:** files that are no text, build results, `.git`, files above 2 MB, and files that usually have secrets (`.env`, `*.pem`, `*.key`).
- **Limits:** 200 MB as a ZIP, 100 MB of text, 50,000 files. They count for the storage of the owner of the workspace.

### Data

| Where | What |
|---|---|
| Table `code_versions` | Workspace, project, version, state, counts, what was left out, who added it |
| Table `code_links` | Project, signal, name in the code, who confirmed it |
| `DATA_DIR/code/<id>` | The text and the index of one version |
| `Analysis.context["code"]` | Which version a question has used |
| `Analysis.result["setters"]` | All places that set something, with their result. Optional too |
| `Analysis.result["logic"]` | Conditions with place, formula and result. It is an optional field, so old answers stay readable |

### What changes in the project

| Part | Change |
|---|---|
| `backend/app/processing/code_writes.py` | New: where something is set, and under which conditions |
| `backend/app/processing/code_scan.py`, `services/source_code.py`, `api/v1/source_code.py` | New: the scanner, import and search, the API |
| `agent/report.py`, `agent/tools/code.py`, `agent/tools/logic.py` | The three steps, `logic` in the report, the check of places |
| `services/cleanup.py`, `services/kept_analyses.py`, the backup | Delete, keep and copy the code correctly |
| `frontend/src/features/code` | New: import, list and viewer |
| `AssistantPanel.tsx`, `Step.tsx`, `report.ts` | The choice of the code, **Logic**, links to places |
| Manual, pictures, README, guide | As `CLAUDE.md` asks for each feature |

## Protecting the code

Source code is more sensitive than anything that Meadas has today, so it gets stricter rules than the knowledge.

| Risk | Rule |
|---|---|
| Code goes to an AI that must not have it | Off until an administrator sets `AI_SOURCE_CODE=true`. The question says that parts of the code are sent. Without this, code can only be searched by people |
| It goes out with a personal token | Such tokens can be under a private contract, so they are refused for questions with code, unless the administrator allows it |
| A workspace is shared by link | Only people who can **edit** see code. The invented software in **Examples** is the one exception. Others see the answer with file and line, but not the code in the steps |
| Code stays in old answers | When a version is deleted, its lines are removed from all steps. The archive never keeps them |
| Code leaves with a saved report | **Save report** has places without code. A checkbox adds it |
| A comment in the code gives the AI orders | It is data, as today. The AI can only choose steps, and none of them writes anything |
| A harmful ZIP | The names in it are never used as paths, and sizes are limited while reading, as in `parsers/zip_file.py` |

**Look only in** limits signals, not code. The AI can read the name of a hidden signal in the code, and the interface has to say this.

## As in VS Code, with the own AI endpoint

VS Code can use an [own endpoint](https://code.visualstudio.com/docs/agent-customization/model-providers) as its AI. The model does not get the project. It asks for a search or a file,
the editor carries that out, and only the result goes to the endpoint. This design works the same way:

| | VS Code | Meadas |
|---|---|---|
| The AI | Own endpoint in the settings | The same `AI_BASE_URL` and `AI_MODEL` as today |
| Who searches and reads the code | The editor, on the PC | The server of Meadas, in its copy of the folder |
| What the AI gets | The parts that it asks for | The parts that it asks for, at most 8,000 characters in a step by default |
| What the model must be able to do | Tool calling, for agents | Only answer with JSON, as today. So also models without tool calling work |
| What it knows besides the code | Files of the project | The recording, buses, trouble codes and the knowledge |
| Can change the code | Yes | No |

The endpoint does not have to know the source code, and it needs no access to a Git server.

## What was not chosen

| Alternative | Why not |
|---|---|
| Add code to **Knowledge** as documents | Quick to build, but it cuts functions apart, has no lines, and finds similar names instead of the right one |
| tree-sitter | It missed functions with AUTOSAR macros. It can be added later for other languages |
| libclang | Exact, but it needs all headers and build settings, which people usually do not have at hand |
| Embeddings | Another service and another index, with little gain for an agent |
| Send the whole project to the AI | Too large, too expensive, and more code leaves than needed |
| Leave the folder on the PC, and let the browser read it for each step | Nothing would be stored on the server. But the function for it is [missing in Firefox and Safari](https://caniuse.com/mdn-api_window_showdirectorypicker), colleagues could not open the places in an answer, and the code would be gone with the next version. Possible later for code that may not be stored |
| Only export evidence for a coding tool on the PC | Useful as an addition, but then nobody else in the team sees the answer, and the logic is not checked on the samples |

## Steps to build it

Each one is a pull request that is useful by itself.

1. **Import and search:** scanner, storage, rights, import of a folder or a ZIP, viewer. Works without an AI.
2. **The assistant reads code:** *Search the code*, *Read the code*, places in causes, `AI_SOURCE_CODE`.
3. **Check the logic:** the third step and **Logic** in the answer. This is the main benefit, so 2 should not stay without it for long.
   **Origin of the value** was added after this: a state such as "FCW is active" is set by several scenarios, and the first place that fits does not have to be the right one.
   **Check a rule** compares a rule with the whole recording. It finds a fault without its time, and shows whether an explanation is always true.
4. **Links:** confirm which signal is which variable, and **Show in code** in the menu of a signal.
5. **Later, if needed:** compare two versions ("what changed since it worked?"), Git instead of a ZIP, A2L files for internal variables.

**How we know that it works:** an invented ECU project is added to the examples. Its logic fits to the sample recordings, and some faults are built in. `benchmark_ai.py`
gets questions about it: the right function must be named, and correct software must not be called faulty. The same
questions are asked with and without the code. If 2 and 3 do not give clearly more right answers, 4 and 5 are not built.

## What can go wrong

- **The code does not fit the car.** Another version, variant or calibration gives a wrong answer that sounds right. Constants in the code can be
  overwritten by calibration. The answer always names the version, and says that values are those of the code.
- **The bus is not the inside of the ECU.** A signal is sent later than it is calculated, often by one cycle. A condition that changes within one cycle
  of the chosen time is shown as **unclear**, not as true or false.
- **The AI translates a condition wrongly.** So the original line and the formula are both shown next to the result.
- **Generated code** from Simulink has names such as `rtb_Switch`, which say little. The answers will be weaker there.

## Decided

1. **The AI:** the endpoint that is already set up, used as in VS Code. An administrator still has to switch it on for code with `AI_SOURCE_CODE`.
2. **The code:** mostly C and C++. So the invented project is written in C, and A2L and Simulink stay in step 5.
3. **Who may see it:** only people who can edit the workspace.
