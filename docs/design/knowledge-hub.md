# Organization knowledge architecture

## Ownership and publication

A workspace owns the editable source, its recordings, and its local access list. The Knowledge Center is a live projection of published passages across the Entra tenant. One entry has one index and one set of embeddings. Removing the source removes its publication. The existing workspace API is never used to read another team's private details.

```mermaid
flowchart LR
  Engineer --> Case[Confirmed cause or authored knowledge]
  Case --> Source[(Workspace knowledge)]
  Source --> Index[BM25 and local E5]
  Source --> Check[Search for confidential text]
  Check --> Policy{Tenant and publication rules}
  Policy --> Local[Workspace only]
  Policy --> Review[Admin review]
  Review --> Published
  Policy --> Published[Organization catalog]
  Published --> Search[Eligible IDs]
  Search --> Index
  Index --> Fuse[RRF puts both orders together]
  Fuse --> Free{Second model free within 5 s?}
  Free -->|yes| Again[It reads the best 12 again]
  Free -->|no, known at once| Rank[Context and evidence]
  Again --> Rank
  Rank --> Center[Knowledge Center]
  Rank --> Agent[Assistant search]
  Center --> Feedback[Votes, results of the fix, checks of experts]
  Feedback --> Rank
```

An organization is the tenant of the source workspace owner. Only active members and administrators in that tenant participate. Visitors, skills, archived entries, trash and other tenants are excluded. Every entry is local until an editor opts in: rules, terms, cases and documents, also those that a click on an answer has made. Once shared, documents and machine-written cases await review. Raw files, chat, author identity, evidence objects and recording links stay on the original access path. Authors must keep confidential text out of shared titles, labels and passages, including pattern descriptions. The check below helps them, and does not replace them.

## Classification and policy

An entry inherits workspace labels and adds its domain, kind and tags. Use arbitrary paths such as customer=Acme, product=Commercial/Truck, component=Gateway or collection=Network. A parent matches descendants. Collections overlap. Changing workspace context applies to the entire source and also guides retrieval. Administrators can lock workspace labels and the minimum restriction. Use a locked workspace-only setting before importing sensitive material. A label supplied by an author is not proof of confidentiality clearance. Customer and domain are context, not automatic boundaries.

Each tenant has an ordered display of rules. All selectors in a rule must match. Across rules and source preferences the strictest effect wins (workspace only, review, organization). Mandatory review cannot be relaxed by a permissive rule. Administrators review the actual passage text. A decision binds to the entry revision, workspace context and policy version. Rejection blocks publication. A rejected entry goes back to review on edit even under the default policy. Changes require fresh evaluation. A new request checks current access before searching or reading a citation. Already delivered text, saved answers and in-flight calls cannot be recalled.

## Confidential text

`processing/sensitive.py` knows the rules, `knowledge/publication.py` applies them to entries, and `hub.catalog` counts the result like any other restriction: the strictest one wins.

| Decision | Reason |
|---|---|
| Rules, and no AI | The check decides what may leave a workspace. So it cannot send the text to an endpoint first, and an administrator can read why something was found |
| An entry without a current check needs an approval | A check can be late, but nothing is public in between. No code that changes an entry has to think of the check: it is out of date as soon as `updated_at` or the version of the rules is another one |
| A request checks small entries itself | Who shares a rule sees the result at once and does not wait for the job |
| Most findings only ask for an approval | An address or a word is often harmless. Only keys and tokens of a known form have no harmless meaning |
| Administrators enter names of customers and projects | No rule can know them. The words are only sent to administrators |
| What was found is a label for the rules (`contains=Password`), but never a public one | An organization can be stricter without new code |
| What was found is only shown to administrators and in the own workspace | Others would learn that there was something. A key or password is not repeated at all |
| A decision has a reason | The author can correct the text and does not have to guess |

The labels of the workspace and the domain are searched too, at each request, because they change without the entry. The check does not understand meaning: a sentence such as “the customer will stop this project” is not found.

## Learning and trust

An engineer confirming a cause uses the existing case workflow. Symptoms, causes, ruled-out explanations, fixes, lessons and patterns become searchable experiences. A background writer may complete a case. Unchecked text is marked and requires review. No automatic publication of raw analysis sessions. Publication review and technical validation are separate. Each member can report one outcome per entry revision. Useful and unsuccessful outcomes are counted separately. They inform ranking and expose conflicting results, never certify a root cause or retrain a model. A cause that people have confirmed in two or more different recordings counts more than one confirmed once, and both count more than any number of votes. The same file counts once, also when it was uploaded twice or deleted since. The confirmed flag requires a linked analysis with an engineer-confirmed cause. Standard tests and outdated archived analyses do not count.

The related entries of the Knowledge Center are computed from shared classification paths. Edges connect visible entries through common labels. Unpublishing a node removes it from the next traversal. Dashboard counts cover the eligible catalog and the outcomes reported for its current revisions. These are not estimates of engineering productivity or diagnostic accuracy.

### How sure an entry is

`hub.LEVELS` has six levels. The assistant and the search use them, and people see them as words:

| Level | Comes from |
|---|---|
| 0 Unchecked AI text | `details.unread` |
| 1 Written down | An entry of a person |
| 2 Shown by signals | A case with the steps that prove it (`knowledge.evidence`) |
| 3 Cause confirmed | An answer that a person has confirmed with this case |
| 4 Confirmed in several recordings | The same in two or more different recordings |
| 5 Checked by an expert | `hub_opinions` for this text, of somebody who is an expert now |

| Decision | Reason |
|---|---|
| All votes together count less than one level | Popular is not true |
| One result of the fix for each workspace, and not for each person | A team has one vehicle with the problem, and many members |
| The own team says it too, and each result has its conditions | A confirmed cause does not say that the fix was enough. It counts as one voice, as that of each other team |
| Results and checks are bound to the text (`updated_at`) | A changed text was never tried |
| An expert has to say for which vehicles and versions it is right | “Right” alone would be taken for every vehicle |
| Two experts who do not agree settle nothing | A person has to decide, and not the last click |
| An expert check is no approval, and naming experts does not change the policy | Sharing and being right are two questions |

## The same problem in several teams

`knowledge/issues.py` compares cases in the background. Whole texts do not tell whether two cases are the same: “ABS lamp while parking” and “ABS lamp at high speed” are nearly the same text. So the vectors only choose the 8 nearest cases, and then the second model reads both causes, in both directions. Measured with invented pairs in `tests/search_quality.json`:

| How | Same problem found, of 14 | Taken for the same by mistake, of 15 |
|---|---|---|
| Second model on both causes | 13 | 1 |
| Vectors only, when the model is not installed | 8 | 1 |

| Decision | Reason |
|---|---|
| Only pairs are saved (`hub_pairs`), and the groups are made at each request | A withdrawn case is in no group, and no title or number of it is left |
| A case has to fit to half of a group | Else a chain of similar cases becomes one problem |
| A person who takes a case out is always right | The worker never puts it back |
| The assistant only gets groups that a person has confirmed | A wrong group would look like more evidence |
| Same symptoms with another cause are kept too | This is what an engineer has to rule out |
| No case is merged, changed or deleted | Each team keeps its own words and access rules |

### Experience from several cases

`knowledge/experience.py` lets the AI write down what at least three confirmed cases teach together.

| Decision | Reason |
|---|---|
| Only when an expert or an administrator asks for it | It costs tokens, and somebody has to read it. A proposal that nobody reads helps nobody |
| Each point names its cases, and what is common needs two | The server can check this without an AI. A sentence without a case is what the AI believes |
| The AI reads the attempts as somebody in no workspace | Conditions with a confidential word would else get to other teams through the experience |
| Who cannot open one of its cases sees nothing of it | A summary says what a case says |
| It counts for the texts that were read | A changed case can say something else. It has to be proposed and checked again |
| It is no entry of the knowledge | So no search finds it without the check of its cases |

## Numbers

`knowledge/insights.py` computes them at each request, from the answers and entries. A conversation is one problem. Each share has what it was counted of, and the interface shows no percentage below five. There is nothing about people: nobody would say any more that an answer was wrong. All teams together are only for administrators, and without the names of workspaces. `confirmed_at` is new, so the time to a confirmed cause begins with this version.

## Facts, connections and contradictions

Three steps run in the background, and none of them changes an entry:

```mermaid
flowchart LR
  Entry[Entry] --> Extract[Extraction, no AI]
  Answer[Every finished answer, also in the archive] --> Extract
  Extract --> Facts[(knowledge_facts with a trust)]
  Facts --> Graph[Connections, checked per person]
  Graph -->|confirmed causes only| Agent[Assistant]
  Extract --> Compare[Rules, then AI with checked quotes]
  Compare --> Conflicts[(knowledge_conflicts)]
  Conflicts --> People[A person decides]
  Conflicts -->|warning or decision| Agent
```

| Decision | Reason |
|---|---|
| Extraction uses no AI | An answer is structured already: causes, and the steps that prove each of them. So all sessions can be read, also old ones, without tokens and without invented facts |
| A fact from a session is only proposed, and never sent to the assistant | It would take its own mistakes for facts. People see it, with its mark |
| A conversation counts once | Five questions about one problem are no five problems |
| The rows of `knowledge_extractions` are the queue | Nothing is lost when a worker stops, and a source that has changed is found by its time |
| The graph is computed from the facts at each request | Withdrawing, moving or deleting a source counts at once. There is no second copy of the access rules |
| Published entries only give names from their shared text | The signals of the recording behind a case are not published |
| Rules first, and the AI only judges | The rules work without an AI. The AI needs a quote from both texts, and the server checks that it is there |
| A person decides | An older entry can be the right one |
| Each line says what it means (`graph.RELATIONS`), and its trust says how certain that is | “Together with” does not tell a symptom from a fix |
| Symptoms, methods and versions of the software are facts too | They come from the fields and the proof of a case. Other teams only see them when the shared text has them |
| The assistant gets two steps at most: signal, cause, then fix and version of the same case | Longer ways join facts of different vehicles |

The related entries of the Knowledge Center still come from shared labels. **Connections** is the graph of a workspace, with the published entries that its members can see.

| Resource | Responsibility |
|---|---|
| `knowledge_extractions`, `knowledge_facts` | What was read from which source and when, and its facts. Can be deleted at any time: they are made again |
| `knowledge_conflicts` | Two entries with the words that do not fit, and the decision of a person |
| `GET /api/v1/graph`, `/thing`, `/related/{id}` | The points, one point with its connections and sources, and what is connected with an entry |
| `GET /api/v1/graph/conflicts`, `PUT /{id}`, `POST /compare` | The contradictions, a decision, and comparing all again. Only editors can change something |

## Retrieval and scaling

![How the search works: by ID, by words and by meaning, put together, and read again](pictures/knowledge-search.png)

Drawn with [draw.io](https://app.diagrams.net): [knowledge-search.drawio](pictures/knowledge-search.drawio).

Words and meanings are ranked separately and put together by rank (RRF). Meaning counts three times, and the title of the entry is a part of each vector. Both were measured with `backend/tests/search_quality.py`: the right passage is among the first five for 80 % of 148 questions, and for 48 % only by words. No model is trained.

**Reading the best ones again.** A cross-encoder reads the question together with each of the best 12 passages. Its place and that of the search count the same. Four were measured on the 148 questions:

| Model | First place | Top 5 | MRR | 20 passages |
|---|---|---|---|---|
| None | 53 % | 80 % | 0.65 | – |
| ms-marco-MiniLM (English) | 53 % | 83 % | 0.66 | 0.8 s |
| **mmarco-mMiniLMv2-L12** | **64 %** | **86 %** | **0.72** | **1.5 s** |
| gte-multilingual-reranker-base | 61 % | 87 % | 0.71 | 2.3 s |
| bge-reranker-v2-m3 | 66 % | 90 % | 0.75 | 4.7 s |

The English one makes questions in other languages worse. BGE is the best one, and three times slower: with a GPU, it is the one to try. jina-reranker-v2 may not be used commercially. The table is from one version of the user manual, which is one of the texts. As it is built in, with 12 passages and the manual as it is now, the first place goes from 53 to 63 %, the top five from 79 to 82 %, and a search takes 0.2 to 0.3 s. It also finds that a passage is about something else, which the vectors cannot: questions about quite other things find something in 56 % and not 94 %. The model does not know names of signals, so a passage with the exact name is never taken out.

**No learned order.** `benchmark_search.learned` learns the weights from some of the questions and tries them on questions about other passages. The gain is 0.010 of the mean reciprocal rank, between -0.014 and +0.036 with a chance of 95 %. That can be chance. `python -m app.benchmark_search` measures it again with the confirmed questions of an organization.

A question in another language than the texts is a bit less similar to all of them, also to the right one. So when no word of it is anywhere, the limit goes down from 0.79 to 0.75, for passages at most 0.01 behind the best one. The right passage is then among the first five for 79 % of the 33 questions in another language, before for 64 %, and nothing changes for the others. The price: something is found for 94 % of the questions about quite other things, before for 69 %. The assistant is told that these passages are uncertain. The requirements that it gets without having asked keep their higher limit. A lower limit for all questions was not better, and let in more that does not fit.

The assistant gets the ID of a published case with each passage of it, and `read_case` reads the case by this ID. The access is checked again then. By title it reads the case of its own workspace first, then one of another team if only one has this title, and else it has to choose. An export of Jira tickets is a document whose chapters are tickets (`ticket_export.py`), so that old problems can be found from the first day.

## From old tickets to cases

```mermaid
flowchart LR
  Export[Export of Jira] --> Rules[Rules leave out and group]
  Rules --> Groups[(ticket_groups)]
  Groups -->|most frequent first| AI[AI writes one case with quotes]
  AI --> Check[Server looks for the quotes]
  Check --> Person[A person keeps it or not]
  Person --> Case[Case with keys and links]
```

| Decision | Reason |
|---|---|
| Rules and words first, then the AI | Of thousands of tickets, most teach nothing. They cost no tokens |
| Better two groups for one problem than two problems in one | A wrong group hides a problem. A second case is shown beside the similar one |
| Quotes for the cause and the fix | An AI can make up a cause that sounds right |
| The browser asks for each problem | It works with the personal token of somebody, and ends when the page is closed |
| Links are kept, and only opened when somebody wants it | Each server decides who may read there |

**Reading the change of a fix** (`services/ticket_changes.py`):

| Decision | Reason |
|---|---|
| Only git, no API of GitHub or Bitbucket | The saved tokens can only read contents. An API needs one more scope, and is different on each server |
| What belongs to a pull request comes from the history: the merge with exactly its last commit, else where it has left the closest lasting branch | git knows no pull requests. Other feature branches can begin at this one, so they do not count |
| Bitbucket Cloud: the message of the merge | It has no references to pull requests |
| The token of who clicks | The other server decides what this person can read |
| The texts of a case have words, and no lines of the code | Everybody in the workspace reads them |
| The changed lines are embedded, in an own table (`case_fixes`) | A question finds the case by what only the code says. Nothing that reads the passages of a case can show the code by mistake |
| Only the change, not the imported source code | The change is about the problem. Of a whole project, most functions are not, and there the assistant searches by names |
| The vector is made from the names, split into words, and the comments | The model knows words and not C |
| The words for the cause can be from a commit, not from the code | A change shows what is different, not what was wrong |

**Not built:** finding the change by the key of the ticket in the messages of the commits, when there is no link. Jira does not say in which repository it is. The web links of a ticket are at `/rest/api/2/issue/<key>/remotelink`, and need the token of a person for Jira. Its development panel has no public API. Pages of Confluence need an own access.

Workspace search, requirement validation, executable skills and automatic checks retain their local semantics. The assistant's knowledge search supplements local evidence with organization passages. Selected knowledge tags apply to shared search as well. Up to three external passages are appended after local hits. A shared case is a lead to verify on the current recording. The source workspace does not grant access to its recordings. No external embedding service or new environment variables are needed.

The policy is evaluated over tenant metadata at read time, and votes are added up in the database. PostgreSQL and SQLite perform exact vector search. Measured with PostgreSQL 16, 20,000 published entries of 100 workspaces, 100,000 passages and 30,000 votes, on 4 cores:

| Step | Before | Now |
|---|---|---|
| All entries that a person can see, when something has changed | 1.7 s | 1.1 s |
| The same, when nothing has changed | 1.7 s | 0.2 s |
| These and a search with the second model, for the first time | – | 1.4 s |
| The same search again | – | 0.25 s |
| One entry | 6 ms | 10 ms |

**What is kept, and why it cannot show what was withdrawn.** On PostgreSQL, `hub.catalog` first asks for a checksum of all rows that decide who can read what: entries, workspaces, owners, policy, checks, decisions, votes, results and opinions. It uses the same statements as the evaluation, so it cannot forget one. Only if the checksum is the same as before, the evaluated entries in memory are used. The checksum is made at each request, and again after an evaluation, in case something has changed meanwhile. The results of a search are kept under this checksum too, but not while a passage waits for its vector, or when the second model was too busy. No code that changes something has to know about it. SQLite always evaluates.

**Many searches at the same moment.** The passages that were found are loaded together, with one statement for the entries and one for the passages (`entries._loaded`). Before, each one had its own, about 200 in a search of the Knowledge Center, and now a search has 12 in all. Measured with 100 searches at once, 540 cases with passages of 1,200 letters, 4 processes of the API and all of it on 4 cores:

| 100 at once | Before | Now |
|---|---|---|
| Half of them have their answer after | 13 s | 1.5 s |
| The last one | 16 s | 6 s |
| Read again with the second model | 16 % | 6 % |
| Only by words, because the models seemed to be away | Some | None |

So few are read again because they all come within a few seconds, and each needs the second model for about 0.6 s. The others keep the order of the first search. `MODELS_AT_ONCE` lets more of them be read again. The first 100 after a restart still took 12 s. See [the search models](agent-platform.md#stage-3-the-search-models-once) for who waits for what.

The price is one evaluation after each change, 1.1 s with 20,000 entries. The time grows with the number of entries. Before introducing a materialized audience index or approximate vector search, measure again with real data.


## Storage and API contracts

| Resource | Responsibility |
|---|---|
| `knowledge.sharing` | Per-entry minimum restriction. A new entry is `local`. |
| `workspaces.hub_context` | Inherited labels, restriction, lock and revision. Moves with the source when handing over a personal workspace. |
| `hub_policies` | One versioned ruleset per Entra tenant, with the words of the administrators. A stale policy write returns HTTP 409. |
| `hub_decisions` | Administrator decision for the exact source and policy revision, with a reason. |
| `hub_checks` | What was found in a shared entry, for which text and which version of the rules. Can be deleted at any time: it is made again. |
| `hub_votes` | One mutable rating per user, revision and entry. |
| `fix_attempts` | What became of the fix in a workspace: the result, the conditions, and what was done instead, for one text of the entry. |
| `hub_opinions` | What an expert says about one text, and for which vehicles. |
| `experiences`, `experience_cases` | What several cases teach together, who has checked it, and which text of each case it is about. |
| `hub_pairs`, `hub_compared` | Pairs of cases about the same problem with the decision of a person, and which text of a case was compared with which model. Without the decisions, they can be deleted at any time. |
| `GET /api/v1/hub` | Paginated catalog, text and label filtering, scoped counts, current settings and administrator queue. Text search returns up to 50 ranked passages grouped by entry. |
| `GET /api/v1/hub/{id}` | Recheck visibility and read 50 passages at a time. Return up to eight related entries. |
| `PUT /api/v1/hub/context`, `/{id}/sharing` | Editors set local publication preferences. Only administrators control locked contexts. |
| `PUT /api/v1/hub/policy`, `/{id}/decision` | Administrators manage the tenant policy and publication decisions. |
| `PUT /api/v1/hub/{id}/vote` | Members record whether a published contribution helped. |
| `PUT /api/v1/hub/{id}/outcome` | Editors of another workspace record whether the fix helped there. `null` takes it back. |
| `PUT /api/v1/hub/experts`, `/{id}/opinion` | Administrators name the experts, and these check an entry that somebody else has written. |
| `GET`, `PUT /api/v1/hub/issues` | The problems that several cases are about. Experts and administrators decide. |
| `GET /api/v1/hub/insights` | The numbers of a workspace, or with `whole` of all teams, for administrators. |

## Deployment

The migration `0001_initial_schema` creates the whole database, so a server starts with an empty one. On PostgreSQL, it also creates the extension `vector`. Verify membership and the rules on a test workspace. Use a global rule with no conditions and mode review for a staged rollout. Test that a second workspace can read an approved entry and loses it on withdrawal.

## What is open

From the review of the engineering intelligence, with the state of each step:

| Step | State |
|---|---|
| Clarifying questions, facts and connections, contradictions | Built |
| Questions with known answers, by kind and language, and questions without an answer | Built, `tests/search_quality.py`. The questions and texts are invented. Graded questions of experts, of all product lines and buses, are missing |
| Search for confidential text before sharing | Built, see above |
| Tests that nothing gets out in any way | Built, `test_no_way_to_what_is_not_published` in `tests/test_hub.py` |
| Another limit for questions in other languages | Built, and measured above |
| Reading published cases by their ID | Built |
| Evidence before popularity, whether a fix has helped, and the check by an expert | Built, see above |
| A model that sorts the found passages again (cross-encoder) | Built and measured above |
| Keeping results of searches | Built for PostgreSQL, under a checksum of all that decides who can read what |
| Policy in the database | Partly. The rows that decide are compared in the database. The rules stay in Python, in one place, because a second version in SQL could differ from it |
| Typed graph with several steps | Built. The assistant gets two steps, of confirmed cases only |
| Grouping the same problem of several teams | Built and measured above, with invented cases |
| Numbers about diagnosis, reuse and gaps | Built |
| Learning the order | Tried, and not better for sure, so it is not used. `python -m app.benchmark_search` tries it again with own questions |
| Training a model | Not done. There are no 2,000 confirmed questions, and invented ones would teach the model how the author of the questions writes. `python -m app.benchmark_search` says when it makes sense to look at it again |
| Approximate vector search (HNSW) | Not needed so far: the exact search over 100,000 passages takes about 0.1 s |
