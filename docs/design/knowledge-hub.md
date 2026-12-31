# Organization knowledge architecture

## Ownership and publication

A workspace owns the editable source, its recordings, and its local access list. The Knowledge Center is a live projection of published passages across the Entra tenant. One entry has one index and one set of embeddings. Removing the source removes its publication. The existing workspace API is never used to read another team's private details.

```mermaid
flowchart LR
  Engineer --> Case[Confirmed cause or authored knowledge]
  Case --> Source[(Workspace knowledge)]
  Source --> Index[BM25 and local E5]
  Source --> Policy{Tenant and publication rules}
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

An organization is the tenant of the source workspace owner. Only active members and administrators in that tenant participate. Visitors, skills, archived entries, trash and other tenants are excluded. Every entry is local until an editor opts in: rules, terms, cases and documents, also those that a click on an answer has made. Once shared, documents and machine-written cases await review. Raw files, chat, author identity, evidence objects and recording links stay on the original access path. Authors must keep confidential text out of shared titles, labels and passages, including pattern descriptions.

## Classification and policy

An entry inherits workspace labels and adds its domain, kind and tags. Use arbitrary paths such as customer=Acme, product=Commercial/Truck, component=Gateway or collection=Network. A parent matches descendants. Collections overlap. Changing workspace context applies to the entire source and also guides retrieval. Administrators can lock workspace labels and the minimum restriction. Use a locked workspace-only setting before importing sensitive material. A label supplied by an author is not proof of confidentiality clearance. Customer and domain are context, not automatic boundaries.

Each tenant has an ordered display of rules. All selectors in a rule must match. Across rules and source preferences the strictest effect wins (workspace only, review, organization). Mandatory review cannot be relaxed by a permissive rule. Administrators review the actual passage text. A decision binds to the entry revision, workspace context and policy version. Rejection blocks publication. A rejected entry goes back to review on edit even under the default policy. Changes require fresh evaluation. A new request checks current access before searching or reading a citation. Already delivered text, saved answers and in-flight calls cannot be recalled.

## Learning and trust

An engineer confirming a cause uses the existing case workflow. Symptoms, causes, ruled-out explanations, fixes, lessons and patterns become searchable experiences. A background writer may complete a case. Unchecked text is marked and requires review. No automatic publication of raw analysis sessions. Publication review and technical validation are separate. Each member can report one outcome per entry revision. Useful and unsuccessful outcomes are counted separately. They inform ranking and expose conflicting results, never certify a root cause or retrain a model. The confirmed flag requires a linked analysis with an engineer-confirmed cause. Standard tests and outdated archived analyses do not count.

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

Words and meanings are ranked separately and put together by rank (RRF). Meaning counts three times, and the title of the entry is a part of each vector. Both were measured with `backend/tests/search_quality.py`: the right passage is among the first five for 78 % of 148 questions, and for 49 % only by words. No model is trained. An export of Jira tickets is a document whose chapters are tickets (`ticket_export.py`), so that old problems can be found from the first day.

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

The first implementation evaluates policy over tenant metadata at read time. PostgreSQL and SQLite perform exact vector search. For larger installations measure catalog latency, retrieval recall and memory before introducing a materialized audience index or approximate vector search. Any future cache must include tenant, policy and source revisions and invalidate on trash, access changes and edits.


## Storage and API contracts

| Resource | Responsibility |
|---|---|
| `knowledge.sharing` | Per-entry minimum restriction. A new entry is `local`. |
| `workspaces.hub_context` | Inherited labels, restriction, lock and revision. Moves with the source when handing over a personal workspace. |
| `hub_policies` | One versioned ruleset per Entra tenant. A stale policy write returns HTTP 409. |
| `hub_decisions` | Administrator decision for the exact source and policy revision. |
| `hub_votes` | One mutable rating per user, revision and entry. |
| `GET /api/v1/hub` | Paginated catalog, text and label filtering, scoped counts, current settings and administrator queue. Text search returns up to 50 ranked passages grouped by entry. |
| `GET /api/v1/hub/{id}` | Recheck visibility and read 50 passages at a time. Return up to eight related entries. |
| `PUT /api/v1/hub/context`, `/{id}/sharing` | Editors set local publication preferences. Only administrators control locked contexts. |
| `PUT /api/v1/hub/policy`, `/{id}/decision` | Administrators manage the tenant policy and publication decisions. |
| `PUT /api/v1/hub/{id}/vote` | Members record whether a published contribution helped. |

## Deployment

One migration, `0001_initial_schema`, creates the whole database, so a server starts with an empty one. On PostgreSQL it also creates the extension `vector`. Verify membership and the rules on a test workspace. Use a global rule with no conditions and mode review for a staged rollout. Test that a second workspace can read an approved entry and loses it on withdrawal.
