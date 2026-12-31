# Research: how the AI Assistant can get better

What research and other tools do today, what was measured in Meadas, and what follows from it. December 2026.
It is for people who decide what is built next. **1 to 5 of [What to build](#what-to-build) are built now**, see [What came out](#what-came-out). "Today" and "as today" below mean the assistant before that.
How it works now is in [the design](ai-assistant.md).

Contents: [In short](#in-short) · [Today](#what-is-already-right) · [Measured](#what-was-measured-in-meadas) · [Research](#what-the-research-says) ·
[What to build](#what-to-build) · [What came out](#what-came-out) · [What not to build](#what-not-to-build-now) · [Proof](#how-to-prove-that-it-helped) · [Limits](#the-limits-of-this-research) · [Sources](#sources)

## In short

The next gain is probably not a larger model and not more agents. It is **better evidence from the server**. For a fault that repeats, the true cause is always among the signals that the AI
gets, but between others that look the same, and most of them *fit* as well. For a fault that happens once, it is often far down in the list.

| First | What | Why |
|---|---|---|
| 1 | Say which signals begin **before** the problem, and which only go with it | The true cause was the first of its list in 23 of 24 new recordings, and is today in 4. For faults that happen only once, it was in the first 3 in 18 to 20 of 24, and is today in 2 |
| 2 | A benchmark without an AI, with harder faults | Each change of the server can be measured in minutes, for free, and before a model is asked |
| 3 | Send what does not change first, and what changes last | About half of the text that the endpoint has to read again would fall away |

After that: a step that checks sensors with physics, and skills that come from wrong answers. See [What to build](#what-to-build).

## What is already right

Much of what research found in 2026 is in Meadas. This should stay:

| In Meadas | What research says |
|---|---|
| The server calculates, the AI chooses | A fixed controller around the model gave far more stable answers than a free agent [1] |
| First look, test of causes, corrections by the server | Results that are read wrong (71%) and looking that is not complete (64%) are the most frequent mistakes, and better instructions alone do not help [2] |
| Source code as evidence | Without the source code, all tested models were worse and invented more causes [3] |
| Search by words for signals and codes | Words alone were better than each of four embedding models alone in one study [4], and put more right signals at the top than the two that were tried [here](#the-search) |
| People confirm what is learned | Memories that nobody checked repeat mistakes, see [the design](ai-assistant.md#what-was-researched) |

## What was measured in Meadas

All without an AI, with recordings that `benchmark_faults.py` makes: about 1,500 signals each, a fault with a known cause, and another fault next to it.
"In 3" means that the true cause is one of the first three signals that the AI is shown. Ranges are 95% confidence intervals.

### The order of the causes

60 recordings, the fault happens three times in each:

| Order | First | In 3 | In 5 |
|---|---|---|---|
| **What goes with it**, as today: by the difference | 17% (9–28%) | 100% | 100% |
| **What changed** at one moment, as today | 32% (21–44%) | 55% | 68% |
| Unusual values first (robust z-score, as in the BARO method) | 0% | 0% | 2% |
| **What goes with it**, but what begins before the problem comes first | 100% (94–100%) | 100% | 100% |

The last line looks perfect, and it **must not be built like this**. The made causes always begin 0.2 to 0.5 s earlier, so time alone finds them.
With 24 faults where the cause begins only 0 to 50 ms earlier, and a message of the cause that arrives late on the bus:

| The message of the cause arrives later by | Today, in 3 | Sorted by time, in 3 | Two lists, in 3 of its list |
|---|---|---|---|
| 0 ms | 100% | 100% | 83% |
| 25 to 50 ms | 100% | 54% | 100% |
| 100 ms | 100% | 21% | 100% |
| 200 ms | 100% | 0% | 29% |

**Two lists** is the way that is proposed: *begins clearly before it* (more than 100 ms in all events), and *at the same time, the bus cannot tell which was first*.
Each is sorted as today. With the usual made faults, the cause is the first of its list in 100% of the recordings, for messages that are up to 100 ms late.
The limit should come from how often both messages are sent, not from a fixed number.

The two lists were then tried with 24 new recordings that nobody had looked at before: the cause is the first of its list in 23 of 24, and today in 4 of 24.
In these, the cause begins 0.2 to 0.5 s earlier again.

### The test of a cause

| In a recording, on average | |
|---|---|
| Signals that **What goes with it** lists | 11.2 |
| Of these, signals that pass **Test a cause** | 6.8 |
| Of these, signals that have nothing to do with the fault | 4.6 |

The true cause always passes. But so does the other effect of the same cause, in all 50 recordings that have one. This is the open point "a test of a cause cannot tell a cause
from another effect of the same cause" of the design, in numbers. A result that says *fits* for seven signals gives the AI no reason to choose the right one.

### Faults that happen only once

Here **What goes with it** is weak today, as many signals are different at any single moment by chance. 24 recordings to find a rule, and 24 new ones to test it.
The numbers say how often the true cause is in the first 3:

| Order | To find the rule | New ones |
|---|---|---|
| **What goes with it**, as today | 4 of 24 | 2 of 24 |
| **What changed** at this moment, as today | 15 of 24 | 13 of 24 |
| **What goes with it**, with numbered signals apart, such as the objects of a radar | 11 of 24 | 13 of 24 |
| The same, and what begins clearly before the problem comes first | 16 of 24 | **20 of 24** (64–93%) |
| The same, and what is seldom true in five other recordings comes first | 20 of 24 | 18 of 24 (55–88%) |

- The last line was the rule that was chosen before the new recordings were made. It works, but **the other recordings are not what helps**: without them it is as good. So this part is not worth its effort now.
- **What changed** already sets numbered signals apart, **What goes with it** does not. This is a small change.
- In 8 of the 48 recordings the cause is not in the list at all. It is a broken wheel sensor each time. While the car moves, physics finds it, see next: in 2 of the 4 new ones. In the other 2 the car stands still.

### Physics

`processing/wheels.py` and `processing/acceleration.py` can already calculate how fast a wheel slows down. Only the vehicle view uses them, not the assistant.

| Recording | What the wheel does | Brakes | What it is |
|---|---|---|---|
| `vehicle.blf`, 66.4 s | Slows down with 2.7 g | 44.8 bar | A wheel that really locks |
| `wheel_sensor.blf`, 5 times | 67 to 219 g | 0 bar | A broken sensor. No wheel can do this |

The two differ by a factor of 25 or more. So the server can tell apart two questions of the benchmark that sound the same, without an AI.

A simple rule, *a wheel cannot change its speed with more than 10 g*, was tried with the 48 new recordings and 6 samples. It found the broken wheel sensor in 30 of the 32 that have one. In the two
others the car stands still. It had no false alarm, also not in the 22 without this fault. But all these faults are made in the same way, the value falls to 0 at once. A sensor that is slowly
getting worse is harder, and the limit needs real recordings.

**This rule was not built.** A wheel on ice that is braked hard can slow down with more than 10 g for a moment, so it would have called a real wheel broken. Built is: more than 50 g is impossible, and more than 10 g only when the brake is known to be released.

### What the endpoint reads again

Each step sends the rules and all results again. Endpoints can keep the beginning of a text and only read what is new, but only up to the first letter that differs.
In Meadas, a line in the middle (`Signals so far`), the rules, a skill and the report change it. Measured with a stand-in AI and two questions, in letters:

| Order of the text | Same beginning as before | Letters to read, question 1 | Question 2 |
|---|---|---|---|
| Today | 65% | 141,000 | 112,000 |
| What changes is at the end | 73 to 75% | not calculated | not calculated |
| Text is only added, one set of rules for all steps | 83 to 85% | 63,000 | 62,000 |

The answers should not change, but this has to be measured, as the order of a text can matter for a model.

### The search

15 questions that were written for this, and the 196 names of the signals of a sample recording:

| Search | First | In 5 | In 30 |
|---|---|---|---|
| By words, as today | 4 | 6 | 7 |
| `multilingual-e5-large` (embeddings) | 2 | 3 | 8 |
| Both together | 3 | 4 | 9 |

Embeddings are not worth another model and another store for signals. For long documents it was not tested here. In a study with documents of a research facility [4], words alone reached 82%,
words together with the best embedding model 85%, and with a smaller one less than words alone. In another test of this study, a model that sorts the best results of the search again (a reranker)
helped much more, from 62% to between 83% and 87%. (The numbers are MRR@10: how high the first right document stands.) So for documents, a reranker is the better first try.

### A shape that is similar

The README names it as not included yet. The MASS algorithm finds the most similar place of a curve with the FFT of NumPy, exactly and without a new package:
17 ms for 100,000 samples, 0.17 s for 1 million, 2.6 s for 10 million. It found 5 of 5 hidden shapes in each.

## What the research says

### Assistants that look for causes

| Finding | What it means for Meadas |
|---|---|
| The best models are far from reliable. All causes exactly right: 21% on average of 11 models [5]. Best model on hard cases: 10% [3] | Keep "possible causes" with evidence, and a person who decides |
| 76% name a right part, but only 62% can show the way to it [5] | Check the way, not only the name: does the cause begin first, can it reach the effect at all? |
| Only showing the evidence in a better order gave 14 to 70% better results over several runs [1] | The order of the list is worth the work, see above |
| One right answer in several runs is much more frequent than a right answer in most runs, by 14 to 32 points [1] | Measure how often the same question gets the same right answer |
| Rules that came from checking wrong answers raised right answers from 14% to 36% on new cases. Rules written by hand reached 24% [6] | Make skills from failures, not only from successes |
| Statistical causal discovery (PC, FCI, LiNGAM, Granger) was worse than just taking the largest anomaly [6] | Do not build it |
| On a much used benchmark, a method that looks at no data at all finds the cause in its first five in 99.7% [7] | The made faults of Meadas have six kinds. An AI can guess them too, so they need more kinds and traps |

A map of what depends on what helped in one study [1] and had no reliable effect in another [7]. Meadas could have one for free: DBC and ARXML files say who sends and who receives a message, and
Meadas reads it already, but the assistant never sees it. The sample files have invented receivers, so this can only be tested with real ones.

### Vehicles and test benches

- A 2026 study on a hardware-in-the-loop bench [8] works as Meadas does: short evidence, knowledge about sensors, similar cases, and a model that only sorts. It put the right cause first in 90% and 94%.
  But one of its two systems had only five places for a fault, and it does not show that it works for new kinds of faults.
- Small models of 2 to 8 billion parameters, trained for one bench, named the right sensor in 31 of 38 cases [9]. So a small own model is possible later.
- Checking a sensor against others (analytical redundancy) is a standard method for vehicles [10], and needs no AI.

### Methods for measurements

| Method | Good for | Now? |
|---|---|---|
| Which signal begins first, with the delay of the bus | Causes | **Yes** |
| Comparison with other recordings | Faults that happen once | Not now. It did not help here |
| Physics between sensors | Broken sensors | **Yes** |
| Matrix profile and MASS | The same shape again | Yes, as its own feature |
| Signal temporal logic [11] | "By how much was the requirement missed", not only yes or no | Yes, the margin only. Models that write formulas from text still get the meaning wrong [12]. With fixed rules around them, 88% were right [13] |
| Models for time series (Chronos and others) | Forecasts, unusual parts | Later. In a study on drilling, the largest one was the best, but for one of two problems a network with 5 instead of 120 million parameters was nearly as good [14] |
| Pictures of curves for an AI that can see | Shapes that are hard to describe | Later. Models are weak at charts without written values [15], and pictures would leave the server |

### AI technology

| Technology | State | For Meadas |
|---|---|---|
| Keep the beginning of a text (prefix caching) | Part of vLLM and others. In recorded work of agents, up to 96% of the text could be used again [16] | **Yes**, only the order of the text changes |
| Skills from many runs of an agent [17] | Work also for other models than the one that made them | **Yes**, as drafts that a person accepts |
| Tool calls as code | As good as JSON or better in 11 of 14 models [18] | No. The server would run code of the AI, and one step at a time is easier to show and to stop |
| Training with rewards (GRPO) | A model with 14 billion parameters rose from 34% to 43% with only 23 tasks, near a large commercial model. But it got worse at finding the place of the fault, 23% to 18% [19] | Later. The made faults could be its tasks |
| MCP, a standard for tools of an AI | Vector, dSPACE and MathWorks offer it now [20] [21] [22] | A decision, see below |

## What to build

Effort: small is a few files of the server, medium also has a new step or a part of the interface, large needs new data or a new service.

| | What | Where | Effort | Evidence | Risk |
|---|---|---|---|---|---|
| **1** | **Which began first.** Two lists in **What goes with it**, and numbered signals apart. **Test a cause** says *another effect of the same cause?* if something that fits begins clearly earlier. The check of the report asks why, if the first cause does not begin first | `query/contrast.py`, `query/cause.py`, `agent_tools.py`, `report_check.py` | Small | Measured here, and [1] | Late messages. That is why there are two lists |
| **2** | **A benchmark without an AI.** How often the true cause is in the first 3, in the tests of each change. Harder made faults: 0 to 50 ms, once only, late messages, a cause that is not in the recording, a usual cause that is innocent | `benchmark_faults.py`, `backend/tests` | Small | Measured here, and [7] | None for users |
| **3** | **Text that is only added.** One set of rules, what changes at the end | `agent.py` `_next`, `_about`, `_told` | Small | Measured here in letters, and [16] | The answers can change: compare before and after |
| 4 | **Check a sensor.** A step that compares wheels, speed, acceleration and yaw rate, and says what is not possible | `agent_tools.py`, `processing/wheels.py`, `fusion.py` | Medium | Measured here on samples | Limits need real recordings |
| 5 | **Skills from mistakes.** The AI proposes a draft from answers that people marked as wrong and the cause that was confirmed | `case_draft.py`, `skills.py` | Medium | [6] [17] | A wrong rule. So a person accepts it, and the standard questions run before and after |
| 6 | **Who sends what.** Say if a message of the cause can reach the unit with the problem | `decoders/nodes.py`, `agent_tools.py` | Medium | Studies disagree, [1] and [7] | Receivers in files are often not complete. Only as a hint |
| 7 | **How much was missing** for requirements, and **a similar shape** | `processing/requirement.py`, a new search | Medium | Measured here, and [11] | Small |

The three first ones go together: 2 measures 1 and 3.

### What came out

1 to 5 were built in December 2026. Measured with `python -m app.benchmark_causes --each 12 --seed 11`, 72 recordings that no rule was made with. The numbers "before" are from the tables above, so from other recordings of the same script.

| | Before | Now |
|---|---|---|
| The usual faults: the cause is the first of its list | 4 of 24 | 12 of 12 |
| Faults that happen only once: in the first 3 | 2 of 24 | 10 of 12, and the other 2 are broken wheels that **Check a sensor** finds |
| The cause begins up to 50 ms earlier: in the first 3 | – | 11 of 12, and 12 of 12 when its message is late |
| Another effect of the same cause is told to begin before it | – | In 0 of 76 |
| A broken wheel sensor is found, and a false alarm | 30 of 32, and 0 of 22, by hand | 42 of 42, and 0 of 30 |
| Letters that the endpoint has read before | 65% | 88%: 51,000 new ones instead of 141,000, and 43,000 instead of 112,000 |

- **The first rule for the order was not good enough.** Sorted by the difference as proposed, faults that happen once had many signals before the true cause. What helped is how seldom a signal is there without the events.
- **The benchmark was too easy at first.** Effects ended together with their cause, so nearly every order looked right. Now they go on for up to 1 s.
- **Not shown by this:** whether the answers of a real model get better, whether the new order of the text changes them, and whether skills from wrong answers help. This needs the AI of a team: `benchmark_ai --made 60 --hard 60`, before and after.
- Yaw rate, acceleration and steering were only tested with calculated drives and healthy samples.

6 and 7 are not built.

### Needs a decision first

| Idea | For it | Against it |
|---|---|---|
| Offer the steps of Meadas over MCP, only for reading | An engineer could ask from CANoe, MATLAB or an editor | The results would go to other AIs than the endpoint of the team. The design says that they never do |
| Pictures of the camera or of curves for an AI that can see | Some causes are only in the video | Pictures of people and places. Today none is sent |
| Train an own small model | Cheaper, and nothing leaves the building | Needs GPUs, somebody who cares for it, and first the harder benchmark |

## What not to build now

| Idea | Why not |
|---|---|
| Several assistants that work together | No proof that it helps here, more tokens. One loop with better evidence is easier to check |
| Embeddings for signals | Worse than the search by words, see [above](#the-search) |
| Statistical causal discovery | Worse than simple methods [6] |
| Compare each candidate with other recordings | It did not help here, see [above](#faults-that-happen-only-once). It may with real ones, where more is unusual by chance |
| Python of the AI on the samples | As in the design: the server would run code that nobody has read |
| A second AI as a judge | Judges make mistakes of their own that move the result [23], and the server can calculate more |
| A certain "best" model | Rankings disagree. Measure the models that the team may use with `python -m app.benchmark_ai --made 60 --compare` |

## How to prove that it helped

1. **Without an AI:** the true cause is in the first 3 of its list. New recordings with another seed, not those that a rule was made with.
2. **With the AI of the team:** `python -m app.benchmark_ai --made 60 --save before.json`, the change, then `--made 60 --compare before.json`. To see a rise from 80% to 90%, about 200 answers of each are needed.
3. **Count more than right or wrong:** right in most repeats, causes that are invented, and whether *high* is right more often than *low*.
4. **In daily work:** confirmed answers in the **Overview**.

## The limits of this research

- **No question was asked to a real model.** There was no endpoint. That a better order gives better answers is likely after [1], but not proven for Meadas.
- All recordings are made. Real ones have more noise, gaps, late messages and faults that nobody thought of.
- The numbers of recordings are small. The tests of the search and of the text to read are only a first look.
- The two lists, the rule for faults that happen once and the 10 g were fixed before the new recordings were made. Which part of the rule helps was only looked at afterwards.
- New recordings come from the same generator with the same six kinds of faults, so they do not show that it works for other kinds.
- Of [10], [12], [14] and [23] only the short summary of the authors was read, and of [4], [13], [15] and [19] the summary and single parts. Of [11], [20] and [21], only pages about them, and of [22] only what a search showed.
- Many sources are preprints that nobody has reviewed, or pages of companies about their own products.

## Sources

1. [Think Locally, Explain Globally: Graph-Guided LLM Investigations via Local Reasoning and Belief Propagation](https://arxiv.org/abs/2601.17915)
2. [Why Do AI Agents Systematically Fail at Cloud Root Cause Analysis?](https://arxiv.org/abs/2602.09937)
3. [ORCA-bench: How Ready Are Language Model Agents for Oncall?](https://arxiv.org/abs/2607.28545)
4. [A corrective agentic hybrid RAG and an operations-grounded evaluation for a scientific facility](https://arxiv.org/abs/2607.24663)
5. [OpenRCA 2.0: From Outcome Labels to Causal Process Supervision](https://arxiv.org/abs/2606.27154)
6. [How Far Can Root Cause Analysis Go on Real-World Telemetry Data?](https://arxiv.org/abs/2607.13548)
7. [Does Graph Structure Earn Its Place in Microservice Root-Cause Analysis?](https://arxiv.org/abs/2609.27069)
8. [Knowledge-Graph-Guided Retrieval-Augmented LLMs for Explainable Root Cause Analysis in Automotive HiL Validation](https://arxiv.org/abs/2608.11277)
9. [Sensor-Level Fault Diagnosis for Automotive Software Validation Using Large Language Models](https://arxiv.org/abs/2608.05921)
10. [Model-Based Condition Monitoring of the Sensors and Actuators of an Electric and Automated Vehicle](https://pmc.ncbi.nlm.nih.gov/articles/PMC9861315)
11. [RTAMT: Runtime Robustness Monitors with Application to CPS and Robotics](https://arxiv.org/abs/2501.18608)
12. [Syntax Is Easy, Semantics Is Hard: Evaluating LLMs for LTL Translation](https://arxiv.org/abs/2604.07321)
13. [Bridging Natural Language and Formal Specification (Req2LTL)](https://arxiv.org/abs/2512.17334)
14. [Are Time Series Foundation Models Ready for Oil and Gas Drilling Anomaly Detection?](https://icml.cc/virtual/2026/71509)
15. [ChartAgent: A Multimodal Agent for Visually Grounded Reasoning in Complex Chart Question Answering](https://arxiv.org/abs/2510.04514)
16. [vLLM: serving agents, and how much of their text is used again](https://vllm.ai/blog/2026-09-08-vllm-agentx)
17. [Trace2Skill: Distill Trajectory-Local Lessons into Transferable Agent Skills](https://arxiv.org/abs/2603.25158)
18. [The Bitter Lesson of Tool Calling](https://arxiv.org/abs/2608.06370)
19. [AOI: Turning Failed Trajectories into Training Signals for Autonomous Cloud Diagnosis](https://arxiv.org/abs/2603.03378)
20. [Vector: CANoe AI Features](https://www.vector.com/en/product/canoe/canoe-ai-features/)
21. [dSPACE: MCP Hub](https://www.dspace.com/en/inc/home/applicationfields/comp/artificial_intelligence/mcp-hub.cfm)
22. [MathWorks: Release 2026a](https://www.businesswire.com/news/home/20260427271191/en/MathWorks-Brings-Trusted-AI-to-Embedded-Systems-Development-in-MATLAB-and-Simulink-Release-2026a)
23. [Frozen Judges, Moving Agents: Version-Dependent LLM-Judge Error](https://arxiv.org/abs/2609.34198)
