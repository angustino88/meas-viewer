# Meadas Knowledge Platform — proposals for discussion

This English translation follows the three proposals in their original order. Each part retains its own numbering, examples and recommendations. The project owner and engineering team decide what to adopt. The proposed changes have not been implemented or approved.

- [Part A — Independent Knowledge Agent](#part-a)
- [Part B — Repository and local Docker deployment](#part-b)
- [Part C — Learning from confirmed issues](#part-c)

<a id="part-a"></a>

## Part A — Independent Knowledge Agent

Meadas could separate its knowledge base into an independent Knowledge Agent. I recommend this approach for a global engineering tool serving Passenger Car, Truck, Gateway, ADAS and other domains.

Three components have distinct roles.

- **Knowledge Base** stores knowledge.
- **Knowledge Service** handles search, indexing, management and permissions.
- **Knowledge Agent** reasons over knowledge, synthesizes findings, evaluates evidence and applies it.

### 1. Proposed architecture for Meadas

```mermaid
flowchart TD
    U[Engineer] --> O[Meadas Orchestrator]

    O --> A[Measurement Agent]
    O --> B[Diagnostic Agent]
    O --> C[Knowledge Agent]
    O --> D[Code Agent]
    O --> E[Report Agent]

    A --> K[Knowledge Service]
    B --> K
    C --> K
    D --> K
    E --> K

    K --> R[Hybrid Retrieval Engine]
    K --> G[Knowledge Governance]
    K --> L[Learning Pipeline]

    R --> V[(pgvector)]
    R --> F[(BM25)]
    R --> H[(Knowledge Graph)]

    L --> DB[(PostgreSQL)]
    G --> DB

    R --> EMB[Local Embedding]
```

All agents could share the same knowledge system without reimplementing search algorithms.

### 2. Comparison of approaches

| Criterion | Direct integration | Independent Knowledge Agent | Knowledge Service + Agent |
|---|---|---|---|
| Initial complexity | Low | Medium | Medium |
| Reusability | Low | High | Very high |
| Multi-domain support | Limited | Good | Very good |
| Multi-agent support | Limited | Good | Very good |
| LLM cost | Low | Higher | Flexible |
| Latency | Low | Higher | Flexible |
| Knowledge governance | Difficult to scale | Centralized | Centralized |
| Independent scaling | Low | High | High |
| Fit for Meadas | Short term | Good | **Recommended** |

### 3. Why have both a Knowledge Service and a Knowledge Agent?

Routing every query through an LLM adds latency and token costs. I propose two paths.

#### Path A — Direct retrieval

For simple questions or agents that need fast data access.

```text
Measurement Agent
       │
       ▼
Knowledge Service
       │
       ├── Local Embedding
       ├── pgvector
       ├── BM25
       └── RRF
       │
       ▼
Ranked Evidence
       │
       ▼
Measurement Agent
```

Retrieval needs no additional LLM call.

#### Path B — Intelligent retrieval

For complex problems that require reasoning across multiple sources.

```text
Diagnostic Agent
       │
       ▼
Knowledge Agent
       │
       ├── Understand intent
       ├── Decompose question
       ├── Expand query
       ├── Search multiple domains
       ├── Compare historical issues
       ├── Resolve conflicting evidence
       └── Evaluate confidence
       │
       ▼
Knowledge Service
       │
       ▼
Evidence + Analysis + Citations
```

The Knowledge Agent could search several times before returning a result.

### 4. Meadas example

A Truck engineer asks the following question.

> Why does the brake lamp remain ON after releasing the brake pedal?

| Agent | Responsibility |
|---|---|
| Orchestrator | Identify the request and coordinate the work |
| Measurement Agent | Analyze signals in the measurement |
| Diagnostic Agent | Check logic and possible causes |
| Knowledge Agent | Find similar issues across the organization |
| Report Agent | Summarize findings and evidence |

The Knowledge Agent could search several domains.

```text
Organization Knowledge
│
├── Passenger Car
│   └── Brake lamp stuck ON
│       └── Incorrect debounce configuration
│
├── Truck
│   └── Brake signal delayed
│       └── CAN timeout handling
│
├── Gateway
│   └── Signal remains at last valid value
│       └── Missing invalidation strategy
│
└── Common Engineering
    └── Automotive signal timeout patterns
```

This hypothetical example shows how Passenger Car experience could help Truck and Gateway engineers. The agent would assess similarity, software version, ECU, platform and actual evidence before suggesting a cause.

### 5. Proposed Knowledge Agent tools

The tools could be exposed through an API or an MCP server.

| Tool | Purpose |
|---|---|
| `search_knowledge` | Hybrid search |
| `find_similar_issues` | Find similar issues |
| `get_knowledge` | Read a knowledge entry in detail |
| `search_cross_domain` | Search across domains |
| `get_related_signals` | Find related signals |
| `get_root_causes` | Retrieve historical root causes |
| `get_known_solutions` | Retrieve confirmed solutions |
| `propose_knowledge` | Propose new knowledge |
| `submit_feedback` | Record feedback |
| `find_conflicts` | Detect conflicting knowledge |
| `find_duplicates` | Detect duplicate knowledge |
| `get_evidence` | Retrieve supporting evidence |

The Knowledge Service would enforce user permissions for approval and publication.

### 6. Sending data to the AI endpoint

The Knowledge Agent could share the existing AI endpoint.

```mermaid
sequenceDiagram
    participant U as User
    participant O as Orchestrator
    participant K as Knowledge Agent
    participant S as Knowledge Service
    participant D as Database
    participant AI as AI Endpoint

    U->>O: Ask question
    O->>K: Request investigation
    K->>S: Hybrid search
    S->>D: Retrieve authorized evidence
    D-->>S: Relevant documents
    S-->>K: Ranked results
    K->>AI: Question + selected evidence
    AI-->>K: Knowledge synthesis
    K-->>O: Findings + citations
    O-->>U: Final answer
```

Example data sent to the AI endpoint.

```json
{
  "question": "Why does the brake lamp remain ON?",
  "domain": "truck",
  "evidence": [
    {
      "id": "KB-1024",
      "domain": "passenger-car",
      "title": "Brake lamp debounce issue",
      "content": "Incorrect debounce configuration...",
      "status": "verified"
    },
    {
      "id": "KB-2048",
      "domain": "gateway",
      "title": "CAN signal timeout handling",
      "content": "The last valid value is retained...",
      "status": "approved"
    }
  ]
}
```

Only relevant text that passes access and data-sharing checks would be sent. Embedding stays local. The endpoint needs neither the vectors nor the entire database.

### 7. Can the Knowledge Agent learn?

I propose an asynchronous learning pipeline.

```mermaid
flowchart TD
    A[Engineer Analysis] --> B[Extract Knowledge]
    B --> C[Remove Sensitive Data]
    C --> D[Duplicate Detection]
    D --> E[Conflict Detection]
    E --> F[Quality Assessment]

    F --> G{Publication Policy}

    G -->|Low Risk| H[Auto Publish]
    G -->|Review Required| I[Expert Review]
    G -->|Insufficient Evidence| J[Draft]

    I -->|Approved| H

    H --> K[Shared Knowledge Base]
    K --> L[Embedding and Indexing]
    L --> M[All Authorized Agents]

    M --> N[Usage and Feedback]
    N --> F
```

#### Proposed knowledge confidence levels

| Level | Classification | Meaning |
|---|---|---|
| L0 | Raw Observation | Initial observation |
| L1 | Extracted | Knowledge extracted by AI |
| L2 | Proposed | Proposed knowledge |
| L3 | Validated | Knowledge that has been checked |
| L4 | Expert Approved | Approved by an expert |
| L5 | Organization Standard | Official organizational standard |

Each successful investigation could contribute shared knowledge under organizational policy without fine-tuning the LLM.

### 8. Is a microservice needed immediately?

I recommend separating responsibilities first. Deployment could be split later when needed.

```text
meadas/
│
├── agents/
│   ├── orchestrator/
│   ├── measurement/
│   ├── diagnostic/
│   ├── knowledge/
│   └── reporting/
│
├── knowledge/
│   ├── contracts/
│   ├── retrieval/
│   │   ├── embedding/
│   │   ├── vector/
│   │   ├── bm25/
│   │   ├── fusion/
│   │   └── reranking/
│   │
│   ├── ingestion/
│   ├── governance/
│   ├── learning/
│   ├── graph/
│   └── evaluation/
│
├── infrastructure/
│   ├── database/
│   ├── cache/
│   └── ai-provider/
│
└── interfaces/
    ├── rest/
    └── mcp/
```

This is a proposed module layout. The repository has a different structure today.

### 9. Proposed roadmap

| Phase | Work | Priority |
|---|---|---|
| 1 | Separate the Knowledge Service and define its interface | P0 |
| 2 | Encapsulate Local Embedding + pgvector + BM25 + RRF | P0 |
| 3 | Build an independent Knowledge Agent | P0 |
| 4 | Cross-domain retrieval and governance | P0 |
| 5 | Knowledge contribution and learning pipeline | P1 |
| 6 | Reranking and retrieval evaluation | P1 |
| 7 | MCP server for other applications | P1 |
| 8 | Knowledge Graph and multi-hop reasoning | P2 |
| 9 | Extract a microservice when scaling requires it | P2 |

### 10. Long-term direction

The Meadas Knowledge Base could become a platform shared by the entire engineering organization.

```text
              Engineering Knowledge Platform
                          │
                    REST API / MCP
                          │
        ┌─────────┬───────┴───────┬─────────┐
        │         │               │         │
     Meadas    VS Code         Web Chat   CI/CD
        │         │               │         │
        └─────────┴───────┬───────┴─────────┘
                          │
                   Knowledge Service
                          │
                 Shared Intelligence
```

**My recommendation for Meadas is a modular monolith with an independent Knowledge Agent, a shared Knowledge Service and MCP-ready interfaces.** This approach could retain hybrid search, share PostgreSQL and the AI endpoint, avoid additional mandatory `.env` variables and support a future multi-agent system.

<a id="part-b"></a>

## Part B — Repository and local Docker deployment

Meadas and the Knowledge Agent can run on the same local machine, even with separate Git repositories and independent Docker containers. The following observations refer to the reviewed `feature/hybrid-knowledge-search` branch.

### 1. Current Meadas Docker setup

```text
meas-viewer/
├── backend/
├── frontend/
├── infra/
├── docs/
├── docker-compose.dev.yml
├── docker-compose.prod.yml
└── docker-compose.loadtest.yml
```

| Existing service | Function |
|---|---|
| `web` | Frontend |
| `backend` | Backend API |
| `worker-heavy` | Heavy measurement processing |
| `worker-light` | Background processing |
| `beat` | Scheduled tasks |
| `redis` | Queue and cache |
| `postgres` | PostgreSQL 18 + pgvector |
| `migrate` | Database migration |
| `backup` | Database backup |
| `restore` | Database restore |

The backend currently integrates knowledge through these files.

```text
backend/app/
├── api/v1/knowledge.py
├── processing/embedding.py
├── services/hybrid.py
└── services/knowledge.py
```

The proposed separation could reuse this infrastructure.

### 2. Three repository options

#### Option A — One repo, one backend

```text
meas-viewer/
├── backend/
│   ├── measurement/
│   ├── agents/
│   └── knowledge/
├── frontend/
└── docker-compose.dev.yml
```

This option is closest to the current design. It simplifies development and debugging with little overhead. Releasing Knowledge independently for other applications would be harder.

#### Option B — One repo, multiple Docker services

```text
meas-viewer/
├── backend/
├── frontend/
├── knowledge/
│   ├── api/
│   ├── agents/
│   ├── retrieval/
│   ├── embedding/
│   ├── governance/
│   ├── learning/
│   ├── migrations/
│   └── tests/
├── shared/
│   └── contracts/
├── infra/
│   ├── backend.Dockerfile
│   ├── knowledge.Dockerfile
│   └── web.Dockerfile
├── docker-compose.dev.yml
└── docker-compose.prod.yml
```

Each service would have its own Docker container in one Git repository. **I recommend this option for the current stage of Meadas.**

#### Option C — Multiple repos, multiple Docker services

```text
workspace/
│
├── meas-viewer/                 Git repository 1
│   ├── backend/
│   └── frontend/
│
├── engineering-knowledge/       Git repository 2
│   ├── agents/
│   ├── retrieval/
│   ├── governance/
│   └── Dockerfile
│
└── engineering-platform/        Git repository 3
    ├── docker-compose.yml
    └── infrastructure/
```

This could suit an independent Knowledge Platform developed by several teams and used by several applications. All three repositories can still run on one machine.

### 3. Comparison

| Criterion | Option A | Option B | Option C |
|---|---|---|---|
| Git repositories | 1 | 1 | 2–3 |
| Separate Docker container for Knowledge | No | Yes | Yes |
| Run on one PC | Yes | Yes | Yes |
| Shared PostgreSQL | Yes | Yes | Yes |
| Shared Redis | Yes | Yes | Yes |
| Shared AI endpoint | Yes | Yes | Yes |
| Independent Knowledge deployment | No | Yes | Yes |
| Independent scaling | No | Yes | Yes |
| Independent version management | Limited | Possible | Good |
| DevOps complexity | Low | Medium | High |
| Fit for Meadas | Reasonable | **Best current fit** | Long term |

### 4. Proposed Docker architecture

All local components could run on one machine.

```mermaid
flowchart TB
    subgraph PC["Local PC / Engineering Server"]
        subgraph Docker["Docker Compose Network"]
            WEB["Frontend<br/>Port 8080"]
            BE["Meadas Backend"]
            KA["Knowledge Service + Agent<br/>Port 8100"]
            KW["Knowledge Worker"]
            WH["Worker Heavy"]
            WL["Worker Light"]
            BT["Celery Beat"]
            PG[("PostgreSQL 18<br/>pgvector")]
            RD[("Redis")]
            EM["Local Embedding Model"]

            WEB --> BE
            BE --> KA
            BE --> WH
            BE --> WL
            KA --> EM
            KA --> PG
            KA --> RD
            KW --> PG
            KW --> RD
            KW --> EM
            BE --> PG
            BE --> RD
            BT --> RD
        end
    end

    BE --> AI["Enterprise AI Endpoint"]
    KA --> AI
```

Separating background processing would add two services.

- `knowledge` would provide the Knowledge API, Agent and Hybrid Retrieval.
- `knowledge-worker` would handle indexing, embedding, consolidation and learning.

An initial deployment could add only `knowledge` and reuse an existing worker if compatible.

### 5. Docker Compose example

Proposed additions to the current Compose configuration.

```yaml
services:
  knowledge:
    image: meadas-knowledge
    build:
      context: .
      dockerfile: infra/knowledge.Dockerfile

    restart: unless-stopped

    expose:
      - "8100"

    depends_on:
      - postgres
      - redis

    volumes:
      - embedding-models:/app/models

    mem_limit: 3g

  knowledge-worker:
    image: meadas-knowledge

    command:
      - python
      - -m
      - celery
      - -A
      - knowledge.celery_app
      - worker
      - -Q
      - knowledge
      - -c
      - "1"

    restart: unless-stopped

    depends_on:
      - postgres
      - redis

    volumes:
      - embedding-models:/app/models

    mem_limit: 2g

volumes:
  embedding-models:
```

This architectural example still needs an entrypoint, connection configuration, migrations and health checks for implementation. After integration, one command could start the services together.

```bash
docker compose up --build -d
```

#### How containers communicate

Docker Compose provides internal DNS.

| Service | Proposed internal address |
|---|---|
| Knowledge API | `http://knowledge:8100` |
| PostgreSQL | `postgres:5432` |
| Redis | `redis:6379` |

Example backend request.

```python
response = await client.post(
    "http://knowledge:8100/v1/search",
    json={
        "query": "Brake lamp remains ON",
        "domain": "truck",
        "top_k": 10,
    },
)
```

The application could use this default address without adding mandatory `.env` variables. The Knowledge API could stay inside the Docker network. Service authentication and access checks would still be necessary.

### 6. Are two PostgreSQL databases necessary?

For the initial stage, I recommend **one PostgreSQL container, one database and separate schemas**.

```text
PostgreSQL 18
│
└── meadas
    │
    ├── public
    │   ├── users
    │   ├── workspaces
    │   ├── measurements
    │   └── recordings
    │
    ├── knowledge
    │   ├── documents
    │   ├── chunks
    │   ├── embeddings
    │   ├── issues
    │   ├── solutions
    │   ├── relationships
    │   └── domains
    │
    ├── governance
    │   ├── approvals
    │   ├── policies
    │   └── audit_logs
    │
    └── learning
        ├── feedback
        ├── observations
        ├── contributions
        └── evaluations
```

This is a proposed target schema.

| Option | Resources | Isolation | Suggested use |
|---|---|---|---|
| Shared database and schema | Low | Low | Current setup |
| Shared database, separate schemas | Low | Reasonable with correct permissions | **Initial stage** |
| Shared PostgreSQL, separate databases | Low | Good | Expansion |
| Separate PostgreSQL container | Higher | High | Independent operation |
| Separate database server | High | Very high | Large scale |

Each service should own its schema, migrations and database role. The backend could use the Knowledge API to avoid direct dependencies on tables. This would simplify moving the Knowledge Database to another server later.

### 7. Local machine requirements

The README describes a 64 GB PC with at least eight CPU cores and a reduced configuration for 48 GB machines. Local embedding with an external AI endpoint would require substantially fewer resources than hosting a full generative LLM locally.

#### Estimated additional resources

| Component | Estimated RAM |
|---|---:|
| Knowledge API | 300–700 MB |
| Local Embedding Model | 300 MB–1 GB |
| Hybrid Retrieval | 100–500 MB |
| Knowledge Worker | 300 MB–1 GB |
| Additional model if the worker loads its own copy | 300 MB–1 GB |
| **Estimated total** | **Approximately 1–5 GB** |

These are design estimates without a repository benchmark. PostgreSQL index and cache memory also depend on data volume. A shared volume avoids repeat model downloads, while separate processes may each hold a copy in RAM.

#### Suggested PC configurations

| PC configuration | Expected use |
|---|---|
| 16 GB RAM | Light development with substantial reductions in workers and memory limits |
| 32 GB RAM | Development with resource tuning |
| 48 GB RAM | Combined deployment with an adjusted memory budget |
| 64 GB RAM | Recommended for Meadas + Knowledge |
| 128 GB RAM | Better suited to multiple users and large workloads |

A small local embedding model can run on CPU without a dedicated GPU. The current container limits already total about 56 GB on a 64 GB host. Memory would need to be reallocated before adding services.

### 8. Separating Git repositories later

The design could support two modes from the beginning.

#### Current stage — Build from source

```yaml
knowledge:
  build:
    context: ./knowledge
    dockerfile: Dockerfile
```

#### Future stage — Use a separate Docker image

```yaml
knowledge:
  image: ghcr.io/company/engineering-knowledge:1.0.0
```

Meadas would only need the Knowledge Service API contract.

```text
Meadas Repository
       │
       │ REST API / MCP
       ▼
Knowledge Docker Image
       │
       ▼
Knowledge Database
```

The Knowledge team could release versions independently.

```text
engineering-knowledge:1.0.0
engineering-knowledge:1.1.0
engineering-knowledge:1.2.0
```

Meadas could continue using a tested, compatible release.

### 9. Long-term multi-domain architecture

As the organization grows, the Knowledge Service could move to a central server.

```mermaid
flowchart TB
    subgraph Local1["Passenger Car Team"]
        P[Meadas Instance A]
    end

    subgraph Local2["Truck Team"]
        T[Meadas Instance B]
    end

    subgraph Local3["Gateway Team"]
        G[Meadas Instance C]
    end

    subgraph Central["Central Engineering Knowledge Platform"]
        K[Knowledge API and Agent]
        H[Hybrid Search]
        L[Learning Pipeline]
        V[(PostgreSQL + pgvector)]
        A[Approval and Governance]

        K --> H
        K --> L
        K --> A
        H --> V
        L --> V
    end

    P --> K
    T --> K
    G --> K
```

Separate local databases for individual engineers would fragment knowledge. Organization-wide learning would require a shared Knowledge Platform or a governed synchronization mechanism.

### 10. Conclusion and recommendation

| Component | Recommendation |
|---|---|
| Repository | Monorepo |
| Docker | Independent containers |
| Deployment | Docker Compose |
| Host | One shared local machine |
| Database | Shared PostgreSQL 18 |
| Database isolation | Separate schemas and roles |
| Vector database | Existing pgvector |
| Embedding | Local CPU |
| Search | BM25 + Vector + RRF |
| Background jobs | Existing Celery + Redis |
| AI endpoint | Shared |
| Communication | Internal REST API |
| Future integration | MCP |
| Additional mandatory `.env` variables | None |
| Kubernetes | No current need |

**One repo, one machine, one Docker Compose project, one PostgreSQL instance and multiple independent services.** I recommend this balance of operating cost, maintainability and future independence for the Knowledge Platform.

<a id="part-c"></a>

## Part C — Learning from confirmed issues

I consider this the most important step toward an Engineering Intelligence system that learns from the organization's practical experience. Each issue with an engineer-confirmed cause and successful solution should become a valuable source of evidence for later analyses.

I propose combining **Case-Based Reasoning (CBR), RAG and a Continuous Learning Pipeline**.

### 1. How would Meadas learn?

Consider an engineer investigating this issue.

```text
Issue: Brake lamp remains ON
Domain: Truck
ECU: BCM
Software: SW_2.4.1

Root cause:
CAN timeout handling retains the last valid value.

Solution:
Reset the signal to default after timeout.

Verification:
Passed regression test.

Status: CONFIRMED
```

Engineer confirmation would automatically trigger the learning pipeline.

```mermaid
flowchart TD
    A[Engineer investigates issue] --> B[AI suggests root cause]
    B --> C[Engineer verifies solution]
    C --> D{Issue confirmed?}

    D -->|No| E[Store feedback]
    D -->|Yes| F[Learning Pipeline]

    F --> G[Extract structured knowledge]
    G --> H[Remove sensitive information]
    H --> I[Detect duplicates]
    I --> J[Detect conflicting knowledge]
    J --> K[Evaluate evidence]

    K --> L{Publication policy}
    L -->|Automatic| M[Shared Knowledge Base]
    L -->|Approval required| N[Expert Review]
    N -->|Approved| M

    M --> O[Generate Embeddings]
    O --> P[Update Search Index]
    P --> Q[Available to Agents]
```

When another engineer encounters a similar problem, Meadas could retrieve the confirmed experience.

### 2. Storing more than issue text

I propose storing the original content, structured data, embeddings and relationships between entities together.

Example Engineering Case.

```json
{
  "case_id": "CASE-00128",
  "title": "Brake lamp remains ON",
  "domain": "truck",
  "customer": "customer_a",
  "platform": "platform_x",
  "ecu": "BCM",
  "software_version": "2.4.1",
  "symptoms": [
    "Brake lamp remains ON",
    "Brake pedal released"
  ],
  "signals": [
    "BrakePedalStatus",
    "BrakeLampRequest",
    "CANTimeout"
  ],
  "root_cause": {
    "category": "communication",
    "description": "Last valid value retained after CAN timeout"
  },
  "solution": {
    "description": "Reset signal after timeout",
    "verified": true
  },
  "evidence": [
    "measurement_reference",
    "regression_test_reference"
  ],
  "status": "confirmed",
  "publication_status": "approved",
  "visibility": "organization",
  "confirmed_by": "engineer_id"
}
```

These data are illustrative. Customer and evidence fields would follow the organization's sharing policy.

| Question | Technique |
|---|---|
| Have we seen a similar issue? | Vector Search |
| Which issues involve `BrakeLampRequest`? | BM25 |
| Which faults occurred on BCM version 2.4? | Metadata Filtering |
| Which ECU is related to this signal? | Knowledge Graph |
| Which solution has the most confirmations? | Statistical Analysis |
| Are there similar issues in Passenger Car? | Cross-domain Retrieval |
| Which solution best fits the current measurement? | Case-Based Reasoning |

### 3. Case-Based Reasoning — learning from issues

CBR is well suited to engineering and troubleshooting. It has four steps.

```mermaid
flowchart LR
    A[Retrieve] --> B[Reuse]
    B --> C[Revise]
    C --> D[Retain]
    D --> A
```

| Step | Meadas activity |
|---|---|
| Retrieve | Find similar historical issues |
| Reuse | Suggest causes and solutions from earlier issues |
| Revise | Verify against measurements and engineer feedback |
| Retain | Store newly confirmed experience |

```text
2025 — Passenger Car
Issue confirmed
Root cause: CAN timeout
Solution: Reset signal after timeout
            │
            ▼
2026 — Truck
Similar symptom detected
AI retrieves previous confirmed case
Engineer verifies applicability
Solution confirmed
            │
            ▼
2026 — Gateway
Similar pattern detected
AI retrieves both confirmed cases
```

The system would accumulate experience with each resolved problem.

### 4. Which engineer actions should contribute to learning?

I propose structured feedback events.

| Action | Learning value |
|---|---|
| 👍 Helpful | Positive feedback, weak evidence |
| 👎 Incorrect | Record an unsuitable suggestion |
| Confirm Root Cause | Confirm the cause |
| Confirm Solution | Confirm the solution |
| Correct AI Answer | Store expert corrections |
| Regression Passed | Record evidence of successful testing |
| Issue Reopened | Reassess confidence |
| Solution Failed | Record the conditions under which the solution failed |
| Duplicate Issue | Link to an existing case |
| Expert Approved | Approve knowledge |
| Obsolete | Mark knowledge as no longer applicable |

**Confirm Root Cause and Confirm Solution should be separate actions.** An engineer may identify the correct cause before finding an effective fix.

### 5. Confidence levels

I propose an evidence level for each technical conclusion.

| Level | Status | Illustrative priority score |
|---|---|---:|
| L0 | AI Generated | 0.10 |
| L1 | Engineer Observation | 0.30 |
| L2 | Root Cause Confirmed | 0.60 |
| L3 | Solution Verified | 0.80 |
| L4 | Independently Reproduced | 0.90 |
| L5 | Expert Validated Standard | 1.00 |

These scores illustrate ranking. They have no calibration as probabilities. A reranking step after RRF could use the following example.

```text
Final Ranking =
    40% Hybrid Search Relevance
  + 20% Evidence Quality
  + 15% Context Compatibility
  + 10% Verified Success History
  + 10% Version Compatibility
  +  5% Freshness
```

The weights need evaluation on a real benchmark. A confirmed Passenger Car issue may have limited applicability to Truck. The agent should check applicability before making a recommendation.

### 6. Learning from failed solutions

Failed attempts can also provide valuable knowledge.

```text
Issue: Intermittent CAN signal loss

Attempt 1:
Increase debounce time
Result: FAILED

Attempt 2:
Increase timeout threshold
Result: FAILED

Attempt 3:
Correct gateway routing configuration
Result: SUCCESS
```

A future Meadas analysis could give the following response.

> Three similar historical cases were found. Increasing debounce time did not resolve the issue in two comparable cases. Gateway routing configuration was identified as the confirmed root cause in those cases.

Engineers could avoid repeating failed experiments under the same conditions.

### 7. Should there be a separate Learning Agent?

Yes. I propose three roles within the Knowledge Platform.

| Component | Responsibility |
|---|---|
| Knowledge Agent | Search, synthesize and reason |
| Learning Agent | Extract, normalize and accumulate experience |
| Governance Service | Control access, quality and approval |

```mermaid
flowchart TB
    subgraph Meadas
        MA[Measurement Agent]
        DA[Diagnostic Agent]
        UI[Engineer Feedback]
    end

    subgraph KnowledgePlatform["Engineering Knowledge Platform"]
        KA[Knowledge Agent]
        LA[Learning Agent]
        GS[Governance Service]
        RE[Hybrid Retrieval Engine]
        CC[Case Consolidation]
    end

    subgraph Storage
        DB[(PostgreSQL)]
        VE[(pgvector)]
        KG[(Knowledge Graph)]
    end

    MA --> KA
    DA --> KA
    UI --> LA

    LA --> CC
    CC --> GS
    GS --> DB

    KA --> RE
    RE --> DB
    RE --> VE
    RE --> KG

    DB --> LA
```

The Learning Agent could run asynchronously in `knowledge-worker` using the existing Celery and Redis infrastructure. Multiple agents can share a container.

### 8. Proposed database tables

```text
knowledge/
├── cases
├── case_symptoms
├── case_root_causes
├── case_solutions
├── case_evidence
├── case_attempts
├── case_relationships
├── case_versions
├── documents
├── chunks
└── embeddings

learning/
├── feedback_events
├── confirmations
├── corrections
├── learning_jobs
├── solution_outcomes
├── knowledge_candidates
├── duplicate_candidates
└── evaluation_results

governance/
├── approval_requests
├── publication_policies
├── access_policies
└── audit_logs
```

Each case should retain its change history, provenance and confirming engineer so incorrect knowledge can be traced or withdrawn.

### 9. Automatically consolidating issues into shared knowledge

**Knowledge Consolidation** could turn several confirmed cases into a shared engineering pattern.

| Case | Domain | Root cause |
|---|---|---|
| CASE-001 | Passenger Car | CAN timeout |
| CASE-002 | Truck | CAN timeout |
| CASE-003 | Gateway | CAN timeout |
| CASE-004 | Passenger Car | CAN timeout |
| CASE-005 | Truck | CAN timeout |

The Learning Agent could propose this pattern.

```text
Pattern: Stale signal after communication timeout

Applicable domains:
- Passenger Car
- Truck
- Gateway

Common symptoms:
- Signal remains unchanged
- Unexpected actuator state
- Missing invalidation

Recommended investigation:
1. Check message reception.
2. Check timeout configuration.
3. Check last valid value handling.
4. Check signal invalidation strategy.

Supporting evidence:
- 5 confirmed cases
- 3 engineering domains

Status:
Pending expert approval
```

The proposed knowledge hierarchy would turn individual experience into shared organizational knowledge.

```text
Organization Engineering Standards
                ▲
                │
      Cross-domain Patterns
                ▲
                │
       Domain Knowledge
                ▲
                │
        Confirmed Cases
                ▲
                │
      Individual Analysis
                ▲
                │
       Raw Measurements
```

### 10. Is AI fine-tuning necessary?

The initial stage could proceed without fine-tuning.

| Technique | Purpose | Priority |
|---|---|---|
| RAG | Retrieve new knowledge | P0 |
| Case-Based Reasoning | Learn from resolved issues | P0 |
| Feedback Learning | Learn from confirmations and corrections | P0 |
| Evidence-based Ranking | Prioritize reliable knowledge | P0 |
| Knowledge Consolidation | Synthesize experience | P1 |
| Knowledge Graph | Connect causes and entities | P1 |
| Learning to Rank | Optimize result ordering using feedback | P2 |
| Fine-tuning | Adjust model behavior | P3 |

Meadas could use confirmed knowledge as soon as required review and indexing are complete. Model weights would remain unchanged while data, retrieval and ranking improve. The AI endpoint would need no retraining.

### 11. Safeguards against learning incorrect information

- AI must never confirm its own answers.
- Distinguish confirmed knowledge from hypotheses.
- Track technical confirmation and permission to share separately.
- Count duplicate reports of the same issue as one source of evidence.
- Reassess related knowledge when an issue reopens.
- Recheck applicability when software versions change.
- Keep major conclusions traceable to supporting evidence.
- Never automatically promote one customer's experience to an organization-wide standard.

### 12. Final Docker architecture I recommend

```text
Meadas Monorepo
│
├── web
├── backend
│   ├── Measurement Agent
│   ├── Diagnostic Agent
│   └── Orchestrator
│
├── knowledge
│   ├── Knowledge Agent
│   ├── Hybrid Search
│   ├── Case-Based Reasoning
│   └── Governance
│
├── knowledge-worker
│   ├── Learning Agent
│   ├── Embedding
│   ├── Deduplication
│   ├── Knowledge Consolidation
│   └── Confidence Evaluation
│
├── worker-heavy
├── worker-light
├── beat
├── redis
└── postgres + pgvector
```

The services could run on one local machine, share the existing AI endpoint and require no additional mandatory `.env` variables.

**My long-term goal for Meadas is that every successfully resolved issue helps other engineers solve problems faster.**

I would prioritize **Confirmed Issue Learning + Case-Based Reasoning + Knowledge Consolidation** before investing in a complex Knowledge Graph or LLM fine-tuning.
