# Design: the assistant and the knowledge as parts that can be separated

How the AI Assistant is cut into parts, and how each part can later become a program of its own. For developers, and for who decides when to go further.
**Agreed in December 2026.** The states below say what is built.
What the assistant does is in [its design](ai-assistant.md), and what the knowledge does in [the one of the knowledge](knowledge-hub.md).

Contents: [In short](#in-short) · [Today](#today) · [The parts](#the-parts) · [The stages](#the-stages) · [The contract of the knowledge](#the-contract-of-the-knowledge) ·
[Data](#who-owns-which-data) · [Access](#access-across-a-border) · [Several agents](#several-agents) · [Other programs](#other-programs-and-several-sites) · [When something fails](#when-something-fails) · [Not chosen](#what-was-not-chosen)

## In short

- **Separate the code first, then the programs.** A border that only exists between two containers, but not in the code, gives all the problems of a network and none of the freedom.
- Each part has **one public interface**, its own tables, and a direction in which others may use it. A test in CI checks this.
- Then each part can move out **alone, in any order, when there is a reason for it**. The [stages](#the-stages) name the reason, and what has to be true before.
- Separating makes nobody's answer better. So [how the knowledge learns](#how-the-knowledge-learns) goes on at the same time, with Case-Based Reasoning as its centre.
- Now there is one server. So stages 1 to 3 are worth building, and 4 to 6 are only prepared.

| Stage | What is separated | State |
|---|---|---|
| 1 | The code: `llm`, `knowledge`, `agent`, with checked borders | Built |
| 2 | The agent runs in a container of its own | Built |
| 3 | The two search models run once, in a small service | Built |
| 4 | The knowledge is a service of its own | Prepared, needs a [reason](#stage-4-the-knowledge-as-a-service) |
| 5 | Several agents with one coordinator | Prepared, needs a [proof](#several-agents) |
| 6 | Several sites, and other programs that ask | Prepared, needs a [decision](#other-programs-and-several-sites) |

## Today

Measured in December 2026:

| What | How it is | Why it matters |
|---|---|---|
| `agent.py` | 2,054 lines: instructions, steps, report, storage | Each change touches all of it |
| `agent_tools.py` | 2,931 lines, 2,004 of them in one class | A new tool needs changes in at least four places |
| Imports | 30 of 90 modules in `services` needed each other in a circle | Nothing could be taken out alone |
| The agent works in the processes of the API | Up to `AI_BACKGROUND` (4) threads in each of 4 processes | Its calculations compete with people who look at recordings |
| Search models | Each process loads both, about 0.9 GB | 4 processes hold the same models four times |
| Reading passages again | 0.7 s for 12 passages. With 8 at the same time, 3 of them gave up after 5 s and kept the simpler order | The first limit when many people ask |

## The parts

```mermaid
flowchart TB
  api["api<br/>HTTP, rights of a request"]
  agent["agent<br/>questions, steps, report, tools"]
  knowledge["knowledge<br/>entries, search, sharing, learning"]
  llm["llm<br/>the only way to the AI"]
  core["measurements<br/>recordings, signals, buses, source code, workspaces"]
  models["models<br/>embedding, reading again"]
  api --> agent
  api --> knowledge
  api --> core
  agent --> knowledge
  agent --> llm
  agent --> core
  knowledge --> llm
  knowledge --> models
```

| Part | It does | It never |
|---|---|---|
| `llm` | One question to the AI and a checked answer. Counts tokens, and knows whose token is used | knows what a recording, a case or an agent is |
| `models` | Vectors of texts, and how well a passage answers a question | sees users, rights or the database |
| `knowledge` | Keeps, finds, shares and compares what people know | uses the agent. The agent asks it, never the other way |
| `agent` | Works on a question: chooses steps, carries them out, writes and checks the report | writes into tables of the knowledge |
| `measurements` | Everything about recordings, as today in `services`, `processing` and `query` | uses the agent |

Today the knowledge needs two things from the others: the steps behind a confirmed case, and which recordings a case was seen in. In the end, whoever calls hands these over, so that no arrow goes back.

### The containers

The technology in one picture, drawn with [draw.io](https://app.diagrams.net): [technology.drawio](pictures/technology.drawio).

![The browser, the parts of the server with their technology, and the other systems](pictures/technology.png)

Who talks to whom in `docker-compose.dev.yml`. All but `web`, `postgres`, `redis` and `copilot` are the same image with another command.

```mermaid
flowchart TB
  browser["Browser"] --> web["web<br/>Nginx, the pages"]
  web --> backend["backend<br/>API_PROCESSES, 4 if not set"]
  assistant["assistant<br/>ASSISTANT_CONTAINERS, 2 if not set<br/>steps of the questions"]
  light["worker-light<br/>decoding, vectors"]
  heavy["worker-heavy<br/>reading files, automatic checks, comparing cases"]
  beat["beat<br/>what comes regularly"]
  redis[("redis<br/>jobs")]
  store[("postgres and /data<br/>knowledge, questions, samples")]
  models["models<br/>MODELS_AT_ONCE<br/>/embed and /rank, no data"]
  copilot["copilot<br/>only if it is set up, no data"]
  ai["AI endpoint"]
  github["GitHub Copilot"]
  backend --> redis
  beat --> redis
  redis --> light
  redis --> heavy
  backend --> store
  assistant -->|"looks for questions"| store
  light --> store
  heavy --> store
  backend --> models
  assistant --> models
  light --> models
  heavy --> models
  backend --> ai
  assistant --> ai
  heavy --> ai
  backend --> copilot --> github
```

The migration and the backup are not in the picture. They only run at the start, and at their times.

### Inside of the agent

```text
agent/
├── runs.py      start, stop, continue, ask back, delete
├── loop.py      one step after the other: choose, carry out, save
├── steps.py     what a step is, and those before the first question
├── context.py   what a question may use
├── forms.py     what the AI fills in
├── prompts.py   the rules, as texts
├── told.py      what the AI is told of the recording, the steps and the conversation
├── report.py    write, check, correct
├── tools/       signals, events, causes, sensors, files, bus, knowledge, requirements, code, logic
└── runner.py    the program of stage 2
```

Beside them is what works with answers: `asking`, `report_check`, `collecting`, `case_draft`, `skill_draft` and `standard`.

**One tool is one definition.** Its name, title, instructions, when it is possible, how it is told to people, and its function are together, right below the function:

```python
CHECK_SENSOR = Tool(
    "check_sensor",
    "Check a sensor",           # for people
    tells="…",                  # for the rules of the AI
    needs=Needs.NOTHING,        # or a person, skills, knowledge, requirements, several files, code
    run=lambda ctx, x, given: check_sensor(ctx, x.signals, given.start, given.end),
    of_a_time=True,
)
```

The names of tools are in the answers that people have kept. So a name never changes, and a tool that is taken out leaves its title for old answers.

**A profile is an agent as data**: instructions, the names of its tools, skills, and the most steps and tokens. Today there is one, so it has no file yet: `profile.py` comes with the second one. [Several agents](#several-agents) are several profiles, and not several programs.

## The stages

Each stage works alone, and can be the last one. None needs a new setting in `.env`.

### Stage 1: borders in the code

| Step | What | State |
|---|---|---|
| 1 | `llm` gets the way to the AI, the circle of imports is cut, and `tests/test_borders.py` checks the borders | Built |
| 2 | `agent` is cut into the files above, and each tool gets one definition | Built |
| 3 | `knowledge` gets one [interface](#the-contract-of-the-knowledge), and the assistant only uses that | Built |

The interface is `app/knowledge/library.py` (the questions, one object for the person who asks), and `contract.py` (the answers, plain data). In stage 4, only `library.py` is written again.

Some other modules still read tables of the knowledge themselves, such as the search for patterns of cases and the cleaning at night. `READ_ITS_TABLES` in the test names them. This list has to be empty before stage 4.

The test also has a short list of imports (`KNOWN`) that still go back, such as a service that starts a worker. It can only become shorter.

**Proof:** users notice nothing. All texts that the tests send to the AI are recorded before and after, and have to be the same, letter by letter.

### Stage 2: the agent in its own container

**Built.**

| | |
|---|---|
| Reason | Questions must not make recordings slow, and more questions at once |
| How | The same image with another command, `python -m app.agent.runner`, as the service `assistant`. `ASSISTANT_CONTAINERS` says how many of it there are, 2 if not set. With it, the API only writes questions down |
| Queue | The table `analyses`, as before. Each container looks for new questions once a second. `busy_until` makes sure that only one of them does a step |
| Stays in the API | Questions with a **personal token**: only the browser of this person can open the token |
| Memory and CPU | Its memory comes from the `backend`. When all cores are busy, it gets half as much as the others |
| Back | `ASSISTANT_CONTAINERS=0`: the processes of the API do it, as before |

**Proof:** `python -m tests.load --questions 6` has 6 people who zoom and scroll, and 6 questions that ask for heavy steps without a pause, because the AI is replaced by one that answers at once. On 4 cores, with 2 processes of the API:

| The assistant works | Zoom, typical | Zoom, 95 % | Steps per second |
|---|---|---|---|
| Nobody asks | 40 ms | 73 ms | |
| In the processes of the API | 156 ms | 367 ms | 2.6 |
| In 2 containers | 79 ms | 140 ms | 3.1 |

The time does rise, because all 4 cores are busy. But it rises by less than half as much, and the questions are faster too. With a real AI, a step mostly waits for the answer.

### Stage 3: the search models once

**Built.**

| | |
|---|---|
| Reason | Less memory, and no search that gives up when many people ask |
| How | A small service in the inner network, `models` (`processing/model_service.py`): `POST /embed` and `POST /rank`, texts in, numbers out. `MODELS_URL` is its address. Without it, such as during development, each process loads the models itself |
| Why this one early | It has no users, no rights and no data, so nothing can get out through it, and it can stop and start at any time |
| When it is away | Search by words only, as without the files of the models. It is asked again after 5 s. One answer that takes too long does not count as away, as long as others get theirs. New cases wait with their comparison until it is there |
| When many search at once | Each model works on `MODELS_AT_ONCE` requests, with 2 CPU cores for each. If not set, this is a quarter of the cores. `/rank` knows how long the last ones took, and refuses at once what would wait more than 5 s (`room`). This search keeps its first order. `/embed` has threads of its own, so it never waits behind `/rank` |
| While a request waits for it | A search that only reads gives its database connection and its turn to others (`without_turn` in `core/db.py`). At most 40 in each process do so, and there are more threads than these and all turns together, so that they cannot block each other |
| Memory | 0.9 GB once, and not in each process. With `MODELS_AT_ONCE=4`, 1.4 GB for searches only, and 1.9 GB while documents are added. The limit is 2 GB, so not more than 4 |
| Later | A GPU or a larger model changes only this service. `bge-reranker-v2-m3` was better and three times slower, see [the search](knowledge-hub.md#retrieval-and-scaling) |

One search in the Knowledge Center, when many people search:

```mermaid
sequenceDiagram
  actor P as Person
  participant A as API process
  participant D as PostgreSQL
  participant M as models
  P->>A: Search
  A->>A: Wait for one of 30 turns
  A->>D: What this person can see, passages with the words
  Note over A,D: Gives back its turn and its connection
  A->>M: /embed, the question
  M-->>A: Its vector, or nothing: then only words count
  Note over A,D: Takes a turn again
  A->>D: The closest passages, all found ones together
  Note over A,D: Gives back its turn and its connection
  A->>M: /rank, the best 12 passages
  alt its turn comes within 5 s
    M-->>A: How well each one fits, for a better order
  else too many wait already
    M-->>A: 503 at once, the first order stays
  end
  Note over A,D: Takes a turn again
  A-->>P: The results
```

**Proof:** `tests/test_model_service.py`: the numbers are the same as without the service, 8 searches at once keep their order, and a queue that is too long is refused at once.

### Stage 4: the knowledge as a service

**A reason is one of these**, and not that it would be tidier:

- Another program than Meadas needs the knowledge.
- Several Meadas servers share one knowledge.
- Another team develops and releases it, at its own pace.
- Its load is another one than that of the recordings, and stages 2 and 3 were not enough.

It goes in four steps, and each can stay for as long as it is useful:

| Step | What | What is gained |
|---|---|---|
| a | A PostgreSQL schema `knowledge` for its tables, with a database role of its own | The database itself refuses others |
| b | The [foreign keys](#who-owns-which-data) across the border go, and [events](#events) take their place | It could have a database of its own |
| c | A program `knowledge` with the same [contract](#the-contract-of-the-knowledge) over HTTP, and one `knowledge-worker` for reading, comparing and learning | Released and scaled alone |
| d | Its own database, and perhaps its own repository | Fully independent |

Until step c, a call costs nothing. After it, a search has a network between, and one confirmation is not one transaction any more. That is the price, and why it needs a reason.

### Stage 5 and 6

See [several agents](#several-agents) and [other programs](#other-programs-and-several-sites).

## The contract of the knowledge

This is all that others may use. It is the same as Python functions in stage 1 and as HTTP in stage 4, because nothing in it belongs to one process: no session of the database, no rows of tables, only plain data.

| Call | It gives |
|---|---|
| `search(who, question, scope, most)` | Passages with source, how sure they are, and doubts about them |
| `read(who, id)` | One entry, with its evidence and what others have tried |
| `similar(who, symptoms, signals, scope)` | Confirmed causes, and causes that were wrong |
| `requirements(who, question, scope)` | Requirements that fit, and their state |
| `methods(who, scope)` | The skills that can be chosen |
| `propose(who, draft, evidence)` | A new entry. It is a proposal, until a person has confirmed it |
| `confirm(who, id, cause, evidence)` | A person says that it was this |
| `tried(who, id, result, where)` | What became of a fix, and in which vehicle and version |

- **`who`** is the person who asks, with organization and workspace. Every call needs it. There is no call "as the system" that returns texts.
- **`scope`** says where to look: workspace, vehicle, versions, domain, and which recording has to be left out in a test.
- **An answer names its sources** by an ID that can be read again, and its state: `confirmed`, `reported`, `unchecked`, `ruled out`.
- **Only a person can confirm.** The contract has no way for an agent to do it.
- **Versions:** new fields can come at any time, and a caller ignores what it does not know. What takes something away gets a new path, `/v2`, and `/v1` stays until nobody uses it.

An agent for knowledge, which asks several times and puts the results together, would be a caller of this contract like all others. So the search never needs an AI, and stays fast and free.

## How the knowledge learns

The [proposal of a knowledge platform](https://github.com/angustino88/meas-viewer/blob/docs/knowledge-platform-proposal/docs/design/knowledge-platform.md) names seven techniques. This is where each one lives, what exists, and what is missing:

| Technique | Part | State | What is missing |
|---|---|---|---|
| RAG: find passages for a question | `knowledge.search` | Built: words and meanings together, then a second model reads the best 12 again | – |
| Case-Based Reasoning | `knowledge` and `agent` | Built, see [below](#case-based-reasoning) | – |
| Feedback learning | `knowledge.confirm`, `knowledge.tried` | Built: confirmed cause, ruled-out cause, corrected answer, and [what became of a fix](#what-to-build) with its conditions | – |
| Evidence-based ranking | `knowledge` | Built: six levels, all votes together count less than one level | The version of the software does not count |
| Consolidation | `knowledge`, in the background | Built: the same problem of several teams is grouped, and [one text](#what-to-build) says what its cases teach together | – |
| Knowledge graph | `knowledge` | Built: facts of cases with their trust. The assistant gets two steps | – |
| Learning to rank | `knowledge` | Tried, and not better for sure (0.010 of the mean reciprocal rank, between -0.014 and +0.036). Not used | Confirmed questions of real users. `benchmark_search` measures it again |

All of it belongs to `knowledge`, so it moves with it in stage 4. The proposal has a “Learning Agent”. Here it is one question to the AI in `knowledge/experience.py`, when an expert asks for it, and its answer is saved as a proposal. It has no loop and chooses no tools, so it needs no agent.

### Case-Based Reasoning

```mermaid
flowchart LR
  retrieve["Retrieve<br/>known patterns, search, graph"] --> reuse["Reuse<br/>read_case: cause, proof, fix"]
  reuse --> revise["Revise<br/>the steps test the cause in this recording"]
  revise --> retain["Retain<br/>a person confirms, a case is saved"]
  retain --> retrieve
```

| Step | Built | Missing |
|---|---|---|
| Retrieve | The pattern of each case is looked for in new recordings. Search by words and meaning. Facts about the same signal, trouble code or requirement | – |
| Reuse | `read_case` gives cause, proof, fix, contradictions, cases with the same symptoms and another cause, and how well it fits to this recording, with reasons (`services/fit.py`) | – |
| Revise | The AI has to test the cause in this recording. What people have ruled out is not proposed again | – |
| Retain | One click saves the case with its evidence. Nothing is learned without a person. Later, a person says [what became of the fix](#what-to-build) | – |

### What to build

It is independent of the stages above. Each step helps users at once, and none needs a new container.

| Step | What | Rules |
|---|---|---|
| L1, built | **What became of the fix.** A case has attempts: what was done, in which version, and whether it worked, did not work or the problem came back. The cause and the fix are confirmed separately | Only a person says it. “Came back” takes the case out of the confirmed fixes until a person has looked at it. The assistant is told what has failed, and under which conditions |
| L2, built | **How well a case fits.** Computed without an AI from vehicle, control unit, version, signals and trouble codes, and shown with its reasons | What is not known is said, and never counts as fitting. It changes the order only when `benchmark_search` shows that this is better |
| L3, built | **Experience from several cases.** For a group that a person has confirmed, with at least three cases, the AI proposes one text: what is common, where it holds, how to look for it | It stays a proposal until an expert has checked it. It names its cases. When one of them is withdrawn, it has to be checked again. Nobody sees through it a case that they may not open |

L1 comes first, because L2 and L3 need its data: without the results of fixes, an experience can only repeat what a cause was, and not what helps.

**The formula of the proposal is not used.** It adds 40 % search, 20 % evidence, 15 % context and so on. No measurement supports these numbers. Each new weight has to win in `benchmark_search` first.

## Who owns which data

| Part | Tables |
|---|---|
| `knowledge` | `knowledge`, `knowledge_parts`, `knowledge_words`, `knowledge_facts`, `knowledge_extractions`, `knowledge_conflicts`, `case_fixes`, `fix_attempts`, `experiences`, `experience_cases`, `ticket_groups`, `status_rules`, `hub_*` |
| `agent` | `analyses`, `kept_analyses`, `standard_questions`, `standard_tests` |
| `llm` | `ai_tokens`, `ai_usage_days` |
| `measurements` | All others, with `users` and `workspaces` |

These links go across the border of the knowledge. Until stage 4 b they are foreign keys, and then only an ID:

| Link | What it does | Instead of it |
|---|---|---|
| `analyses.case_id`, `kept_analyses.case_id` | The case that was written for an answer | Event *entry deleted* |
| `case_sightings.knowledge_id` | Where automatic checks have seen the pattern of a case | Event *entry deleted* |
| `knowledge.workspace_id`, `knowledge_extractions`, `knowledge_conflicts`, `fix_attempts` | Whose it is. A deleted workspace takes it along | Event *workspace deleted* |
| `knowledge.added_by_id`, `knowledge_conflicts.by_id`, `hub_votes`, `hub_opinions` | Who has said it | The ID, and event *person deleted* |

The facts (`knowledge_facts`) are the one place that reads the answers of the agent directly. In stage 1, `knowledge` still does this through one function. In stage 4, the agent sends each finished answer as an event.

### Events

An event is a row in a table `events`, written **in the same transaction** as the change. A worker hands it over, and tries again until it was taken. Whoever takes it must be able to get the same one twice.
So nothing is lost when a program is away, and no other service is needed. The mails and the documents that wait to be read work like this today.

| Event | From | For |
|---|---|---|
| *answer finished*, *cause confirmed*, *cause ruled out* | agent | knowledge: facts, connections, numbers |
| *entry deleted* | knowledge | agent, automatic checks |
| *workspace deleted*, *workspace handed over*, *person deleted* | measurements | agent, knowledge |

*Entry withdrawn* is not in this list on purpose. Withdrawn knowledge must be gone at once and not after some seconds, so this is always checked when it is read.

## Access across a border

The rule of today stays: **rights are checked where the data is, with each call, against what is true now.**

- The API and the agent send **who** asks, in a token that they sign, which is valid for some minutes: person, organization, workspace, and the role there.
- The knowledge checks the signature, and then decides by its own rules: sharing, policy, approval, confidential text. The caller cannot make these wider.
- A step of the agent gets a new token each time, after the rights were checked again, as `runner._allowed` does it now. So who loses access loses it with the next step.
- The personal token for the AI is never sent to another part. What needs the AI in the name of a person stays where the browser asks.
- One test tries every call with a person of another workspace and of another organization, as `test_no_way_to_what_is_not_published` does now. It then runs against the program, too.

## Several agents

Today **one** agent does all steps, and that is right for now:

- All steps are about the same recording, and build on each other. Several agents would have to tell each other what they have seen, and each time something is lost.
- One more look by the AI was tried once: [10 % more tokens, and not more right answers](ai-assistant.md#the-check-of-the-answer-was-taken-out). This was no test of several agents, but it shows that more AI is not better by itself.
- Brakes, buses or batteries need other *methods*, and those are [skills](ai-assistant.md#skills).

It can be useful when parts of the work do **not** depend on each other: twenty recordings at once, or a large source code beside a recording. This is prepared:

```mermaid
flowchart LR
  q[Question] --> c["Coordinator<br/>a profile that can only give tasks"]
  c -->|task| a["investigator<br/>one recording"]
  c -->|task| b["code<br/>one version of the software"]
  c -->|task| d["librarian<br/>cases of all teams"]
  a -->|findings| c
  b -->|findings| c
  d -->|findings| c
  c --> r["One report, checked by the server"]
```

| Rule | Why |
|---|---|
| An agent is a [profile](#inside-of-the-agent) in the same runner | No new program for each one |
| A task is a row of `analyses` with the ID of the question above it | The queue, stop, continue and rights work as they are |
| Findings are the steps with their evidence, and never only a text | The coordinator and people can check them |
| Only one level. A task cannot give tasks | Else nobody knows what it costs |
| All together have the tokens and the steps of one question | Else it is only better because it may do more |

**The proof that is needed first:** `benchmark_ai.py --made 60 --compare` with the AI of the team, one agent against several, with the same tokens. To be sure of 90 % instead of 80 %, each way needs about 200 answers.
The first one to try is *many recordings*, because there the tasks really are independent.

## Other programs and several sites

**MCP or REST for other programs**, such as an editor or a chat, is a thin layer over the contract of the knowledge, and over the tools that only read. It needs a **decision** first:
the results would go to the AI of the other program. Today nothing goes to another AI than the one in the settings, and people rely on this. If it is wanted:

- first only published knowledge, and no recordings and no source code,
- with a sign-in of the person, and never with one key for all,
- an administrator switches it on, and each call is counted.

**Several sites:** each has its Meadas with its recordings, which are large and stay there. One knowledge (stage 4 c) is for all of them.

```mermaid
flowchart LR
  subgraph A["Site A"]
    ma[Meadas] --- ra[(recordings)]
  end
  subgraph B["Site B"]
    mb[Meadas] --- rb[(recordings)]
  end
  subgraph Center
    k[knowledge] --- kd[(entries, facts)]
    m[models]
    k --- m
  end
  ma --> k
  mb --> k
```

- Persons are the same everywhere by their ID of Entra. Workspaces get the site in front of their ID.
- Local entries stay at their site, or in the center under the same rules as now. That is a question for the organization, not for the code.
- Two sites with two knowledge databases that are kept equal are not planned: what one has withdrawn would still be found at the other one.

## When something fails

| What is away | What still works |
|---|---|
| `models` | The search by words |
| `knowledge` | Recordings and all steps on them. The assistant says in its answer that it could not ask the knowledge. It never says that nothing is known |
| The runner of the agent | Everything else. Questions wait in their table and go on by themselves |
| The AI | Everything else. A search never needs it |

Each call to another program has a limit in time and at most one second try. Each question keeps its ID in the logs of all programs, so that it can be followed.

## What was not chosen

| Idea | Why not |
|---|---|
| Begin with separate programs | Each change of the interface would need several releases, while it still changes every week |
| One repository for each part | Now one change is one pull request, and one test runs for all of it. Step 4 d can still do it |
| A coordinator and five agents from the start | No proof that the answers get better, and more tokens for sure |
| An AI in every search | It would be slow, cost tokens, and not work without the AI |
| A message broker for the events | A table in the same transaction loses nothing, and is there already |
| Kubernetes | One server. Compose starts several runners as well |
| An own check of rights in the agent for knowledge | Two versions of one rule become different |

It answers the [proposal of a knowledge platform](https://github.com/angustino88/meas-viewer/blob/docs/knowledge-platform-proposal/docs/design/knowledge-platform.md), which has the same goal and begins with more programs.
