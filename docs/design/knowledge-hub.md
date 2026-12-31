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
  Index --> Rank[RRF and context]
  Rank --> Center[Knowledge Center]
  Rank --> Agent[Assistant search]
  Center --> Feedback[Revision-specific votes]
  Feedback --> Rank
```

An organization is the tenant of the source workspace owner. Only active members and administrators in that tenant participate. Visitors, skills, archived entries, trash and other tenants are excluded. Every entry is local until an editor opts in: rules, terms, cases and documents, also those that a click on an answer has made. Once shared, documents and machine-written cases await review. Raw files, chat, author identity, evidence objects and recording links stay on the original access path. Authors must keep confidential text out of shared titles, labels and passages, including pattern descriptions. The check below helps them, and does not replace them.

## Classification and policy

An entry inherits workspace labels and adds its domain, kind and tags. Use arbitrary paths such as customer=Acme, product=Commercial/Truck, component=Gateway or collection=Network. A parent matches descendants. Collections overlap. Changing workspace context applies to the entire source and also guides retrieval. Administrators can lock workspace labels and the minimum restriction. Use a locked workspace-only setting before importing sensitive material. A label supplied by an author is not proof of confidentiality clearance. Customer and domain are context, not automatic boundaries.

Each tenant has an ordered display of rules. All selectors in a rule must match. Across rules and source preferences the strictest effect wins (workspace only, review, organization). Mandatory review cannot be relaxed by a permissive rule. Administrators review the actual passage text. A decision binds to the entry revision, workspace context and policy version. Rejection blocks publication. A rejected entry goes back to review on edit even under the default policy. Changes require fresh evaluation. A new request checks current access before searching or reading a citation. Already delivered text, saved answers and in-flight calls cannot be recalled.

## Confidential text

`processing/sensitive.py` knows the rules, `services/publication.py` applies them to entries, and `hub.catalog` counts the result like any other restriction: the strictest one wins.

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

The related entries of the Knowledge Center still come from shared labels. **Connections** is the graph of a workspace, with the published entries that its members can see.

| Resource | Responsibility |
|---|---|
| `knowledge_extractions`, `knowledge_facts` | What was read from which source and when, and its facts. Can be deleted at any time: they are made again |
| `knowledge_conflicts` | Two entries with the words that do not fit, and the decision of a person |
| `GET /api/v1/graph`, `/thing`, `/related/{id}` | The points, one point with its connections and sources, and what is connected with an entry |
| `GET /api/v1/graph/conflicts`, `PUT /{id}`, `POST /compare` | The contradictions, a decision, and comparing all again. Only editors can change something |

## Retrieval and scaling

Words and meanings are ranked separately and put together by rank (RRF). Meaning counts three times, and the title of the entry is a part of each vector. Both were measured with `backend/tests/search_quality.py`: the right passage is among the first five for 80 % of 148 questions, and for 48 % only by words. No model is trained.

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
| The browser asks for each problem | It works with the own token of a person, and ends when the page is closed |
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
| All entries that a person can see | 1.7 s | 0.5 s |
| Search in them, by words and meaning | 1.3 s | 0.4 s |
| One entry | 6 ms | 10 ms |
| The vector of a question | 5 ms | 5 ms, and only once for the workspace and the organization |

The time grows with the number of entries. Before introducing a materialized audience index or approximate vector search, measure again with real data. Any future cache must include tenant, policy and source revisions and invalidate on trash, access changes and edits.


## Storage and API contracts

| Resource | Responsibility |
|---|---|
| `knowledge.sharing` | Per-entry minimum restriction. A new entry is `local`. |
| `workspaces.hub_context` | Inherited labels, restriction, lock and revision. Moves with the source when handing over a personal workspace. |
| `hub_policies` | One versioned ruleset per Entra tenant, with the words of the administrators. A stale policy write returns HTTP 409. |
| `hub_decisions` | Administrator decision for the exact source and policy revision, with a reason. |
| `hub_checks` | What was found in a shared entry, for which text and which version of the rules. Can be deleted at any time: it is made again. |
| `hub_votes` | One mutable rating per user, revision and entry. |
| `GET /api/v1/hub` | Paginated catalog, text and label filtering, scoped counts, current settings and administrator queue. Text search returns up to 50 ranked passages grouped by entry. |
| `GET /api/v1/hub/{id}` | Recheck visibility and read 50 passages at a time. Return up to eight related entries. |
| `PUT /api/v1/hub/context`, `/{id}/sharing` | Editors set local publication preferences. Only administrators control locked contexts. |
| `PUT /api/v1/hub/policy`, `/{id}/decision` | Administrators manage the tenant policy and publication decisions. |
| `PUT /api/v1/hub/{id}/vote` | Members record whether a published contribution helped. |

## Deployment

The migration `0001_initial_schema` creates the whole database, so a server starts with an empty one. `0002_publication_checks` adds the check for confidential text to an existing one. Entries that were shared before are checked by the job within minutes, and need an approval until then. On PostgreSQL it also creates the extension `vector`. Verify membership and the rules on a test workspace. Use a global rule with no conditions and mode review for a staged rollout. Test that a second workspace can read an approved entry and loses it on withdrawal.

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
| Evidence before popularity | Built for the number of confirmed recordings. Not built: whether a fix has helped, and the validation by an expert. Nobody enters either of them yet |
| A model that sorts the found passages again (cross-encoder) | Not measured. Its files have to come from a source that the build may use, and it has to be better on the questions above for its time on a CPU |
| Approximate vector search (HNSW) | Not needed so far: the exact search over 100,000 passages is not the slowest step |
| Keeping results of searches | Not built. A mistake would show what was withdrawn, and the measured gain would be small |
| Grouping the same problem of several teams, learning the order from votes, training a model | Not started. They need more real cases and votes than there are |
