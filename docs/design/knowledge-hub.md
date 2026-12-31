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

An organization is the tenant of the source workspace owner. Only active members and administrators in that tenant participate. Visitors, skills, archived entries, trash and other tenants are excluded. Documents and machine-written cases await review. New human-authored rules, terms and cases participate by default. Existing entries remain local until an editor opts in. Raw files, chat, author identity, evidence objects and recording links stay on the original access path. Authors must keep confidential text out of shared titles, labels and passages, including pattern descriptions.

## Classification and policy

An entry inherits workspace labels and adds its domain, kind and tags. Use arbitrary paths such as customer=Acme, product=Commercial/Truck, component=Gateway or collection=Network. A parent matches descendants. Collections overlap. Changing workspace context applies to the entire source and also guides retrieval. Administrators can lock workspace labels and the minimum restriction. Use a locked workspace-only setting before importing sensitive material. A label supplied by an author is not proof of confidentiality clearance. Customer and domain are context, not automatic boundaries.

Each tenant has an ordered display of rules. All selectors in a rule must match. Across rules and source preferences the strictest effect wins (workspace only, review, organization). Mandatory review cannot be relaxed by a permissive rule. Administrators review the actual passage text. A decision binds to the entry revision, workspace context and policy version. Rejection blocks publication. A rejected entry goes back to review on edit even under the default policy. Changes require fresh evaluation. A new request checks current access before searching or reading a citation. Already delivered text, saved answers and in-flight calls cannot be recalled.

## Learning and trust

An engineer confirming a cause uses the existing case workflow. Symptoms, causes, ruled-out explanations, fixes, lessons and patterns become searchable experiences. A background writer may complete a case. Unchecked text is marked and requires review. No automatic publication of raw analysis sessions. Publication review and technical validation are separate. Each member can report one outcome per entry revision. Useful and unsuccessful outcomes are counted separately. They inform ranking and expose conflicting results, never certify a root cause or retrain a model. The confirmed flag requires a linked analysis with an engineer-confirmed cause. Standard tests and outdated archived analyses do not count.

The graph is computed from shared classification paths. Edges connect visible entries through common labels. Unpublishing a node removes it from the next traversal. Dashboard counts cover the eligible catalog and the outcomes reported for its current revisions. These are not estimates of engineering productivity or diagnostic accuracy.

## Retrieval and scaling

Workspace search, requirement validation, executable skills and automatic checks retain their local semantics. The assistant's knowledge search supplements local evidence with organization passages. Selected knowledge tags apply to shared search as well. Up to three external passages are appended after local hits. A shared case is a lead to verify on the current recording. The source workspace does not grant access to its recordings. No external embedding service or new environment variables are needed.

The first implementation evaluates policy over tenant metadata at read time. PostgreSQL and SQLite perform exact vector search. For larger installations measure catalog latency, retrieval recall and memory before introducing a materialized audience index or approximate vector search. Any future cache must include tenant, policy and source revisions and invalidate on trash, access changes and edits.


## Storage and API contracts

| Resource | Responsibility |
|---|---|
| `knowledge.sharing` | Per-entry minimum restriction. Null is local for pre-migration rows. |
| `workspaces.hub_context` | Inherited labels, restriction, lock and revision. Moves with the source when handing over a personal workspace. |
| `hub_policies` | One versioned ruleset per Entra tenant. A stale policy write returns HTTP 409. |
| `hub_decisions` | Administrator decision for the exact source and policy revision. |
| `hub_votes` | One mutable rating per user, revision and entry. |
| `GET /api/v1/hub` | Paginated catalog, text and label filtering, scoped counts, current settings and administrator queue. Text search returns up to 50 ranked passages grouped by entry. |
| `GET /api/v1/hub/{id}` | Recheck visibility and read 50 passages at a time. Return up to eight related entries. |
| `PUT /api/v1/hub/context`, `/{id}/sharing` | Editors set local publication preferences. Only administrators control locked contexts. |
| `PUT /api/v1/hub/policy`, `/{id}/decision` | Administrators manage the tenant policy and publication decisions. |
| `PUT /api/v1/hub/{id}/vote` | Members record whether a published contribution helped. |

## Deployment and rollback

Back up the database and apply Alembic through 0014 before starting updated workers and servers. Verify membership and the rules on a test workspace. Use a global rule with no conditions and mode review for a staged rollout. Test that a second workspace can read an approved entry and loses it on withdrawal. Returning to 0013 removes sharing configuration, decisions and votes, while keeping the original workspace knowledge. Stop writers before downgrading.
