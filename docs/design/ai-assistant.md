# Design: the AI Assistant

This is how the **AI Assistant** is built, and why. It is for people who change it, run it, or have to decide whether it may be used.
`docs/manual/manual.md` says how to use it, and `README.md` (**The assistant**, **Knowledge**) has all limits and settings. How it reads source code
has a design of its own, [source-code.md](source-code.md).

Contents: [Goal](#the-goal) · [Principles](#the-principles) · [Parts](#the-parts) · [One question](#one-question-from-start-to-end) · [Steps](#the-steps) ·
[Knowledge](#the-knowledge) · [Learning](#how-it-learns) · [Data](#the-data) · [API](#the-api) · [Protection](#access-and-protection) ·
[Failures and limits](#failures-limits-and-costs) · [Quality](#how-we-know-that-it-is-good) · [Decisions](#what-was-not-chosen) · [Open points](#open-points)

## The goal

Somebody opens a recording and asks "Why does the front left wheel lock?". The assistant looks for the reason as an engineer does: in the signals, on the
bus, in the trouble codes, in other recordings, in the source code of the control unit, and in what the team already knows. It answers with
possible causes, and each names the steps that show it, so that a person can check it. What people have confirmed helps with the next recording.

It is **not** a chat about anything, it never changes a recording, and it does not decide what is true. A person does.

## The principles

| Principle | Why | Where in the code |
|---|---|---|
| The AI chooses, the server calculates | A model cannot read millions of samples, and is bad at counting. Every number comes from the original samples | `agent.py` `_run`, `agent_tools.py` |
| Each cause names its evidence | An answer that nobody can check is worth nothing in a fault analysis | `agent.py` `_checked` |
| It can only read | None of its steps writes anything. A bookmark, a signal or a case is made when a person clicks | `agent.py` `ACTIONS` |
| It learns only from what people have confirmed | It would take its own mistakes for facts, see [How it learns](#how-it-learns) | `kept_analyses.py`, `evidence.py` |
| Nothing goes to another server than the endpoint in the settings | Recordings and source code are confidential | `ai.py` |
| It needs no other service: no vector database, no queue of its own | A small team runs Meadas on one PC | `passages.py`, `agent_runs.py` |

## The parts

```mermaid
flowchart LR
  subgraph Browser
    panel["AI Assistant panel<br/>AssistantPanel.tsx"]
    dialog["Knowledge<br/>KnowledgeDialog.tsx, EntryForm.tsx"]
  end
  subgraph Server["API processes"]
    api["api/v1<br/>analyses, knowledge, kept_analyses, standard"]
    runs["agent_runs.py<br/>threads that do the steps"]
    agent["agent.py<br/>loop, prompts, report"]
    tools["agent_tools.py<br/>carries out one step"]
    draft["case_draft.py<br/>proposes a case, rules, terms"]
    know["knowledge.py, evidence.py<br/>entries, search, proof"]
    ai["ai.py<br/>the only way to the AI"]
  end
  db[("Database")]
  files[("Samples and<br/>source code")]
  model["AI endpoint<br/>of the company"]
  panel --> api
  dialog --> api
  api --> runs --> agent
  api --> agent
  agent --> tools --> files
  tools --> know --> db
  api --> know
  api --> draft --> ai
  agent --> ai --> model
  agent --> db
```

| Part | What it does |
|---|---|
| `services/ai.py` | One function, `ask`: instructions, question and a Pydantic form in, a checked form out. It speaks the chat completions of OpenAI, counts tokens, holds 8 questions at once in each process, and follows no redirects |
| `services/agent.py` | The loop. It says what the AI is told, takes its choice, keeps the steps, and checks the report |
| `services/agent_runs.py` | Threads in each process of the API that do one step after the other, also when the browser is closed |
| `services/agent_tools.py` | One method for each step. It returns a text for the AI, and signals, times and sources for people |
| `query/contrast.py` | Compares the time of events with the rest of a recording, for all signals |
| `services/ai_signals.py` | Finds signals by words, and knows what **Look only in** allows |
| `services/knowledge.py`, `processing/passages.py` | Entries, passages, and the search by words (BM25) |
| `services/evidence.py` | Copies the steps that prove a case into it, with the names of their signals |
| `services/case_draft.py` | Lets the AI write the proposal of a case, rules and terms from a whole conversation |
| `services/kept_analyses.py` | What people have said about an answer, and the archive when the recording is deleted |
| `services/open_questions.py` | Causes that people have ruled out, and questions that the knowledge could not answer |
| `services/auto_checks.py` | Searches new recordings for the patterns of solved cases, without an AI |
| `services/standard.py`, `benchmark_ai.py` | Measure how good the answers are |
| `services/source_code.py`, `code_links.py`, `code_changes.py` | Source code: search, which variable is which signal, and what has changed between versions |

## One question from start to end

```mermaid
sequenceDiagram
  actor P as Person
  participant A as API
  participant R as agent_runs / agent
  participant T as agent_tools
  participant M as AI endpoint
  P->>A: POST …/ai/analyses with the question
  A->>A: Save it as running
  A-->>P: 201, the panel asks every 2 s how far it is
  loop up to 12 steps, 16 with source code
    R->>R: Check access again, claim the question
    R->>M: Rules, recording, knowledge, steps so far
    M-->>R: One action with its fields, and notes
    R->>T: Carry it out on the samples
    T-->>R: Text, signals, times, sources
    R->>R: Save the step as E1, E2, …
  end
  R->>M: Write the report from these steps
  M-->>R: Summary, causes, advice, offers, what is open
  R->>R: Check it, save it as done
  P->>A: This was it: save as case
```

**What the AI gets in each turn.** The whole state is sent each time, because the endpoint keeps nothing:

1. The rules, with the list of actions. Actions that are not possible here are not in it (`_to_choose`): those for source code only when some was chosen, and **Compare the files** only with several files.
2. What is known from the start (`_about`): format, length and number of signals, the time and the signals that the person looks at, hits of the automatic checks, bookmarks,
   solved cases whose pattern is in this recording, and causes that were ruled out.
3. In a conversation: the earlier questions, answers and steps, each up to a fifth of `AI_LIST_CHARS`.
4. The steps so far (`_told`). The newest are complete. When there is no room, older ones are cut to 600 letters. One result can have a fifth of `AI_LIST_CHARS`.
5. Its own notes from the last step: what speaks for and against each cause.

**What comes back** has to fit a Pydantic form. The schema is sent as `response_format` and also in the text, because some servers do not enforce it. An
answer that cannot be read is asked for once more (`ask_twice`). A step that was done before is not done again, and after two of them the report is written.

**Short names.** Signals are `S1`, `S2`, other recordings `R1`, `R2`, and steps `E1`, `E2`. A model copies these without mistakes, and the names of files are never sent.
The numbers go on in a conversation, so that an answer can rely on `E4` of the answer before.

**What the server checks in the report** (`_checked`): a step that does not exist is no evidence, and a cause without evidence is never more than *low*. A cause in the software
needs lines that the AI has really read. An offer with a signal, a formula or a time that does not work is left out. It **cannot** check whether a conclusion is right.

### The states of a question

```mermaid
stateDiagram-v2
  [*] --> running: asked
  running --> done: report is written
  running --> stopped: Stop
  running --> failed: AI cannot be reached, no access any more, limit of the day
  stopped --> running: Continue
  failed --> running: Continue
  done --> [*]
```

A question that is *done* also has an **outcome**: `open` (causes that nobody has checked), `confirmed` (there is a case for it), `wrong` (all causes were ruled out)
or `settled` (nothing to confirm).

### Who does the steps

- **The server**, in up to `AI_BACKGROUND` threads for each process. The table `analyses` is the queue, so a restart loses nothing: every 15 s, `pick_up` looks for
  questions on which nobody works. `busy_until` makes sure that only one process does a step.
- **The browser**, when the person uses an own token. The token is encrypted with the cookie of the person, so the server cannot open it alone. The same function
  `advance` does the step, called by `POST …/next`.

A step mostly waits for the AI, so these are threads in the API and not workers: a worker would be blocked, and a step can wait for the job of a worker itself.

## The steps

| Where it looks | Steps |
|---|---|
| Measurement | Find signals, Statistics, Changes of states, What changed, **What goes with it**, Search events, **Frequencies** |
| Other recordings | Search other recordings, **Usual values** |
| Several files in the window | Compare the files |
| Bus and diagnostics | Bus health, Trouble codes |
| Knowledge | Search the knowledge, **Read a solved case** |
| Source code | Search the code, Read the code, Check the logic, Where it is set, Who has set it, Check a rule, Compare the versions |

Bold ones came last. They close these gaps:

| The assistant could not | Now |
|---|---|
| Find what it did not think of when something happens several times. **What changed** looks at one moment only | **What goes with it** compares all events with the rest, for all signals |
| Say whether a value is normal without a limit in the knowledge | **Usual values** compares it with up to 10 other recordings |
| See that something vibrates | **Frequencies** uses the calculation of **Spectrum** |
| See how a similar case was proved. It only found passages of its text | **Read a solved case** gives the steps and the signals, and says which this recording has |

### What goes with it

For each signal it looks for the simple condition that is true most of the time during the events, and rarely else: a state, or a range with one or two limits.

1. Take 2,000 moments during the events and 4,000 outside. Between two samples, the last value counts.
2. The score is the share inside minus the share outside. Below 0.5, the signal is left out.
3. Put the same events at up to 40 other places of the recording. A signal that is as different at more than 10% of them drifts or changes all the time, so it is left out.
4. For the best signals, compare when each begins with when the event begins (median). What begins before can be a cause, what begins after is rather an effect.

Noise at a limit would cut one braking into many events, so events that are less than 0.2 s apart count as one. The result says that it is no proof.

### To add a step

1. Write the method in `Tools`. It returns a `Result`: a text that is short and complete, and the signals, times and sources for people.
2. Respect `self.may_see` (**Look only in**), and send no samples, no frames, no names of files or users.
3. Add it to `ACTIONS`, `_run`, `_detail`, and to the instructions `_WORK`: which fields it uses, and when it helps.
4. Test it without an AI in `tests/`, and with one in `benchmark_ai.py`.
5. Add it to the table in `README.md` and to **What the assistant can do** in the manual.

## The knowledge

A workspace has documents, cases, rules and terms. All four become passages of up to 1,200 letters with an index of their words, so one search finds all of them.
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

## How it learns

```mermaid
flowchart TB
  q["Question about a recording"] --> a["Answer with steps E1, E2, …"]
  a -->|"This was not it"| w["Ruled out, with the reason<br/>only for this recording"]
  w --> q
  a -->|"This was it"| d["Write it with AI:<br/>proposal of a case, rules and terms"]
  a -->|"Find rules and terms"| d
  d -->|"a person corrects and saves"| k["Knowledge<br/>case with evidence and pattern, rules, terms"]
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

**So that people really do it**, the work must be small. **Write it with AI** (`case_draft.write`) sends the whole conversation once, with

- the results of all steps, up to half of `AI_LIST_CHARS`, and the questions and answers, up to a quarter,
- causes that people have ruled out with their reasons,
- what the person has already typed. The AI is told that it counts more than the conversation,
- up to 6 entries of the knowledge about it, so that it does not propose them again.

It gets back all texts, the steps that prove the case, and up to 5 rules and terms. The server removes `S1` and `E4` from the texts, replaces names of recordings, and drops steps
that do not exist. **It saves nothing.** The form shows the proposal with **Undo**, and rules and terms have to be ticked one by one.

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
  KNOWLEDGE ||--o{ CASE_SIGHTINGS : "pattern was found in"
  KNOWLEDGE |o--o{ ANALYSES : confirms
  KNOWLEDGE |o--o{ KEPT_ANALYSES : confirms
  STANDARD_TESTS ||--o{ ANALYSES : asks
  KNOWLEDGE {
    string kind "document, case, rule, term"
    json details "the texts, by field"
    json pattern "search for events"
    json evidence "steps, signals, places"
    json tags
    bool outdated
  }
  ANALYSES {
    text question
    json context "settings, conversation, files, code"
    json signals "S1 is this signal"
    json steps
    json result "summary, causes, advice, offers"
    json ruled_out
    string outcome
    string case_id
  }
```

- `analyses` is deleted with its recording. Before that, `kept_analyses.keep` writes the finished answers into the archive, with names instead of IDs of signals.
- A conversation has no table. Each answer has the ID of the first question in `context.thread`, so it survives when that one is deleted.
- Steps are JSON in one row and not a table: they are always read together, and only one process changes them at a time.
- Migration `0005_evidence_of_cases` adds `knowledge.evidence`.

## The API

All below `/api/v1`, with a login. Knowledge, archive and standard questions name their workspace in the query (`?workspace=…`). **Members** may use the AI, visitors only read.

| Call | What it does | Who |
|---|---|---|
| `GET`, `POST /measurements/{id}/ai/analyses` | Questions of a recording, ask one | Read: the workspace. Ask: members |
| `GET …/analyses/{id}` | One answer with its steps | The workspace |
| `POST …/analyses/{id}/next` | The next step, when the browser does them | Who asked |
| `POST …/analyses/{id}/stop`, `…/continue` | Stop, go on | Who asked |
| `PUT …/analyses/{id}/causes/{number}` | Rule out a cause, or take it back | Who can edit |
| `PUT …/analyses/{id}/settled` | No case needed | Who can edit |
| `GET`, `POST /knowledge` | Entries, write one. `evidence` are the chosen steps | Read: the workspace. Write: who can edit |
| `GET /knowledge/search`, `/knowledge/overview` | Search, overview with **What is saved** | The workspace |
| `GET /knowledge/answers/{id}/steps` | Steps of a conversation, to choose what proves a case | Who can edit |
| `POST /knowledge/answers/{id}/draft` | Proposal of the AI. Saves nothing | Who can edit, and is a member |
| `/kept-analyses` | The archive | Read: the workspace |
| `/ai/standard` | Standard questions and tests | Read: the workspace. Change: who can edit. Test: also a member |

## Access and protection

| Danger | What is done |
|---|---|
| Data goes to somebody else | Only to `AI_BASE_URL`. Without it, there is no AI. No redirects. Samples, frames, names of files and users are not sent |
| Somebody reads through the AI what they may not open | The access is checked before **each** step with the rights of the person who asked. Knowledge and other recordings are only those of the workspace |
| Instructions in a document, a comment or a bookmark | The AI is told that they are data. More important: it can only choose from the steps, and none of them writes, sends or opens another address |
| The AI invents something | Every step, signal, formula, time and line is checked. What does not exist is left out |
| A formula as an attack | `processing/formula.py` takes only the operators and functions of its list. Nothing is given to `eval` |
| Source code | `AI_SOURCE_CODE` is `off` at first. Only who can edit sees it. Lines are taken out of the steps for all others, and are never in a case |
| Own token | Encrypted with the cookie of the person, deleted when they sign out, never replaced by the key of the server when it fails |
| Costs | `AI_DAY_TOKENS` for each person. The administration sees numbers, but not the questions |
| Names of people | Not sent, and not in proposals. But a text that somebody has typed can have names in it, and the server does not find them |

What a person should know: the texts of bookmarks, documents and comments in a DBC file **are** sent when they fit. The rule that the AI writes no lines of source code
into the proposal of a case is an instruction to the model, and the server does not check it. So the form says: please read it.

## Failures, limits and costs

| What happens | What the assistant does |
|---|---|
| The AI cannot be reached or refuses | The question is *failed* with the reason. **Continue** goes on after the last step |
| Too many questions at once | It waits, and tries the step again |
| The answer cannot be read | Asks once more, then *failed* |
| Samples are not converted yet | The step waits for up to 10 minutes, and says so if it takes longer |
| The server stops during a step | Another process does it again. After 3 times the question is *failed* |
| The person loses the access, or the recording is deleted | It ends, and nothing more is sent |

| Limit | Value | Why |
|---|---|---|
| Steps of a question | 12, with source code 16 | Time and costs. Code needs some more to follow it |
| One result | `AI_LIST_CHARS` / 5 | One long result would push out all others |
| Evidence of a case | 12 steps with 2,000 letters, 20 signals, 10 places | It has to fit into one result |
| Proposal | One question to the AI, 240 s in nginx | Two tries with `AI_TIMEOUT` 90 s |
| Knowledge of a workspace | 5,000 entries, 150 million letters | Measured with 1,000 documents |

A question needs about 80,000 tokens, and a proposal one more question to the AI with up to three quarters of `AI_LIST_CHARS`.

## How we know that it is good

| How | What it shows | Needs an AI |
|---|---|---|
| `backend/tests` with a stand-in AI | Each step, the checks, access, and what is sent | No |
| `python -m app.benchmark_ai` | Right answers to questions about the sample recordings, also with `--without-code` | Yes |
| **Standard questions** in the tool | The same with the recordings and confirmed answers of the team | Yes |
| **Overview**: how many answers were confirmed, and in how many the cause was named | How good it is in daily work | No |

In a test, the assistant does not get what would tell the answer: cases from the same recording, its bookmarks, and causes that were ruled out.

## The browser

| File | What it shows |
|---|---|
| `AssistantPanel.tsx`, `Step.tsx` | Questions, the answer, its steps, **For the next time** |
| `EntryForm.tsx` | The form of a case, rule or term, **What proves it**, the proposals of the AI |
| `KnowledgeDialog.tsx`, `Overview.tsx`, `Archive.tsx`, `Standard.tsx` | The parts of **Knowledge** |
| `KnownProblems.tsx` | Solved cases whose pattern is in the open recording |
| `assistant.ts` | Asks for the state, does the steps with an own token, and fills in a case from an answer (`caseOf`) |

The form of a case has two columns: what a person writes, and what Meadas adds (proof, pattern, tags). Fields grow with their text, **Save** is always visible, and
it says what is missing. The title, the symptom and the cause are needed. Text that is not saved is never lost without a question.

## What was researched

- [Memory in LLM agents](https://arxiv.org/abs/2505.16067): unchecked memories repeat mistakes, and choosing what is added helps. That is why people confirm.
- [Case-based reasoning for LLM agents](https://arxiv.org/pdf/2504.06943): find a similar case, adapt it, and keep the new one. That is why a case has more than its text.
- [Faults in HiL recordings](https://arxiv.org/pdf/2608.11277): compact evidence and similar cases for the AI instead of raw signals. That is why steps return short texts.
- [The status of a DTC](https://uds.readthedocs.io/en/stable/pages/knowledge_base/dtc.html): a stored code is not a fault of now. That is why **Trouble codes** says the status in words.

## What was not chosen

| Idea | Why not |
|---|---|
| Use all conversations as knowledge | Nobody has checked them, see [How it learns](#how-it-learns) |
| Save proposals of the AI by itself, and let people delete the wrong ones | Nobody would look. A tick costs less than a wrong rule in every next question |
| Search with embeddings | Needs another model and another store. Names of signals and codes must be found exactly. The search knows common words in English and German |
| Train or fine-tune a model | Needs far more confirmed cases than a team has, and nobody could take a wrong case out again |
| Tool calls of the endpoint instead of a form | Not all servers for own models have them. A form with a schema works with all, and one step at a time is easy to show and to stop |
| Several assistants that work together | More tokens and more places for mistakes. One loop with good steps is easier to check |
| Keep curves with a case | Large, and the assistant cannot read them. The steps say what the curves have shown, and the pattern finds them again |
| Let the AI run Python on the samples | Much more is possible, but the server would run code that nobody has read |

## Open points

| Open | What would help |
|---|---|
| How much the new steps, the evidence and the proposals improve the answers with a real model. So far they are only tested with a stand-in | Run `benchmark_ai.py` before and after with the `AI_MODEL` of the team, and add a question for each new step |
| **What goes with it** still finds 2 to 3 of 300 signals by chance | Compare the result with a second recording of the same kind |
| Two rules can say the opposite, and nobody notices | Show similar entries while somebody writes a new one |
| A rule is only a text | Offer to make an [automatic check](../../README.md#automatic-checks) of it |
| Evidence has no link to a software version of the car | Read the DIDs `F189` and `F195`, and keep them with the case |
| The answers of the archive are only found by words | Propose cases for the old answers that people have confirmed, one after the other |
