# Design: the AI Assistant

This is how the **AI Assistant** is built, and why. It is for people who change it, run it, or have to decide whether it may be used.
`docs/manual/manual.md` says how to use it, and `README.md` (**The assistant**, **Knowledge**) has all limits and settings. How it reads source code
has a design of its own, [source-code.md](source-code.md).

Contents: [Goal](#the-goal) · [At a glance](#at-a-glance) · [Principles](#the-principles) · [Parts](#the-parts) · [One question](#one-question-from-start-to-end) · [Steps](#the-steps) ·
[Knowledge](#the-knowledge) · [Skills](#skills) · [Learning](#how-it-learns) · [Collecting](#how-it-collects) · [Data](#the-data) · [API](#the-api) · [Protection](#access-and-protection) ·
[Failures and limits](#failures-limits-and-costs) · [Quality](#how-we-know-that-it-is-good) · [Decisions](#what-was-not-chosen) · [Open points](#open-points)

## The goal

Somebody opens a recording and asks "Why does the front left wheel lock?". The assistant looks for the reason as an engineer does: in the signals, on the
bus, in the trouble codes, in other recordings, in the source code of the control unit, and in what the team already knows. It answers with
possible causes, and each names the steps that show it, so that a person can check it. What people have confirmed helps with the next recording, and so do
the methods that experienced people have written down as skills.

It is **not** a chat about anything, it never changes a recording, and it does not decide what is true. A person does.

## At a glance

You ask why something happened in a recording. Meadas first looks at what is unusual in it. Then the AI looks for the cause, one step at a time, and Meadas calculates each step. At the end, Meadas
checks the answer. What is not proven goes back to the AI. You decide what it really was, and Meadas learns from it for the next question:

![From the question to the answer, and what the AI Assistant reads](pictures/ai-assistant-simple.png)

The main parts, with their files on the server. [One question](#one-question-from-start-to-end) shows it step by step, and [The parts](#the-parts) has all files:

![The parts of the AI Assistant and their files](pictures/ai-assistant-parts.png)

Both are drawn with [draw.io](https://app.diagrams.net): [ai-assistant-simple.drawio](pictures/ai-assistant-simple.drawio) and [ai-assistant-parts.drawio](pictures/ai-assistant-parts.drawio).

Two more pictures: [how the search in the knowledge works](knowledge-hub.md#retrieval-and-scaling), and [the technology of Meadas](agent-platform.md#the-containers).
To change one, open its file there, or in the draw.io desktop app. Then save it, and export it with **File > Export as > PNG** (zoom 200%, border 40) over the picture with the same name.

## The principles

| Principle | Why | Where in the code |
|---|---|---|
| The AI chooses, the server calculates | A model cannot read millions of samples, and is bad at counting. Every number comes from the original samples | `agent/loop.py`, `agent/tools` |
| Each cause names its evidence | An answer that nobody can check is worth nothing in a fault analysis | `agent/report.py` |
| The server checks what it can calculate, the AI decides the rest | A model does not find its own mistakes by reading its answer again. It can correct one that somebody shows to it | `report_check.py`, `query/cause.py` |
| It looks for more than one cause | A model stops at the first cause that fits, and calls something missing that it has never looked for | The rules in `agent/prompts.py` |
| It can only read | None of its steps writes anything. A bookmark, a signal or a case is made when a person clicks | `agent/tools`, the list `EVERY` |
| It learns only from what people have confirmed | It would take its own mistakes for facts, see [How it learns](#how-it-learns) | `kept_analyses.py`, `evidence.py` |
| The tool collects, a person only says yes | Nobody fills in a form after the problem is solved, see [How it collects](#how-it-collects) | `collecting.py` |
| Nothing goes to another server than the endpoint in the settings | Recordings and source code are confidential | `llm/ai.py` |
| It asks only what the recording cannot tell | A person has little time. But nobody can measure what a question means, or that a part was replaced | `asking.py` |
| It needs no other service: no vector database, no queue of its own | A small team runs Meadas on one PC | `passages.py`, `runner.py` |

## The parts

Which of them may use which is checked by `backend/tests/test_borders.py`. How they become separate programs is in [a design of its own](agent-platform.md).

```mermaid
flowchart LR
  subgraph Browser
    panel["AI Assistant panel<br/>AssistantPanel.tsx"]
    dialog["Knowledge<br/>KnowledgeDialog.tsx, EntryForm.tsx"]
  end
  subgraph Server["API processes and assistant containers, with the same code"]
    api["api/v1<br/>analyses, knowledge, skills, kept_analyses, standard"]
    runs["runner.py<br/>threads in the assistant containers"]
    agent["loop.py, told.py, report.py<br/>loop, what the AI is told, report"]
    asking["asking.py<br/>when it may ask back"]
    tools["agent/tools<br/>carries out one step"]
    calc["contrast.py, cause.py, sensor_check.py<br/>what begins first, tests a cause, checks the sensors"]
    check["report_check.py, said.py<br/>what is wrong in an answer"]
    collect["collecting.py<br/>a case with one click, asks back"]
    draft["case_draft.py<br/>writes a case, rules, terms"]
    learn["skill_draft.py<br/>proposes a skill from wrong answers"]
    know["entries.py, hybrid.py, evidence.py, domains.py<br/>entries, search, proof"]
    skill["skills.py, app/skills<br/>how to look for a cause"]
    sort["sorting.py<br/>to which domain an entry belongs"]
    ticket["jira.py, ticket_text.py, access_tokens.py<br/>the tickets of a question"]
    required["requirements.py, requirement_status.py,<br/>requirement.py: what the vehicle has to do"]
    ai["ai.py<br/>the only way to the AI"]
  end
  db[("Database")]
  files[("Samples and<br/>source code")]
  models["Container models<br/>model_service.py: the two search models"]
  copilot["Container copilot, if it is set up<br/>copilot_service.py"]
  github["GitHub Copilot"]
  model["AI endpoint<br/>of the server, or the one a person has chosen"]
  jira["Jira"]
  panel --> api
  dialog --> api
  api -->|"writes the question down"| db
  runs -->|"looks for questions once a second"| db
  runs --> agent
  api -->|"each step of a question with a personal token"| agent
  api -->|"with the token of the person"| ticket --> jira
  agent -->|"first the requirements and the obvious places, then what the AI chooses"| tools --> calc --> files
  tools --> files
  agent --> asking
  agent -->|"the answer, again when something is wrong"| check
  tools --> know --> db
  know -->|"only words, when it is away"| models
  tools --> required
  know --> required
  agent --> skill --> db
  api --> know
  api --> collect --> know
  collect -->|"in the background"| draft
  api --> draft --> ai
  api --> learn --> ai
  learn -->|"wrong answers, their cases and the skills"| know
  api -->|"after an entry was saved"| sort --> ai
  agent --> ai --> model
  ai --> copilot --> github
  agent --> db
```

| Part | What it does |
|---|---|
| `llm/ai.py` | One function, `ask`: instructions, question and a Pydantic form in, a checked form out. `ask_twice` asks again when the answer cannot be read. It speaks the chat completions of OpenAI, counts tokens, holds 8 questions at once in each process, and follows no redirects |
| `llm/copilot.py`, `copilot_service.py` | The sign-in with GitHub, and the program in the container `copilot` that asks GitHub Copilot. For `ai.py`, it is an AI like the others |
| `llm/ai_tokens.py`, `ai_usage.py`, `answers.py` | Whose token is used and for which AI, the tokens of people and teams, how much each has asked, and fields that forgive how models fill in a form |
| `agent/loop.py`, `steps.py` | The loop: takes the choice of the AI, carries it out, and keeps the steps |
| `agent/runs.py` | Starts a question, stops it, goes on with it, and finds the ones of a recording |
| `agent/prompts.py`, `told.py` | The rules for the AI, and what it is told of the recording, the steps and the conversation |
| `agent/forms.py`, `report.py` | What the AI fills in, and how the report is made from it |
| `agent/context.py` | What a question may use: recordings, signals, source code, knowledge |
| `agent/runner.py` | Threads that do one step after the other, also when the browser is closed: in the containers `assistant`, or in each process of the API with `ASSISTANT_CONTAINERS=0` |
| `agent/asking.py` | When the AI can ask the person back, its rules for this, and what it is told of the answer |
| `agent/tools/` | One definition for each step: its name, what the AI is told of it, what it needs, and its function. That returns a text for the AI, and signals, times and sources for people |
| `query/contrast.py` | Compares the time of events with the rest of a recording, for all signals, and says what begins before them |
| `query/cause.py` | Whether a cause and its effect go together, for **Test a cause** |
| `agent/report_check.py` | What is wrong in an answer, whether another try is worth it, and which try was the best |
| `processing/sensor_check.py` | Whether the sensors for the movement of the car fit to each other and to physics, for **Check a sensor** |
| `processing/said.py`, `processing/said_time.py` | Which numbers and names of a text are in no result, and which moment a question means. Both without an AI |
| `services/ai_signals.py` | Finds signals by words, and knows what **Look only in** allows |
| `knowledge/entries.py`, `processing/passages.py` | Entries, passages, and the search by words (BM25). `knowledge/hybrid.py` adds the one by meaning. `fitting` finds the requirements for a question |
| `decoders/requirements.py`, `knowledge/requirement_status.py`, `processing/requirement.py` | [Requirements](#requirements): read the Excel or CSV file, know what each status means, and say whether one is met in the recording |
| `knowledge/skills.py`, `app/skills/*.md` | The skills that come with Meadas and those of a workspace, which of them a question can use, how often they have helped, and their files |
| `services/evidence.py` | Copies the steps that prove a case into it, with the names of their signals |
| `agent/case_draft.py` | Lets the AI write the proposal of a case, rules and terms from a whole conversation |
| `agent/skill_draft.py` | Lists wrong answers whose real cause is known, and lets the AI propose a skill from some of them |
| `agent/collecting.py` | Makes a case with one click, keeps proposed rules and terms, and asks people what the cause was |
| `knowledge/domains.py` | The domains of a workspace, and whether a name that the AI says is one of them |
| `knowledge/sorting.py` | Lets the AI say to which domain entries belong that it has not written itself |
| `services/kept_analyses.py` | What people have said about an answer, and the archive when the recording is deleted |
| `services/open_questions.py` | Causes that people have ruled out, and questions that the knowledge could not answer |
| `services/auto_checks.py` | Searches new recordings for the patterns of solved cases, without an AI |
| `agent/standard.py`, `benchmark_ai.py`, `benchmark_causes.py` | Measure how good the answers are, and how well the steps show the cause |
| `services/jira.py`, `access_tokens.py` | Reads the tickets for a question, with the token of the person who asks |
| `services/ticket_issues.py` | Lets the AI list the separate issues of the tickets, for **Find the issues** |
| `services/ticket_text.py`, `ticket_people.py` | Make the texts of tickets clear: without marks, long logs and repeats, and without the names of people, also Chinese and Japanese ones |
| `services/code_in_answers.py` | Takes the lines of source code out of an answer for who may not see them, and when the code was deleted |
| `services/source_code.py`, `code_links.py`, `code_changes.py` | Source code: search, which variable is which signal, and what has changed between versions |

## One question from start to end

```mermaid
sequenceDiagram
  actor P as Person
  participant A as API
  participant R as runner / loop
  participant T as agent/tools
  participant M as AI endpoint
  P->>A: POST …/ai/analyses with the question
  A->>A: Read its Jira tickets, if it has some, each as a step
  A->>A: Save it as running
  A-->>P: 201, the panel asks every 2 s how far it is
  opt the knowledge has requirements
    R->>T: Which ones fit the question and its tickets?
    T-->>R: Their IDs and texts, saved as the next step. The AI is not asked
  end
  opt the first question of a conversation
    R->>T: What changed at the time of the question, trouble codes, bus health, the sensors
    T-->>R: Each as a step, the sensors only when something is wrong. The AI is not asked
  end
  loop up to 12 steps, 16 with source code, and up to 3 skills
    R->>R: Check access again, claim the question
    R->>M: The same beginning as before, the new step, what changes
    M-->>R: One action with its fields, and notes
    R->>T: Carry it out on the samples
    T-->>R: Text, signals, times, sources
    R->>R: Save the step as E1, E2, …
    opt it asks back
      R->>P: Up to 3 questions, the state is asking
      P->>A: POST …/answers, or nothing for 10 minutes
      A->>R: The step has the answer, and the work goes on
    end
  end
  R->>M: Write the report from these steps
  M-->>R: Summary, causes, advice, offers, what it has assumed, what is open
  R->>R: Check it, and look for what is wrong
  opt something is wrong, up to 2 times
    R->>M: The answer, and what is wrong in it
    M-->>R: Up to 3 more actions, only the first time
    M-->>R: The report again
    R->>R: Check it again
  end
  R->>R: Save the best one as done
  P->>A: This was it
  A->>A: Save the case at once
  A-->>P: Confirmed, with the case and Undo
  A->>M: In the background: write the case from the whole conversation
```

**What the AI gets in each turn.** Everything is sent each time, because the endpoint keeps no conversation. It is in this order, so that the beginning [stays the same](#what-is-sent-and-in-which-order):

1. The rules, with the list of actions and the form of a step. Actions that are not possible for this question are not in it (`_form`): those for source code only when some was chosen, **Compare the files** only with several files, and **Use a skill** only when there is one.
2. What is known from the start (`_about`): format, length and number of signals, the time and the signals that the person looks at, hits of the automatic checks, bookmarks,
   solved cases whose pattern is in this recording, and causes that were ruled out. Then the skills that can be used, each with its title and when to use it.
3. The [tickets](#tickets-of-jira), if the question has some, never shortened.
4. In a conversation: the earlier questions, answers and steps, each up to a fifth of `AI_LIST_CHARS`.
5. The steps so far (`_told`). The first ones can be the [requirements](#requirements) that fit the question, and [the first look](#the-first-look). The text of a skill in use is in its step, and is never shortened. One result can have a fifth of `AI_LIST_CHARS`.
   The newest are complete. When there is no room, older ones are cut to 600 letters.
6. What changes each time (`_now`): signals that are in no step above, the skills in use, its own notes from the last step (what speaks for and against each cause), what is wrong in its answer, and how many steps are left. For the report, its rules and its form come here.

**What comes back** has to fit a Pydantic form. The schema is sent as `response_format` and also in the text, because some servers do not enforce it. An
answer that cannot be read is asked for once more (`ask_twice`). A step that was done before is not done again, and after two of them the report is written. The first time that the AI does one of [the first look](#the-first-look) again does not count (`_repeats`).

**Short names.** Signals are `S1`, `S2`, other recordings `R1`, `R2`, and steps `E1`, `E2`. A model copies these without mistakes, and the names of files are never sent.
The numbers go on in a conversation, so that an answer can rely on `E4` of the answer before.

**What the server checks in the report** (`_checked`): a step that does not exist is no evidence, and a cause without evidence is never more than *low*. A cause in the software
needs lines that the AI has really read. A skill, a ticket or the answer of a person is no evidence. A requirement can be evidence, like the other entries of the knowledge. A proposed rule or term needs a step that shows it, and a title that the knowledge does not have. An offer with a signal, a formula or a time that does not work is left out. A cause whose test does not fit is *low*, and one that fits only partly at most *medium*. It **cannot** check whether a conclusion is right. What it finds wrong goes [back to the AI](#the-answer-is-corrected).

The report may only say that something is not in the recording if a search for it has found nothing.

### Tickets of Jira

The request with the question reads the tickets, at most 3, and saves each as a step, from `E1` on, which is done already. The IDs of requirements in the tickets, and the words of their titles, also count for the search in the [requirements](#requirements). Everything after that is as without a ticket.

| Decision | Why |
|---|---|
| Read once, with the question, and not as a step that the AI chooses | A token that is kept until the sign-out can only be opened by a request of this browser. So the answer still comes when the browser is closed, and the AI cannot open other tickets |
| Each person has an own token, and the server none | Else everybody could read what the account of the server can read |
| Fixed rules make the text clear (`ticket_text.py`), and no AI writes a summary | A summary can lose the one detail that matters, such as a speed or a version, and can be wrong. It would cost one more request, and the person could not see where a sentence comes from |
| Several tickets share the room, and a short one leaves more for the others (`_all_written`) | A question costs the same with one or three. The form reads all of them again when one is added, so **What the AI gets** always shows the real text |
| The AI lists the issues of a ticket when somebody asks for it (`ticket_issues.py`), and a person chooses | Fixed rules cannot tell a list of issues from a list of steps to repeat one. It costs a request and sends the text before the question, so it does not happen by itself |
| The chosen issues are only text in the question | The person sees and can change what is asked, and the assistant needs no other rules. Without them, it collects the issues in its notes, which it gets back in each turn (`_TICKET`, `_WRITE_TICKET`) |
| Linked tickets are offered, and not read | Everybody in the workspace could read them. A person has to decide this |
| It is never shortened in later steps | It says what the problem is, and the first step is the oldest, which would be shortened first |
| It is no evidence (`_NO_PROOF`), and not copied into a case | It has what people think, and often about another drive |
| Names of people are replaced | The AI needs to know that two comments are of the same person, but not who it is |
| Everybody in the workspace can read it | An answer that nobody can check is worth nothing. The form says it before the question is asked, and **Examples** refuses tickets |

### What the benchmark has shown

A small model has answered the four questions of the benchmark that were most often wrong, 12 times without skills and without [the check of the answer](#the-check-of-the-answer-was-taken-out), and 20 times with both:

| | Right | Steps | Tokens for each question |
|---|---|---|---|
| Without skills and the check | 6 of 12 | 12 | 124,000 |
| With the first version of both | 8 of 20 | 14 | 209,000 |

So they did not help with these, and cost 69% more. The wrong answers had reasons that no check can find:

| What was wrong | What was changed |
|---|---|
| The results had only ranges, such as "BrakePressure 39.8 to 47.3". Nobody can see in it that the pressure falls from 52 while the driver presses harder, which shows that the ABS works | [How a value goes](#how-a-value-goes) |
| The skill for sensors said: if only this signal is different, it is the sensor. But one wheel can lock alone, and a light wheel changes its speed much faster than the car | The skill asks what works on this one part at this moment, and whether it also happens when nothing does |
| A warning lamp that ended at the same moment was taken for the cause of the limited power. The limit was also there while the lamp was off | A rule for all questions: a cause has to be there each time when its effect is there |
| "The knowledge has no limit for it" and "there is no signal for the ABS" were taken as something that speaks against a cause | A rule for the report: this belongs into `open` |
| Up to 3 of 12 steps were searches in a knowledge that was empty | After the first one, the search is not possible any more |
| One answer that was too late ended the whole question | It is asked for a second time |

The skill was written for a wheel that locks, so the benchmark now also has the opposite: a wheel whose sensor is broken (`why-wheel-stops`). The changes were made with these questions in mind, so only new questions can show how good they are.

A second run with these four questions and the opposite one, three times each, after these changes:

| | Right | Tokens for each question |
|---|---|---|
| Without the check | 11 of 15 | 187,000 |
| With the check, first 10 answers | 7 of 10, and 2 had no answer | 221,000 |

It has shown two more reasons for wrong answers:

| What was wrong | What was changed |
|---|---|
| The report took longer than 90 s, two times in a row | The report has 270 s |
| "Why is there no pressure in the brakes?" The results had the power of the motor, -33 kW, and the AI still named a hidden fault of the brakes or of the signal first | A rule for the report: what the results show goes before what they cannot show. Three skills say that something else can do the same work, with the electric car as the example. So this question is no proof any more |

A third run, after these two changes, had 12 of 15 right, and each question had an answer.

### The check of the answer was taken out

For some days, there was a step **Check the answer** before the report: the AI named its first answer, the other cause that was most likely, and what had to be different then, and the server searched for the signals that this needed. The third run compared both ways, with the same version of Meadas:

| | With the check | Without the check |
|---|---|---|
| Right | 12 of 15 | 12 of 15 |
| Tokens for each question | 213,000 | 193,000 |
| Time of the whole run | 908 s | 751 s |

It cost 10% more tokens and did not give more right answers. To be sure of a difference between 80% and 90%, each way would need about 200 answers, so 80 million tokens in all. The better answers came from better results, skills and rules, and these have stayed.

Answers from this time still have the step (`check_answer`). It says what the AI has thought, so it is no evidence (`_NO_PROOF`), and is not copied into a case (`evidence.usable`).

### The answer is corrected

The check that was taken out let the AI judge itself. Now the server looks for mistakes that it can calculate, and the AI gets them with its answer (`_next`, `report_check.py`):

| What the server finds | What it means for the answer |
|---|---|
| The first cause does not fit, as its test shows | The worst. The AI gets up to 3 more steps, once |
| The first cause names no step, or was not tested | The same. That it was not tested is said only once, because the recording may not have what the test needs |
| The first cause fits only partly | The same, also only once |
| A number, or a name with an underscore, is in no step | Only the text is written again |
| A number is in a step, but not in one that the cause names | As above, and it counts least |

Each try is kept in `context["drafts"]`, so **Stop**, **Continue** and a restart lose nothing, and each `advance` still asks the AI only once or twice. It ends when nothing is found, after `AI_CORRECTIONS` tries, or when a try is not better than the one before.
The one with the least mistakes counts, not the last one. If the AI cannot be reached during this, the answer before is taken. What is still in no step is shown to people (`unproved`).

Why a cause is tested by the server: what was wrong in the benchmark was mostly not a missing step, but a cause that sounds right. The warning lamp and the limited power are the example: with the question "was it there each time?", the server says **Fits only partly**, and does not have to understand what a lamp is.
In 9 questions about the sample recordings, 13 of the 14 wrong causes that were tried did not fit, and the other one only partly. Of the 7 right ones, 4 fit, and one was there the whole time. The last two fit only partly, because the effect was described too broadly: "not available" can have several reasons. So **Fits only partly** does not say that a cause is wrong, and a test can be limited to a part of the time. Side effects always fit: with the radar broken, the fault of the AEB fits to the fault of the ACC.

Whether this gives more right answers with a real model is [open](#open-points). The former check has shown that a good idea is not enough.

### The first look

Before the first step of the AI, the server does what every engineer does first (`_first_look`): **What changed** from 0.5 s before to 1 s after the time in the question, **Trouble codes** and **Bus health**. They are usual steps with `given`, so the AI can name them as evidence, but they do not count.

| Decision | Why |
|---|---|
| Not left to the AI | Incomplete looking is one of the two most frequent mistakes of such assistants, see [What was researched](#what-was-researched). Its steps are few, and these are nearly always worth it |
| The time is read without an AI | "At 60 s", "from 70 to 80 s", "bei 66,5 s" and "在60秒时" are easy to find. "For 3 s" is no moment. Without a time in the text, a part of up to 30 s that the person looks at counts |
| Only at the beginning of a conversation | A later question has these steps already |
| Left out when it fails or takes more than a minute | Nobody has asked for it, and the AI can still do it |
| The AI can do one of these steps once more without harm | A skill can begin with **Bus health** and **Trouble codes**. These were two repeated steps, so the report was written before the AI had looked at anything else |

### Asking back

A question such as "Why did the ACC stop working?" can mean two different things in one recording. A wrong guess costs all steps, and the answer sounds right although it is about something else. So the AI can ask (`ask_user`, `asking.py`). The question is a usual step whose result a person gives. So it has a number, stays in the list, and the text for the AI [still only grows at its end](#what-is-sent-and-in-which-order).

| Decision | Why |
|---|---|
| After the first look, and before most of the work | The question can then name what is really there: "at 47 s or at 60 s?". Questions about the goal lose nearly all of their value after about 10% of the work [A] |
| Once with up to 3 questions, or one at a time up to 6 when the person has chosen it | More questions help less and less, or make it worse [B], and each one costs time of a person [C] |
| With **Ask me first**, the first turn can only be a question (`must`) | Models hardly ever ask by themselves, and do not notice well what is unclear [D]. Who has chosen it wants to be asked |
| The rules forbid what a step can find out, and "shall I go on?" | These are the questions that make people switch it off |
| It goes on by itself after 10 minutes | People close the browser. An answer that says what it has assumed is better than none the next day. With a personal token, only the browser can go on, so there the time begins when the page shows the question. Else it would be over before the person sees it |
| The server writes what nobody has answered into `assumed`, if the AI has not | A person has to see that the answer relies on a guess |
| No evidence (`_NO_PROOF`), but the numbers in it count as known for [the check of the answer](#the-answer-is-corrected) | A person can be wrong. But a time that they have named is not invented by the AI |
| A time in the answer is the moment for **What changed** (`_moment`) | It is what the person has asked about |
| Never in tests with standard questions | Nobody is there to answer |
| Whether it helps is counted in both directions (`--asks`) | An AI that always asks would find each unclear question, and would be a burden |

Sources: [A] [when a question still helps](https://arxiv.org/html/2605.07937), [B] [how many questions](https://arxiv.org/html/2604.14624), [C] [what a question is worth](https://arxiv.org/abs/2601.06407), [D] [Ambig-SWE](https://arxiv.org/abs/2502.13069v3). Only what a search showed of them was read, and they are about other work than measurements.

### How a value goes

`query/course.py` finds the points where a value turns, and `told` makes a sentence of them. The assistant gets no curves, and this shall stay so:

| Decision | Why |
|---|---|
| 8 points at most, else nothing | It is for one moment, such as a pressure that falls and rises again. A value that swings is for **Frequencies** |
| Only of a time up to 30 s | Over a whole drive it cost many tokens and explained nothing |
| In **What changed** only if the value turns | Both ranges already say whether it rises or falls |
| Not in **What goes with it** | It was tried. The signals there are mostly states or objects of a radar, and the text was longer without saying more |

### The states of a question

```mermaid
stateDiagram-v2
  [*] --> running: asked
  running --> asking: the AI asks back
  asking --> running: answer, Go on without, or 10 minutes
  asking --> stopped: Stop
  running --> done: report is written
  running --> stopped: Stop
  running --> failed: AI cannot be reached, no access any more, limit of the day
  stopped --> running: Continue
  stopped --> asking: Continue, when nobody had answered
  failed --> running: Continue
  done --> [*]
```

A question that is *done* also has an **outcome**: `open` (causes that nobody has checked), `confirmed` (there is a case for it), `wrong` (all causes were ruled out)
or `settled` (nothing to confirm).

### Who does the steps

- **The server**, in containers of its own (`python -m app.agent.runner`), each with up to `AI_BACKGROUND` threads. With `ASSISTANT_CONTAINERS=0`, such as during development, the threads are in the processes of the API. The table `analyses` is the queue, so a restart loses nothing: every second (15 s in the API), `pick_up` looks for
  questions on which nobody works. `busy_until` makes sure that only one process does a step.
- **The browser**, when the person uses a personal token. The token is encrypted with the cookie of the person, so the server cannot open it alone. The same function
  `advance` does the step, called by `POST …/next`.

A step mostly waits for the AI, so these are threads in the API and not workers: a worker would be blocked, and a step can wait for the job of a worker itself.

## The steps

| Where it looks | Steps |
|---|---|
| Measurement | Find signals, Statistics, Changes of states, What changed, **What goes with it**, Search events, **Test a cause**, **Frequencies**, **Check a sensor** |
| Other recordings | Search other recordings, **Usual values** |
| Several files in the window | Compare the files |
| Bus and diagnostics | Bus health, Trouble codes |
| Knowledge | **Search the requirements** (the server, before the first step), Search the knowledge, **Read a solved case**, **Use a skill**, **Check a requirement** |
| Source code | Search the code, Read the code, Check the logic, Where it is set, Origin of the value, Check a rule, Compare the versions |
| The person who asked | **[Ask back](#asking-back)** |

Bold ones came last. They close these gaps:

| The assistant could not | Now |
|---|---|
| Find what it did not think of when something happens several times. **What changed** looks at one moment only | **What goes with it** compares all events with the rest, for all signals |
| Say whether a cause that sounds right was there each time | **Test a cause** counts it, see [The answer is corrected](#the-answer-is-corrected) |
| Say whether a value is normal without a limit in the knowledge | **Usual values** compares it with up to 10 other recordings, [those like this one](#which-other-recordings) first |
| Say whether a wheel has really locked or its sensor is broken | **Check a sensor** compares it with the other sensors, and with what a real wheel can do |
| See that something vibrates | **Frequencies** uses the calculation of **Spectrum** |
| See how a similar case was proved. It only found passages of its text | **Read a solved case** gives the steps and the signals, and says which this recording has |
| Say whether a requirement is met without the source code | **Check a requirement**, see [Requirements](#requirements) |
| Work as an experienced engineer does when nobody has solved such a case yet | **Use a skill** gives a method for this kind of problem, see [Skills](#skills) |

### Which other recordings

**Search other recordings** and **Usual values** look at 10 recordings at most. The newest ones can be of another vehicle, and then a normal value looks like a fault, or a fault looks normal.
Nothing in a file says for sure which vehicle it is from, but people have put the recordings into folders with tags. `folders.alike` gives each folder a place:

| Place | Recordings |
|---|---|
| 0 | Of the same folder |
| 1 | Of folders that have all of its tags |
| 1 more for each tag that is missing | Of folders that have some of them. They can be of another version, so the AI is not told that they are like this one |
| Last | All others |

Within a place, the newest come first. With 3 or more of the first two places, **Usual values** compares a signal only with these. With less, a range says too little, so all count, and the result says how many are of the first two.
The AI gets the words "same folder" or "same tags", but not the names, which can say who a customer is.

### What goes with it

For each signal it looks for the simple condition that is true most of the time during the events, and rarely else: a state, or a range with one or two limits.

1. Take 2,000 moments during the events and 4,000 outside. Between two samples, the last value counts.
2. The score is the share inside minus the share outside. Below 0.5, the signal is left out.
3. Put the same events at up to 40 other places of the recording. A signal that is as different at more than 10% of them drifts or changes all the time, so it is left out.
4. For each event, compare when each signal begins with when the event begins, and put the signal into one of four lists:

| List | When | Its order |
|---|---|---|
| **Before it** | At 90% of the events or more, it begins earlier by more than 100 ms and by more than one cycle of the message of the event | What is there most seldom without the events. The time just before an event does not count, because there the cause has begun already |
| **At the same time** | It begins closer to it. The bus sends one after the other, so nobody can tell which was first | The score of 2 |
| The rest | It begins later, in another order each time, or is weaker | The score of 2 |
| **Numbered signals** | Objects of a radar and the like. Many of them are different at any moment by chance | The score of 2 |

Why not simply by time: a message of the cause can arrive after the one of its effect. A list that is only sorted by time then has the true cause far down, see [the measurement](ai-assistant-research.md#the-order-of-the-causes).
Of one or two events, a range with two limits nearly always fits to something, so it is at the end. A value that is far outside of its usual range at the event is never left out as chance.

Noise at a limit would cut one braking into many events, so events that are less than 0.2 s apart count as one. The result says that it is no proof.

**Test a cause** uses the same order. When the cause that was tested fits, but another signal that fits as well begins clearly before it, the result names it: the tested one can be another effect of it. The check of the report
asks the AI again when its first cause begins after the effect, or when something else that fits begins clearly before the effect and the cause does not.

### Check a sensor

A recording cannot say "this sensor is broken", but physics and the other sensors can. `sensor_check.check` gets the signals that the vehicle view has found for the movement of the car, in SI units:

| Sensor | Is compared with | Impossible |
|---|---|---|
| A wheel | The middle one of the other wheels | A change of more than 50 g. A fall of more than 10 g while the brake was released for 0.5 s or more |
| Speed of the car | The middle one of the wheels | – |
| Acceleration ahead | The change of the speed | – |
| Yaw rate, acceleration to the side, steering | Each other, by way of the speed | – |

- More than 10 g alone is not impossible: a light wheel on ice can stop that fast when the brake is pressed hard. So the brake decides, and without a signal for it only 50 g counts.
- With three sensors, the one that stands alone is wrong. With two, the result says that one of them is, and not which one.
- When a whole signal has the other sign or another size, this is said, and no single times: it is a wrong factor and not a broken sensor.
- What is different but possible is told as such, with what else to look at. A wheel that really locks is the example, see [above](#what-the-benchmark-has-shown).
- The server does this step before the AI. When everything fits, it is left out, so that it takes no room.

### What is sent, and in which order

An endpoint can keep the beginning of a text and only read what is new, but only up to the first letter that differs. So everything that stays comes first:

1. The rules and the form of a step. They are the same for all steps, also when the report is written.
2. The question, the recording, the signals in the graph when it was asked, the skills there are, the tickets and the conversation before.
3. The steps, each once and in their order. The text of a skill is in its step.
4. What changes each time: the notes, how many steps are left, and for the report its form.

When the steps are longer than `AI_LIST_CHARS`, the oldest are shortened to 75% of the room at once and not a little with each step, so this seldom changes the beginning. `test_an_endpoint_only_has_to_read_what_is_new` checks it.
It was measured with two questions and a stand-in AI: 88% of the letters are the same as before, and it was 65%.

### To add a step

1. Write a function in the file of `agent/tools` that it belongs to. It gets the `Context` and returns a `Result`: a text that is short and complete, and the signals, times and sources for people.
2. Respect `ctx.may_see` (**Look only in**), and send no samples, no frames, no names of files or users.
3. Write its `Tool` below it: the name, which never changes, the title for people, `tells` (which fields it uses, and when it helps) and `needs`. Then give it a place in `EVERY` in `agent/tools/__init__.py`. A step with source code also has to be in `STEPS` of `services/code_in_answers.py`.
4. Test it without an AI in `tests/`, and with one in `benchmark_ai.py`.
5. Add it to the table in `README.md` and to **What the assistant can do** in the manual.

## The knowledge

A workspace has documents, cases, rules, terms and [skills](#skills). All of them become passages of up to 1,200 letters with an index of their words, so one search finds all of them. [How the search works](knowledge-hub.md#retrieval-and-scaling) has a picture of it.
A case also has two parts that are more than text:

| Part of a case | What it is for |
|---|---|
| **Pattern**: a search for events | The automatic checks look for it in every new recording, without an AI. The assistant is told of a hit from the start |
| **Evidence**: steps, signals, places in the source code | The assistant does the same steps in another recording. The search finds the case by its signals |

**Evidence** (`knowledge.evidence`) is a copy and not a link, because the conversation is deleted with its recording or by a person:

```json
{
  "steps": [{"id": "E4", "title": "Search events", "detail": "WheelSpeedFL < 10 and WheelSpeedFR > 12",
             "text": "True 2 times, 0.26 s in total. …", "signals": ["WheelSpeedFL", "WheelSpeedFR"]}],
  "signals": [{"name": "WheelSpeedFL", "unit": "km/h", "group": "WheelSpeeds", "source": "…", "origin": "…"}],
  "places": [{"path": "Brake/Abs.c", "line": 120, "function": "Abs_Run"}],
  "code": [{"project": "Brake", "version": "2.4"}]
}
```

`S1` becomes the name of the signal, because it is another signal in the next conversation. The IDs of signals are not kept, as they are only valid in one recording:
`auto_checks.find_signal` finds the signal again by name, message and source. Lines of source code are never kept, because more people can read a case than the code.
Older cases have no evidence. Then `evidence.of_case` takes the steps of the linked answer, as long as it exists.

### Requirements

An Excel or CSV file with requirements is a document with one passage for each of them. Its ID is the heading of the passage, so `knowledge.search` finds an exact ID before all words. That matters because IDs are what tickets, comments in the code and people use.

**Check a requirement** splits the work, so that each side does what it is good at:

| Who | What |
|---|---|
| The AI | Reads the text, finds the signals, and writes two formulas: when it applies, and what must be true then |
| The server | Takes the text from the knowledge by its ID, calculates both formulas on all samples, and decides the result |
| A person | Sees the text next to the formulas, and says whether they mean the same |

It has its own rule in `processing/requirement.py` and does not use the comparison of **Check a rule**. That one looks in both directions and forgives each difference that is shorter than a delay, because the bus tells of a decision of the software later. A requirement such as “never below 11 V” is broken by a short moment too.
So the time that is allowed only counts from the beginning of a situation. In `vehicle.blf`, a front wheel locks for 0.09 s: with the comparison, this was “met”.

**What the AI gets of many requirements.** Never the file, only the best passages of a search. Its status decides in the search and not in the prompt, because a rejected requirement that is left out by the AI has still taken the place of a good one. A draft only counts half and is not left out: during development, most requirements are drafts, and an unknown word for a status changes nothing.

**Always searched, not only when the AI thinks of it.** The AI was told to look for the requirement of a function before it calls something a fault. Whether it did, depended on the model and on the words of the question, and it cost one of 12 steps. So the server searches before the first step (`_requirements_step` in `agent.py`), and shows it as a step, because people have to see
what the AI has read. The AI decides what matters: words alone cannot. A wrong passage is worse than none, because it is read with every step. So only those come that fit at least half as well as the best one, and one word that is in most of the requirements finds nothing. It does not count as a search in the knowledge for the open questions: nobody has missed something there.

**The meaning of a status is never guessed.** Each project has other names for it. The AI could propose what "30" means, but a wrong guess hides a valid requirement, and nobody notices what is missing. So unknown words count, the file says so, and a person decides once for the workspace (`knowledge/requirement_status.py`). When this person says that "Not agreed" counts, the AI is told so, because it reads the words too.
A search with the ID finds a rejected one too, with a remark. Otherwise the AI would say that it does not exist, although the ticket names it.

**Chinese and Japanese.** Pairs of letters as words need no dictionary and no other library, and work for both. They also find some wrong texts, which share a pair by chance, but these are ranked lower. The index has the single letters too, only for a search with one letter.

There are four results, not two. “Not tested” and “cannot be checked” are what an engineer has to know most, because they look like “met” in a simple list.

### Domains

Meadas is not only for driver assistance. When several teams use one workspace, words such as "sensor", "fault" or "voltage" are in the entries of all of them, and the search by words
gives an engineer of the brakes the cases of the battery. So each entry has one **domain** (`knowledge.domain`), from a short list that the workspace can change (`workspaces.domains`).

| Rule | Why |
|---|---|
| Nobody has to choose it | A field that must be filled in stops people, or gets the first name of the list |
| Not clear is **General**, and the tool does not ask | A wrong domain costs little, because it only changes the order |
| It never hides anything | The problem is often in another domain than its cause: a low battery voltage makes a radar report a fault |
| One level, one domain for each entry | With several levels nobody knows where something belongs. Vehicle, project and release are tags, because they **do** decide what is true |
| A case belongs to the domain in which the problem is **noticed** | There, somebody looks for it the next time |

**Who says it.** Whoever writes the entry knows best what it is about:

| Entry | Who says the domain | Questions to the AI |
|---|---|---|
| Case with one click | The report (`result.domain`), then the text that the AI writes afterwards | None of its own |
| Proposed rule or term | The report or the proposal, for each one | None of its own |
| Typed in the form with **Automatic** | `sorting.sort_new`, a background task of the request | 1 small one |
| Documents | `sorting.sort_read`, when a worker has read them. Not for people with a personal token, which a worker cannot open | 1 for up to 40 |
| Without a domain, or of one that was removed | **Sort with AI**: the AI proposes, a person looks at the list and saves it once | 1 for up to 40 |

The AI is told the list and that trouble codes and signals help (P powertrain, C chassis, B body, U network). A name that is not in the list becomes **General**. The AI never
changes a domain that a person has chosen, also not while it is still writing a case. A new domain does not change `updated_at`, because the text is the same, and the list would get another order.

**What it does in the search** (`knowledge.search`). The assistant says with `search_knowledge` in which domain it looks, first the one of the problem. The points of each passage are multiplied:

| Entry is in | Counts |
|---|---|
| This domain | 1 |
| **General**, or no domain yet | 0.75 |
| Another domain | 0.5 |

A passage of another domain that fits much better still wins. And when no other domain is among the 6 passages, the last place goes to the best one of them, if it is one of the 30 best of
all. Patterns of solved cases do not know domains: a pattern fits or it does not. People can also search in one domain only.

## Skills

The first version of the assistant knew **what** it can do (the steps) and **what was** (cases). It did not know **how** to go about a kind of problem: a small model asks for the
statistics of three signals and guesses. A skill is this method, written by somebody who knows it: when it fits, what it needs, the steps, how to decide, and what to watch out for.

| Kind | Where | Who changes it |
|---|---|---|
| Comes with Meadas, 12 for recordings and 5 for source code | `backend/app/skills/*.md`, one file each | A pull request. The same in every workspace |
| Of a workspace | `knowledge` with the kind `skill` | Everybody who can edit the workspace |

**The AI reads them in two parts.** In each turn it sees the title and *when to use it* of every skill, and gets the whole text only with `use_skill`. All texts together would be about as long as
everything else that it is told, and most of them do not fit to the question. It is the same idea as in the [Agent Skills](https://agentskills.io) format, whose files can be imported.

| Rule | Why |
|---|---|
| A skill costs no step | Else the AI would save the step and work without a method |
| Its text stays complete in every turn, all others are shortened first | A method of which only the beginning is left leads somewhere wrong |
| At most 3 in a question, and together half of `AI_LIST_CHARS` | The results need the rest |
| It is never evidence, and the server takes it out of the evidence of a cause | It shows nothing about this recording |
| The search of the assistant does not find skills | It would get pieces of a method, and take them for facts. People do find them |
| Only the names of real steps are explained to the AI (`skills.whole`) | A method that says **Search events** means the action `find_events`. A test checks the names in all skills of Meadas |
| The question says which skills it has used, by their ID | So the overview of a skill can count answers, and in how many the cause was named |

**Which skills a question has** (`skills.for_question`): own ones that are no draft, not outdated, and whose tags fit. Then those of Meadas, except the ones that the workspace has switched off
or that an own version replaces. Those for source code only when there is some. When a person has chosen a skill, also a draft, the question begins with it: the server
writes this step itself (`chosen`), without asking the AI, and offers no other one, so that somebody who tries a skill sees what this one does. Somebody who can only open the recording, but not the workspace, has the skills of Meadas.

**The skills of Meadas are tried without an AI:** their steps were done by hand (`agent/tools`) on the sample recordings, where the cause is known. This shows whether a method can find it, but not whether an AI follows it. What it has shown:

| Method | Result |
|---|---|
| **Test a cause** with the pressure of the brake, when one wheel is different | There at 2 of 2 times when the wheel really locks, and at 0 of 5 when its sensor is broken |
| "Jump" as the sign of a broken sensor | Wrong for lists of objects: in a healthy drive, the distance in one place jumps 36 times, each time with another ID |
| The change of the distance against the relative speed | Fits in straight driving. In turns it differs without any fault, so the skill leaves them out |
| "Invalid" in **Bus health** | 328 findings in a healthy drive, such as the time to a collision while nothing comes closer |
| `cycle_time(S1)` and `true_for(delta(S1) == 0)` | Find each lost message, and a value that stands still, in a recording made for this |

**How a skill gets into use:**

```mermaid
flowchart LR
  n["New skill"] --> d
  i["Import files"] --> d
  b["A skill of Meadas<br/>Make an own version"] --> d
  w["Wrong answers with their real cause<br/>the AI proposes, a person corrects"] --> d
  d["Draft<br/>only when a person chooses it"] -->|"Try it in this recording"| q["Answer, its steps"]
  q -->|"correct it"| d
  d -->|"Use it for everybody"| o["In use<br/>the assistant chooses it"]
  o -->|"Back to draft"| d
  o -->|"Outdated"| x["Not used any more"]
```

A draft costs one click more than a rule, on purpose: a rule is one sentence, but a method changes how every question of its kind is answered.

**From wrong answers** (`agent/skill_draft.py`). In [a study](ai-assistant-research.md#assistants-that-look-for-causes), rules that came from checking wrong answers helped more than those that people wrote by hand. An answer is in the list when it is confirmed, has a case,
and did not name the cause or had a cause that was ruled out. The AI gets the conversation, the reasons and the case, and first has to say what the assistant missed. This sentence is shown above the form, because it shows a person at once whether the AI has understood it.
The danger is a skill that only says the cause of last time. So the AI is told to write a method and not the solution, a person has to read it, and the manual says what to look for. The skill keeps the IDs of its answers, so the list shows what was used already.

**Files** have a head with `name`, `title`, `area`, `description` and `tags`, and the parts as headings. `skills.py` reads this small part of YAML itself. Nothing else of a file is used: no
scripts, no other files, no names of tools.

## How it learns

```mermaid
flowchart TB
  q["Question about a recording"] --> a["Answer with steps E1, E2, …"]
  a -->|"This was not it"| w["Ruled out, with the reason<br/>only for this recording"]
  w --> q
  a -->|"This was it, or a few words"| c["Case, not checked<br/>the AI writes its text afterwards"]
  a -.->|"nobody has said it after 12 hours"| b["What was it?<br/>Meadas asks who has asked"]
  b -->|"one click"| c
  a -->|"proposes up to 3 rules and terms"| l["For the next time"]
  c -->|"used at once"| k["Knowledge<br/>case with evidence and pattern, rules, terms"]
  l -->|"Keep"| k
  k -->|"Search the knowledge, Read a solved case"| n["Next question"]
  k -->|"pattern is found in a new recording"| p["1 known problem<br/>told to people and to the assistant"]
  p --> n
  a -.->|"never by itself"| n
```

| What is saved | Where | Used for other questions |
|---|---|---|
| Texts, evidence and pattern of a case, rules, terms, documents | `knowledge`, `knowledge_parts`, `knowledge_words` | Yes, except what is outdated |
| Questions, steps with results, signals, answers, ruled-out causes | `analyses` | No, only in the same conversation. Ruled-out causes for the same recording |
| The same, when the recording is deleted | `kept_analyses` (**Archive**) | No |

**Why conversations are not used directly.** It would be easy to search them too, but nobody has checked them. [A study of memory in LLM agents](https://arxiv.org/abs/2505.16067)
describes that agents repeat what is in their memory, also the mistakes, and that it helps to choose what is added. So a person stands between a conversation and the knowledge.

**Three kinds of trust.** What the assistant is told depends on what a person has really done:

| Entry | What a person has done | What the AI is told |
|---|---|---|
| Written or corrected in the form, or **The text is right** | Has read the text | Nothing more |
| Case with one click (`details.unread`) | Has said what the cause was | "People have confirmed the cause. An AI has written the texts, nobody has read them." |
| Rule or term with **Keep** | Has read its 1 to 4 sentences | Nothing more |

## How it collects

People are busy. They ask, read the answer, repair the car and go on. They do not open a form, and often they only know the cause days later. So the tool does the
work, and asks for the one thing that only a person knows: **what it really was**.

| What a normal user does | What the tool makes of it | Clicks |
|---|---|---|
| Reads the answer and knows that a cause is right | **This was it**: a whole case with evidence and pattern | 1 |
| Knows that it was something else | A few words in **It was something else**. All proposed causes become "what it was not" | A few words |
| Says it in the conversation: "it was the tire" | The report notes it in `said`, and the field is filled in | 1 |
| Closes the window and forgets it | **What was it?** above the list of files, on another day | 1 |
| Learns a limit or what a name means | The report proposes it in `learned`. **Keep** or **No** | 1 |
| Never looks at old proposals | The overview collects them for whoever takes care of the knowledge | 1 each |
| Does nothing at all | Nothing is learned. The answers stay in the archive | 0 |

**A case with one click** (`collecting.case_of`) is made without the AI, so it works at once and always:

1. Symptom: the first question of the conversation, and the last one if it says something by itself. Cause: that of the answer, and what the person has said.
2. Proof: the steps that the cause names. What the knowledge says about other vehicles is left out.
3. What it was not: what people have ruled out, or all causes when it was something else.
4. Fix: the proposals of the AI, with the words "not confirmed".
5. Pattern: the first search for events that is evidence and was found, but not with a computed signal, which other recordings do not have. The 100 newest recordings are searched for it at once.

**Then the AI writes it** (`collecting.complete`, a background task of the request). It reads the whole conversation as **Write it with AI** does. Before it saves, it locks the row and
compares `updated_at`: what a person has changed, or a case that was deleted meanwhile, is not touched. When the AI is busy, it tries again up to 5 times. When it fails, or when the
server stops, the simple case stays. The case is *not checked* in both.

**Asking back** (`collecting.ask_back`) follows rules so that it does not disturb:

- only who has asked, only for answers with causes about which nobody has said anything, and only in workspaces that the person can edit,
- from 12 hours to 90 days after the answer, also when the recording was deleted meanwhile. The archive has everything that is needed,
- one question at a time, the newest first. Then the browser is quiet for 12 hours,
- **Not known yet** asks again in 7 days (`context.later` of the whole conversation), **There is nothing to say** never again.

**Proposals in the report** cost no question to the AI: they are two more fields of the form that it fills in anyway. They are not made in tests with standard questions.

**When somebody wants more**, **Write it with AI** in the form (`case_draft.write`) sends the whole conversation once, with

- the results of all steps, up to half of `AI_LIST_CHARS`, and the questions and answers, up to a quarter,
- causes that people have ruled out with their reasons,
- what the person has already typed. The AI is told that it counts more than the conversation,
- up to 6 entries of the knowledge about it, so that it does not propose them again.

It gets back all texts, the steps that prove the case, and up to 5 rules and terms. The server removes `S1` and `E4` from the texts, replaces names of recordings, and drops steps
that do not exist. **In the form, it saves nothing**: the proposal has an **Undo**, and rules and terms have to be ticked one by one.

**Similar in the knowledge** (`knowledge.similar`) shows rules and terms that say nearly the same as a new one, or the opposite. A proposal is only left out by itself when its title is there already.
Two that contradict each other would both be told to the AI, and nobody would notice. A person sees both texts and decides, because the server cannot know which one is right.

It is the number of common words divided by the square root of the product of both numbers of words, with the word forms of the search. From 0.4 on, an entry is shown. This was measured with invented rules and terms, 25 that repeat or
contradict one of 20 entries, and 22 about something else. The limit was chosen with the first set, and checked with the second:

| | Repeated or contradicted, found | Something else, shown by mistake |
|---|---|---|
| First set | 12 of 15 | 1 of 12 |
| Second set | 9 of 10 | 2 of 10 |

Weights for rare words were not better, and would make the limit depend on how much a workspace has. What is missed says the same in other words, such as "under 6.5 V, the supply is too low" and "below 7 V at the battery".

## The data

```mermaid
erDiagram
  WORKSPACES ||--o{ KNOWLEDGE : has
  WORKSPACES ||--o{ MEASUREMENTS : has
  WORKSPACES ||--o{ KEPT_ANALYSES : has
  WORKSPACES ||--o{ CODE_VERSIONS : has
  MEASUREMENTS ||--o{ ANALYSES : "is asked about"
  KNOWLEDGE ||--o{ KNOWLEDGE_PARTS : "is cut into"
  KNOWLEDGE ||--o{ KNOWLEDGE_WORDS : "is found by"
  WORKSPACES ||--o{ STATUS_RULES : has
  KNOWLEDGE ||--o{ CASE_SIGHTINGS : "pattern was found in"
  KNOWLEDGE |o--o{ ANALYSES : confirms
  KNOWLEDGE |o--o{ KEPT_ANALYSES : confirms
  STANDARD_TESTS ||--o{ ANALYSES : asks
  KNOWLEDGE {
    string kind "document, case, rule, term, skill"
    json details "the texts, by field, and unread. Of a skill: area, draft, replaces"
    json pattern "search for events"
    json evidence "steps, signals, places"
    json tags
    string domain "null: not sorted yet"
    bool outdated
  }
  WORKSPACES {
    json domains "null: the usual list"
    json skills_off "names of skills of Meadas that are not used here"
  }
  ANALYSES {
    text question
    json context "settings, conversation, files, code, later"
    json signals "S1 is this signal"
    json steps
    json result "summary, causes, advice, offers, domain, learned, said"
    json ruled_out
    string outcome
    string case_id
  }
```

- `analyses` is deleted with its recording. Before that, `kept_analyses.keep` writes the finished answers into the archive, with names instead of IDs of signals.
- A conversation has no table. Each answer has the ID of the first question in `context.thread`, so it survives when that one is deleted.
- Steps are JSON in one row and not a table: they are always read together, and only one process changes them at a time.
- `status_rules`: what people have said about the status of requirements, for each workspace and each kind of table. The status itself is in `knowledge_parts.state`, and the columns that can be the status in `fields`.
- `access_tokens`: the own tokens for Jira and repositories, encrypted.
- `workspaces.skills_off`: the skills that a workspace has switched off. An own skill needs no table: it has the rights, tags, domains and the search of the knowledge. Which skills an answer has used is in the sources of its steps, also in the archive.
- `knowledge.domain` and `workspaces.domains`. The name is in the entry, and not an ID: the list is short, and a new name changes all its entries at once.
- `knowledge.evidence`: the steps that have proved a case. Collecting needs no table and no column of its own: a proposal and what was said to it (`answer`: *kept*, *no* or nothing yet) are in the answer that has made it.

## The API

All below `/api/v1`, with a login. Knowledge, archive and standard questions name their workspace in the query (`?workspace=…`). **Members** may use the AI, visitors only read.

| Call | What it does | Who |
|---|---|---|
| `GET`, `POST /measurements/{id}/ai/analyses` | Questions of a recording, ask one | Read: the workspace. Ask: members |
| `GET …/analyses/{id}` | One answer with its steps | The workspace |
| `POST …/analyses/{id}/next` | The next step, when the browser does them | Who asked |
| `POST …/analyses/{id}/answers` | Answer what the assistant has asked back, or let it go on without | Who asked |
| `POST …/analyses/{id}/stop`, `…/continue` | Stop, go on | Who asked |
| `PUT …/analyses/{id}/causes/{number}` | Rule out a cause, or take it back | Who can edit |
| `PUT …/analyses/{id}/settled` | No case needed | Who can edit |
| `GET`, `POST /knowledge` | Entries, write one. `evidence` are the chosen steps | Read: the workspace. Write: who can edit |
| `GET /knowledge/search`, `/knowledge/overview` | Search, also in one domain, overview with **What is saved** | The workspace |
| `GET /knowledge/summary` | Tags and domains with the number of entries, and how many have none | The workspace |
| `PUT /knowledge/domains` | Another list of domains. Each with its name until now, so that its entries go with it | Who can edit |
| `POST /knowledge/domains/propose` | What the AI would choose for up to 40 entries. Saves nothing | Who can edit, and is a member |
| `POST /knowledge/answers/{id}/confirm` | A case with one click: the number of the cause, or a few words | Who can edit |
| `PUT /knowledge/answers/{id}/lessons/{number}` | Keep a proposed rule or term, or not | Who can edit |
| `GET /knowledge/ask-back` | The answer to ask about next, or nothing. In all workspaces | Everybody, for their own answers |
| `POST /knowledge/answers/{id}/later` | Not known yet, or nothing to say | Who can edit |
| `POST /knowledge/similar` | Rules and terms that say nearly the same as a new one, up to 3 | The workspace |
| `POST /knowledge/marks` | Tags, domain, outdated, and **The text is right** (`read`) of many entries | Who can edit |
| `GET /knowledge/answers/{id}/steps` | Steps of a conversation, to choose what proves a case, and searches for its pattern | Who can edit |
| `POST /knowledge/answers/{id}/draft` | Proposal of the AI. Saves nothing | Who can edit, and is a member |
| `GET`, `PUT /knowledge/{id}/status` | Which column of a file with requirements is the status, and what its values mean | Read: the workspace. Change: who can edit |
| `GET /skills` | All skills with their state and how often they were used, the names of the steps, and the limits | The workspace |
| `PUT /skills/{name}` | Switch one of Meadas on or off | Who can edit |
| `GET /skills/{id}/file` | A skill as a file | The workspace |
| `POST /knowledge/skills` | Import a file as a draft. Writing, changing and deleting are those of `/knowledge`, and `marks` has `draft` | Who can edit |
| `GET /jira` | Whether people can ask about tickets | Members |
| `GET`, `PUT` and `DELETE /tokens` | The own tokens for Jira, GitHub and Bitbucket. No answer has a token in it | Everybody, for themselves |
| `POST /jira/tickets` | The texts of up to 3 tickets that the AI would get, before the question is asked | Members, with the own token |
| `POST /jira/issues` | The issues in these tickets. Their text goes to the AI for it | Members, with the own token |
| `/kept-analyses` | The archive | Read: the workspace |
| `/ai/standard` | Standard questions and tests | Read: the workspace. Change: who can edit. Test: also a member |

## Access and protection

| Danger | What is done |
|---|---|
| Data goes to somebody else | Only to the AIs in the settings, `AI_BASE_URL` and `AI_PROVIDERS`. Without them, there is no AI. People choose one of them, and cannot enter an address. No redirects. Samples, frames, names of files and users are not sent |
| Somebody reads through the AI what they may not open | The access is checked before **each** step with the rights of the person who asked. Knowledge and other recordings are only those of the workspace |
| Instructions in a document, a comment or a bookmark | The AI is told that they are data. More important: it can only choose from the steps, and none of them writes, sends or opens another address |
| Instructions in a skill | A skill is meant to be followed, so it can lead every question of a workspace to a wrong answer. Only who can edit writes one, an imported one is always a draft, and the steps of an answer show which skill was used, with its text. It cannot do more than any other text: no new steps, no other limits, no evidence |
| The AI invents something | Every step, signal, formula, time and line is checked. What does not exist is left out |
| A formula as an attack | `processing/formula.py` takes only the operators and functions of its list. Nothing is given to `eval` |
| Source code | `AI_SOURCE_CODE` is `off` at first. Only who can edit sees it. Lines are taken out of the steps for all others, and are never in a case |
| A ticket of Jira | Only with the token of the person, only from the servers in `JIRA_URL`, and only by its key. Comments for some people are left out. What is in it is data, as a document |
| Tokens for Jira and repositories | Until the sign-out like the own token below. For all browsers only with `TOKEN_KEY`, the agreement of the person and a token that can only read, or for Jira Data Center that its owner knows that it can write, see “Tokens of people” in the README |
| Tokens for the AI | `ai_tokens.token_of` says which one a question uses: the **personal** one, or what the manager of the team has chosen, the **team token** or the **Meadas token**. A personal one is encrypted with the cookie of the person, and deleted when they sign out. The one of a team is encrypted with a key from `TOKEN_KEY`. Each is only sent to the AI for which it was entered, and never replaced by another one when it fails |
| Who pays | `llm` knows nothing of teams and bills. It asks `ai.payer`, which `services/ai_payer.py` sets: before a question for the price and the limits, and after it, when the cost is counted |
| GitHub Copilot | Its program is made for agents with a shell, and is not ours. So it is in a container of its own without data, gets no tools, and each question starts a new one, which takes about 10 ms. People sign in with GitHub in the browser, not with a code that they type: GitHub only takes 50 such codes an hour for one app |
| Costs | `AI_DAY_TOKENS` for each person. The administration sees numbers, but not the questions |
| A wrong text gets into the knowledge with one click | The case is marked as *not checked* for people and for the AI, and the overview lists it. Its steps are copies of real results. **Undo** and the bin take it out, and the answer is open again |
| Names of people | Not sent, and not in proposals. But a text that somebody has typed can have names in it, and the server does not find them |

What a person should know: the texts of bookmarks, documents and comments in a DBC file **are** sent when they fit. The rule that the AI writes no lines of source code
into the proposal of a case is an instruction to the model, and the server does not check it. So the form says: please read it.

## Failures, limits and costs

| What happens | What the assistant does |
|---|---|
| The AI cannot be reached or refuses | The question is *failed* with the reason. **Continue** goes on after the last step |
| Too many questions at once | It waits, and tries the step again |
| The answer cannot be read | Asks once more and says which field was wrong, then *failed*. What is only nearly right counts: one value instead of a list, a real line break in a text, words around the JSON, or a second object after the first one |
| Samples are not converted yet | The step waits for up to 10 minutes, and says so if it takes longer |
| The server stops during a step | Another process does it again. After 3 times the question is *failed* |
| The AI cannot write a case after the click | The case stays with the texts of the answer, and is *not checked* |
| The AI cannot say a domain | It tries again up to 5 times while it is busy. Then the entry has none, is found as before, and waits for **Sort with AI** |
| The person loses the access, or the recording is deleted | It ends, and nothing more is sent |

| Limit | Value | Why |
|---|---|---|
| Steps of a question | 12, with source code 16. Tickets, the first look, the first search in the requirements and skills do not count | Time and costs. Code needs some more to follow it |
| Corrections of an answer | `AI_CORRECTIONS`, 2 if not set, with 3 more steps once | Each costs one more report. After two, what is left is mostly something that the recording does not have |
| Requirements that a question gets at once | 5 by words, 10 by their IDs | They are sent with each step, so only the best ones. The AI can search for others |
| One result | `AI_LIST_CHARS` / 5 | One long result would push out all others |
| Skills of a question | 3, together `AI_LIST_CHARS` / 2 | The AI reads them again in each turn |
| Own skills of a workspace | 50 with 6,000 letters, 400 of them for when to use it | The titles of all of them are in each question. A long method is followed badly |
| Evidence of a case | 12 steps with 2,000 letters, 20 signals, 10 places | It has to fit into one result |
| Domains | 20 of 40 characters, 40 entries in one question with 600 letters each | A short list is easy to choose from, also for the AI |
| Report | 270 s for each of two tries, 600 s in nginx | It is the longest answer. With 90 s, 2 of 10 questions of a real server had no answer: a second try with the same time was too late again. nginx only counts with a personal token and for the standard questions, where the browser asks for each step |
| Proposal | One question to the AI, 600 s in nginx | Two tries with `AI_TIMEOUT`, 90 s if not set |
| Rules and terms of one answer | 3 | More would not be read |
| Proposals in the overview | 10 at once, from the 300 newest answers and 300 of the archive | It has to open quickly |
| Recordings that are searched after one click | The 100 newest | A click must not keep the workers busy for hours |
| Knowledge of a workspace | 5,000 entries, 150 million letters | Measured with 1,000 documents |

A question about a cause needs about 200,000 tokens, and a proposal, or a case with one click, one more question to the AI with up to three quarters of `AI_LIST_CHARS`.

## How we know that it is good

| How | What it shows | Needs an AI |
|---|---|---|
| `backend/tests` with a stand-in AI | Each step, the checks, access, and what is sent | No |
| `python -m app.benchmark_ai` | Right answers to questions about the sample recordings, also with `--without-code`, `--without-skills`, `--without-first-look` and `--without-corrections` | Yes |
| `python -m app.benchmark_causes` | Whether the steps show the true cause of made faults at the top of their lists, also of [hard ones](../../README.md#measure-the-evidence-without-an-ai). Runs for each change | No |
| The same with `--made 60`, or `--hard 60` | The same for recordings with a made fault (`benchmark_faults.py`). Its cause is known for sure, and another part has a problem at the same moment. `--compare` says whether the difference between two runs can be luck | Yes |
| **Standard questions** in the tool | The same with the recordings and confirmed answers of the team | Yes |
| **Overview**: how many answers were confirmed, and in how many the cause was named | How good it is in daily work | No |

In a test, the assistant does not get what would tell the answer: cases from the same recording, its bookmarks, and causes that were ruled out.

## The browser

| File | What it shows |
|---|---|
| `AssistantPanel.tsx`, `Step.tsx` | Questions, the answer, its steps, **For the next time** |
| `sources.ts`, `Evidence.tsx` | Where a step has something from (this recording, knowledge, other recordings, source code) with its color, and the label of the likelihood |
| `causes.ts` | What the test of a cause means, and the text about numbers that are in no step |
| `report.ts`, `reportLook.ts` | The report, one file without scripts. It has its own copy of the styles and of the light colors, which a test compares. |
| `TicketChoice.tsx`, `TicketIssues.tsx`, `TicketBadge.tsx`, `ticket.ts` | The tickets of a question, **Find the issues**, and the badge with the number of a ticket |
| `Requirements.tsx`, `RequirementStatus.tsx`, `requirements.ts` | Which requirements are met, and what the status in a file means |
| `Collect.tsx`, `asking.ts` | **This was it** and its **Undo**, **It was something else**, **Keep** and **No**, and the card **What was it?** |
| `EntryForm.tsx` | The form of a case, rule or term, **What proves it**, the proposals of the AI |
| `KnowledgeDialog.tsx`, `Overview.tsx`, `Archive.tsx`, `Standard.tsx` | The parts of **Knowledge** |
| `SkillPages.tsx`, `skills.ts`, `skill-template.md` | The list of skills, one skill, **Learn from wrong answers**, the choice in a new question, import and files, and the template to download |
| `Domains.tsx` | The list of domains, **Sort with AI**, and the field **Domain** |
| `KnownProblems.tsx` | Solved cases whose pattern is in the open recording |
| `assistant.ts` | Asks for the state, and does the steps with a personal token |

The color of a step comes from its tool (`action`), in `sources.ts`. A new tool belongs into this list, unless it looks into the open recording.

The form of a case has two columns: what a person writes, and what Meadas adds (proof, pattern, domain, tags). Fields grow with their text, **Save** is always visible, and
it says what is missing. The title, the symptom and the cause are needed. Text that is not saved is never lost without a question.

## What was researched

What could make it better, with measurements and a proposal of what to build next, is in [its own document](ai-assistant-research.md). This here is what the assistant of today is built on:

- [Memory in LLM agents](https://arxiv.org/abs/2505.16067): unchecked memories repeat mistakes, and choosing what is added helps. That is why people confirm.
- [Case-based reasoning for LLM agents](https://arxiv.org/pdf/2504.06943): find a similar case, adapt it, and keep the new one. That is why a case has more than its text.
- [Faults in HiL recordings](https://arxiv.org/pdf/2608.11277): compact evidence and similar cases for the AI instead of raw signals. That is why steps return short texts.
- [1,675 answers of assistants that look for causes](https://arxiv.org/abs/2602.09937): most mistakes were results that were read wrong (71%) and looking that was not complete (64%), and better instructions alone changed little. That is why the server looks first and tests causes.
- [OpenRCA 2.0](https://arxiv.org/abs/2606.27154): many answers name the right part without the right way to it. That is why the benchmark also counts whether a step with the signal of the cause is named.
- [Rules or votes](https://arxiv.org/abs/2608.03506): checks with fixed rules helped more than several answers that vote. That is why the server chooses between tries by what it can calculate.
- [The status of a DTC](https://uds.readthedocs.io/en/stable/pages/knowledge_base/dtc.html): a stored code is not a fault of now. That is why **Trouble codes** says the status in words.

## What was not chosen

| Idea | Why not |
|---|---|
| Put all methods into the rules of the assistant | Longer with each new one, for every question, and a team could not change them |
| A table of its own for skills | It would need its own rights, tags, domains, search, form and deletion. The knowledge has all of this |
| Use a new skill at once | One mistake would be in the answers of everybody before anybody has tried it |
| Skills with scripts, as other tools have | The server would run code that nobody has read, see below |
| Let people change the skills of Meadas | The next version could not improve them. An own version replaces one, and the original stays to compare |
| Use all conversations as knowledge | Nobody has checked them, see [How it learns](#how-it-learns) |
| Save proposals of the AI by itself, and let people delete the wrong ones | Nobody would look. A click costs less than a wrong rule in every next question |
| Open the form after **This was it** | It was so at first. A form with eight fields stops most people, and then nothing is saved at all. A true cause with a text that nobody has read is worth more than no case |
| Hide a case from the assistant until somebody has read it | Then one click would do nothing, and nobody would click a second time. The cause is confirmed, and the AI is told how much to trust the text |
| Ask with an e-mail | It would name recordings and problems outside of the tool, and it is easy to ignore |
| Guess from what people do, for example that a recording was deleted or a signal was shown | It does not say what the cause was. A wrong guess would look like a confirmed one |
| Let the assistant search only in one domain | It would miss the cause in another part of the vehicle, and nobody would notice it |
| Ask people for the domain | They would click anything to go on. The AI has just read the case, and a person sees it in the list and can correct it |
| Guess the domain with a list of words, without an AI | The same word means different things in each team, and each has its own names of signals |
| One workspace for each domain | It is still possible, and right when others may not read it. But then a case about the battery cannot help with the radar |
| Search only with embeddings | Names of signals and codes must be found exactly. So the search by words stays, and a small local model adds what means the same, see [the knowledge of the organization](knowledge-hub.md#retrieval-and-scaling). It was not chosen at first, because it needs a model of its own |
| A model that reads the question and each passage together (cross-encoder) | Not measured yet, see [what is open](knowledge-hub.md#what-is-open) |
| Train or fine-tune a model | Needs far more confirmed cases than a team has, and nobody could take a wrong case out again |
| Tool calls of the endpoint instead of a form | Not all servers for own models have them. A form with a schema works with all, and one step at a time is easy to show and to stop |
| Several assistants that work together | More tokens and more places for mistakes. One loop with good steps is easier to check |
| A second model that judges the report | It has not seen the recording, so it can only say whether the text sounds right. Or it does all steps again, for twice the price |
| A step that checks the answer before the report | It was there, and [did not give more right answers](#the-check-of-the-answer-was-taken-out) |
| Several complete answers for each question, and the most frequent one wins | Costs as much as asking several times, and an answer that sounds right can win each time. The tries of [the correction](#the-answer-is-corrected) are compared by what the server can calculate |
| Keep curves with a case | Large, and the assistant cannot read them. The steps say what the curves have shown, and the pattern finds them again |
| Let the assistant ask at any time, and as often as it wants | Late questions change little, and nobody wants to sit next to it. See [Asking back](#asking-back) |
| A second AI that decides whether a question is clear | One more request for each question, and it knows less than the one that has seen the first look |
| Let the AI run Python on the samples | Much more is possible, but the server would run code that nobody has read |

## Open points

| Open | What would help |
|---|---|
| How much the new steps, the evidence and the proposals improve the answers with a real model. So far they are only tested with a stand-in | Run `benchmark_ai.py` before and after with the `AI_MODEL` of the team, and add a question for each new step |
| Whether a real model asks back at the right time. Here, only the way from the question to the answer is tested, with a stand-in | Run `benchmark_ai.py --asks`, and look at both numbers: asked when it was not clear, and asked although it was clear. When it asks too often, change `_HOW` in `asking.py` |
| How much the first look, the test of causes and the corrections help with a real model, and whether they are worth their tokens | Run `benchmark_ai.py --made 60 --without-first-look --without-corrections --save before.json`, and again with `--made 60 --compare before.json` |
| A test of a cause cannot tell a cause from another effect that begins at the same time. The result says so now | Let people say what depends on what, or use who sends which message to whom |
| **Check a sensor** was only measured with made faults of wheels. The limits for the yaw rate and the accelerations are from healthy recordings and tests | Real recordings with a broken sensor |
| How much the skills help now. [The first version did not](#what-the-benchmark-has-shown) | Run `benchmark_ai.py --kind why --repeat 3`, and again with `--without-skills` |
| A question costs much, because each step sends the rules and all results again | [The order of the text](#what-is-sent-and-in-which-order) lets endpoints keep the beginning of a question (prompt caching), and those charge much less for it. Whether yours does this, and whether the new order changes the answers, was not measured |
| Whether a skill that was made from wrong answers helps with new problems | Standard questions before and after. The AI could also propose one when several answers of the same kind were wrong, without being asked |
| A changed skill does not say what it was before | Keep the older versions, and show in the standard test which one was used |
| A skill for all workspaces | Today: a file in `app/skills`, or the import into each workspace |
| How often the AI chooses the right domain with a real model, and whether 0.75 and 0.5 are good weights | Look at **Domains** after some weeks. Ask standard questions of two teams in one workspace, with and without domains |
| Rules that are true everywhere are copied into each workspace | Share entries of one workspace with others, as with the source code |
| **What goes with it** still finds 2 to 3 of 300 signals by chance. They are mostly in the last lists now | A comparison with other recordings [did not help](ai-assistant-research.md#faults-that-happen-only-once) with made ones |
| Two rules that say the opposite in quite other words are not noticed | Let the AI compare a new rule with those of its domain, once when it is saved |
| A rule is only a text | Offer to make an [automatic check](../../README.md#automatic-checks) of it |
| Evidence has no link to a software version of the car | Read the DIDs `F189` and `F195`, and keep them with the case |
| Whether people really click, and how many cases stay *not checked* | Look at the overview after some weeks: answers that are confirmed, and cases that are not checked |
| The same problem can become several cases | Propose to add the recording to a case that is already there |
