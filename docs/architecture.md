# standin — Architecture v1.3

2026-12-25 · Sitki

## 1. Introduction

This version (1.3) sets out how standin is built to meet requirements v1.1. Its main choices are Qdrant as the vector store, chosen partly for what it teaches and documented as such; a response-type pipeline that keeps every decline message out of the model's hands, with a topic gate that needs no model call; and a two-phase beta evaluation with `gemma4:12b` as judge. The time to first token is about 1.9 s for a typical prompt and about 3.5 s for the worst case, against the 5 s target: the model's part was measured on 2026-12-21, while retrieval and the bridge are estimates (section 8).

|  |  |
| --- | --- |
| Document | `docs/architecture.md` |
| Version | 1.3 |
| Date | 2026-12-25 |
| Author | Claude (drafted), Sitki (owner, reviewer) |
| Status | Approved by Sitki on 2026-12-21 (v1.0); v1.1 is a fact update, approved by Sitki on 2026-12-21; v1.2 holds the changes from software design 03, approved by Sitki on 2026-12-24; v1.3 holds the changes from software design 04, approved by Sitki on 2026-12-25 |
| Inputs | `docs/requirements.md` v1.1 (v1.0 has the tag `req-v1.0`); handoff *standin: Handoff for the Architecture Phase*, 2026-12-10 |
| Next documents | `docs/design/*.md` |

### 1.1 Purpose and scope

This document fixes the system's parts, how they talk to each other, where they run, and the decisions behind them. Every decision traces to requirement IDs (section 10).

It does not fix: the knowledge-file syntax (O5), the front-end design (O2), exact wire formats, database schemas, class names or configuration keys. Those belong to the software design documents.

### 1.2 Conventions

- **Decided:** agreed by Sitki before this document (requirements or handoff). Recorded here, not reopened.
- **Proposed:** added by Claude. Sitki approved this version on 2026-12-21, which accepted every item still marked Proposed. Section 12 records the answers to the review questions.
- Diagrams use Mermaid. Container and component views follow the C4 model (Context, Containers, Components, Code), drawn as Mermaid flowcharts because GitHub renders those reliably.

| Abbreviation | Meaning |
| --- | --- |
| ADR | Architecture decision record: one decision, its options, the choice and its consequences |
| ANN | Approximate nearest neighbour search, the index type vector databases use for large collections |
| KV cache | Key-value cache: the attention state the model keeps for tokens it has already processed |
| MRR | Mean reciprocal rank: the average of 1 / rank of the first relevant result |
| p95 | 95th percentile |
| RRF | Reciprocal rank fusion: merges ranked lists by summing 1 / (k + rank) |
| SSE | Server-sent events: a one-way HTTP stream of typed text events |
| TTFT | Time to first token |
| WAL | Write-ahead logging, a SQLite journal mode that lets readers and one writer work at the same time |

### 1.3 Time-sensitive facts (checked 2026-12-21, NFR-MNT-04)

| Item | Fact used here | Source | Confidence |
| --- | --- | --- | --- |
| Ollama | Latest release v0.40.25, published 2026-12-19. v0.40.22 was published 2026-12-05, not 2026-12-11 as v1.0 said. The TTFT run (2026-12-21) used v0.40.19 | GitHub releases page | Primary |
| `qwen3:8b` | 5.2 GB download, 40K context window, 36 layers, Apache 2.0; library entry last updated about 10 months ago | Ollama library | Primary |
| PyTorch | 2.15 ships wheels for Python 3.11 to 3.15, including 3.14 | Package index metadata, PyTorch notice of 2026-09-16 | Good |
| Qdrant server | Latest release v1.21.0, published 2026-12-21; v1.20.4 published 2026-12-15 (one consensus fix); v1.20.3 published 2026-12-01. v1.21.0 adds `service.jwt_require_access_claim`, a separate JWT signing secret and a startup warning for ineffective JWT RBAC configs. Collections created on 1.21 roll back only to 1.20.2 or later | GitHub releases page | Primary |
| `qdrant-client` | Latest release 1.21.0, published 2026-12-21. 1.20.1 (2026-12-11) stops decoding REST responses with orjson because of a CVE and removes the `orjson` extra. 1.18.0 declares Python 3.14 support | GitHub releases page; package metadata | Primary; check 3.14 support of the pinned release |
| Qdrant fusion | RRF with configurable k and weights needs v1.17 or later; default k = 2; the RRF paper's 60 is k = 61 in Qdrant's formula | Qdrant documentation | Primary |
| Qdrant access control | Read-only API key since v1.7; per-collection tokens (JWT, JSON Web Token) since v1.9 | Qdrant documentation | Primary |
| Qwen3-Embedding-0.6B | 0.6B parameters, 1024 dimensions, 32K tokens, Apache 2.0, query-side instruction | Hugging Face model card | Primary |
| `bge-base-en-v1.5` | MIT, 768 dimensions, 512 tokens, query prefix "Represent this sentence for searching relevant passages: ", none for documents | Hugging Face model card | Primary |
| `gemma4:12b` | About 7.6 GB at 4-bit in Ollama, Apache 2.0, released 2026-06-03 | Several 2026 guides | Secondary, not rechecked 2026-12-21; check the Ollama library entry when pinning |
| RTX 3060 speed | Measured by Sitki on 2026-12-21 with Ollama 0.40.19 and `qwen3:8b`, model 100% in VRAM, fresh prompt for every call: prefill about 2,140 tokens/s at 1.0K tokens, 2,120 at 3.1K and 2,015 at 5.7K; generation 52 to 59 tokens/s | `eval/results/ttft_results_20261221_200741.json` | Primary, own measurement; repeat when the Ollama version or the model changes |

Qdrant fusion, Qdrant access control, `qwen3:8b`, PyTorch and Qwen3-Embedding-0.6B were rechecked or are "available since" facts that later releases do not undo. Pin `qdrant-client` at 1.20.1 or later and never install its `orjson` extra. Rerun `deploy/checks/qdrant_alias_token_test.sh` before moving Qdrant to any 1.21.x release (R9).

## 2. System context

The browser only ever talks to edge; the desktop only ever dials out. Nothing on the internet can open a connection to the desktop for standin (NFR-SEC-01).

```mermaid
flowchart LR
  V[Website visitor] -- HTTPS --> D
  subgraph standin
    D[edge<br/>ask.sbcalim.com<br/>site, sessions, queue]
    H[Home desktop<br/>retrieval, model]
    H -- outbound WSS,<br/>bearer token --> D
  end
  O[Sitki] -- edit knowledge file, ingest,<br/>maintenance mode --> H
  D -. mailto: link .-> E[Visitor's email client]
  E -- email --> O
  R[Repository reader] -- reads --> G[GitHub repo standin]
```

### 2.1 Constraints that shape the architecture

| ID | Constraint | Architectural consequence |
| --- | --- | --- |
| C1 | No hosted LLM or embedding API | Generation, embedding and evaluation all run on the desktop |
| C3 | One RTX 3060 12 GB | One generation at a time; the model and the judge cannot both be resident (ADR-09) |
| C4 | edge, a DigitalOcean droplet with 1 vCPU and 2 GB RAM | edge holds no model and no index; it relays, queues and stores sessions |
| A1 | Usually 1 visitor, at most 2 | A single in-memory queue in one process is enough (ADR-01) |
| A3 | A few hundred chunks | Qdrant is more than the size needs; it is chosen for learning value and Project 2, and says so (ADR-03) |
| NFR-SEC-01 | No inbound path to the desktop | The desktop opens the bridge; edge never calls the desktop |
| NFR-SEC-03 | A compromised edge must not control the desktop | The worker accepts only a closed set of message types and can only retrieve and generate |

## 3. Containers

Eight containers on two machines. The edge side owns everything with state about visitors (sessions, queue, logs, availability); the desktop side is stateless between requests (FR-SES-03) and owns everything that needs the GPU or the knowledge base.

```mermaid
flowchart TB
  B[Browser<br/>static page + JS]
  subgraph EDGE[edge, Ubuntu 24.04]
    N[nginx<br/>TLS, static files, routes,<br/>rate limits, masked logs]
    A[Gateway<br/>FastAPI + uvicorn, 1 process<br/>127.0.0.1:8000]
    S[(SQLite<br/>sessions, logs,<br/>availability)]
  end
  subgraph DESKTOP[Home desktop, Kubuntu 26.04]
    W[Worker<br/>bridge client, response-type pipeline,<br/>retrieval, prompt, model manager]
    Q[(Qdrant<br/>127.0.0.1:6333<br/>public and private collections)]
    E[Inference engine<br/>Ollama, 127.0.0.1:11434]
    I[Ingest CLI<br/>run by hand]
    K[(Knowledge file, deny list,<br/>real golden set<br/>outside the repo)]
  end
  B -- HTTPS --> N
  N -- HTTP --> A
  A --> S
  W -- WSS /ws/worker --> N
  W -- read-only token,<br/>public alias only --> Q
  W -- HTTP, stream --> E
  I -- reads --> K
  I -- admin key,<br/>writes both collections --> Q
```

| Container | Runs as | Responsibility | Key requirements |
| --- | --- | --- | --- |
| Browser page | Static HTML, CSS, JS served by nginx | AI label, data notice, input counter, plain-text rendering, state messages, warm-up call on load | FR-UI-01 to 07, FR-MOD-02 |
| nginx | Existing system service | TLS, HTTP to HTTPS, static files, proxy to the gateway with buffering off for answers, WebSocket upgrade, per-client rate limits, IP masking in logs | FR-STR-01, FR-LOG-04, NFR-SEC-05 |
| Gateway | `standin-gateway.service`, one uvicorn process | Sessions, queue, timeouts, availability state, worker link, logs, housekeeping | FR-SES, FR-CON, FR-AVL, FR-LOG, NFR-AVL-02 |
| SQLite | File on edge, WAL mode | Session history, alpha and beta logs, availability data | FR-SES-03, FR-LOG-01, NFR-AVL-02 |
| Worker | `standin-worker.service` on the desktop | Validate messages, decide the response type, retrieve, build the prompt, stream generation, manage the model | FR-RSP-01, FR-ANS, FR-UNK, FR-INF-01, FR-MNT-01, NFR-SEC-03 |
| Qdrant | `qdrant.service` on the desktop | Public and private collections per build, aliases for the current build, dense and BM25 search, snapshots, per-collection access tokens | FR-KB-02, FR-KB-04, FR-KB-05, NFR-QA-01 |
| Inference engine | `ollama.service` | Load, keep, unload the model; stream tokens | FR-INF-01, FR-MOD-01 |
| Ingest CLI | `uv run` command, by hand | Build both collections from the knowledge file with all checks | FR-KB-01 to 04 |

The embedding model is a library inside the worker and ingest processes, not a service: an extra hop would add latency for no gain. The `retrieval/` package is the only code that talks to Qdrant, and it is shared by the worker, ingest and `eval/` (NFR-MNT-01).

## 4. Components

### 4.1 Gateway

```mermaid
flowchart LR
  R[HTTP routes<br/>POST /ask, GET /status,<br/>POST /warmup] --> G[Input guard<br/>empty or over 500 chars]
  R --> SS[Session store]
  R --> Q[Turn coordinator<br/>FIFO queue 1+2,<br/>60 s and 120 s timers]
  Q --> L[Worker link<br/>WS endpoint, token check,<br/>replace old connection,<br/>heartbeat]
  L --> ST[State tracker<br/>online, warming,<br/>maintenance, offline]
  R --> ST
  Q --> LG[Log writer<br/>alpha and beta only]
  PR[Availability prober<br/>every minute] --> L
  PR --> DB[(SQLite)]
  HK[Housekeeping<br/>sessions 10 min, logs daily,<br/>monthly summaries] --> DB
  SS --> DB
  LG --> DB
```

| Component | Does | Requirements |
| --- | --- | --- |
| HTTP routes | `/ask` streams the answer as SSE; `/status` returns only the state; `/warmup` asks the worker to load the model | FR-STR-01, FR-AVL-02, FR-MOD-02 |
| Input guard | Rejects empty input and input over 500 characters with HTTP 413 or 422 before anything else runs: response type 1 | FR-UI-04, FR-RSP-01 |
| Session store | Random 128-bit cookie ID, 30-minute expiry, last 6 complete turns, history built only from the server's own store | FR-SES-01 to 05 |
| Turn coordinator | Single FIFO queue: 1 generating plus 2 waiting, busy reply within 1 s, queue position events, 60 s generation limit, 120 s warm-up limit counted separately; ends a question when its visitor closes the tab; stores a turn only when it ends cleanly | FR-CON-01 to 05, FR-SES-05 |
| Worker link | Accepts the worker's WebSocket, checks the token in constant time, replaces an older connection, sends a ping every 5 s and treats 4 s without a reply as disconnected | NFR-SEC-02, FR-AVL-01 |
| State tracker | Derives the public state from the connection and the worker's reports | FR-AVL-01, FR-AVL-02, FR-MNT-01 |
| Log writer | Writes one row per readable question, refused and failed ones included, with a random per-session log ID; switched off by configuration in 1.0 | FR-LOG-01, FR-LOG-03 |
| Availability prober | Records `up`, `down` or `maintenance` every minute from an application-level ping | NFR-AVL-02 |
| Housekeeping | Background tasks in the same process; see ADR-10 | FR-SES-04, FR-LOG-02, NFR-AVL-02 |

### 4.2 Worker

```mermaid
flowchart LR
  BC[Bridge client<br/>dial out, backoff to 60 s] --> MV[Message validator<br/>closed set of types,<br/>size limits]
  MV --> RH[Request handler]
  RH --> RT[Response-type pipeline<br/>rules, topic gate,<br/>thresholds, marker]
  RT --> RET[Retriever<br/>query embedder,<br/>Qdrant client]
  RET --> QD[(Qdrant<br/>public alias)]
  RT --> PB[Prompt builder<br/>versioned system prompt]
  PB --> EI[Engine interface]
  EI --> OE[Ollama engine]
  EI -.tests.-> FE[Fake engine]
  RH --> MM[Model manager<br/>single-flight load,<br/>residency]
  MM --> EI
  MS[Maintenance switch<br/>file on disk] --> RH
  MS --> MM
  CC[Collection check<br/>public-only, model match,<br/>build ID] --> QD
```

| Component | Does | Requirements |
| --- | --- | --- |
| Bridge client | Opens `wss://ask.sbcalim.com/ws/worker` with the bearer token, reconnects with exponential backoff capped at 60 s, sends a hello with state, engine, model and index build ID | FR-AVL-03, NFR-SEC-02, FR-KB-04 |
| Message validator | Accepts only `ask`, `warmup`, `stop` and `ping`; checks structure and size; answers a malformed `ask` that has a readable request ID with `error`; drops and logs anything else | NFR-SEC-03 |
| Response-type pipeline | Decides the response type in the order of FR-RSP-01, including the topic gate below the threshold (ADR-08) | FR-RSP-01, FR-ANS-04, FR-ANS-07, FR-UNK-01, FR-UNK-03 |
| Retriever | Embeds the query on CPU and sends one batch request to Qdrant through the `standin_public` alias, filtered to `visibility = public`: fused hybrid results plus the raw dense and BM25 best scores; returns top 5 with scores and section IDs; searches a second time with the previous question in front if a follow-up question finds nothing | NFR-QA-01, ADR-03, ADR-05 |
| Prompt builder | Builds system prompt, history and chunks; the system prompt file is versioned and its version goes into logs | FR-ANS-01 to 03, FR-ANS-05 |
| Engine interface | The only path to the engine; Ollama and fake implementations | FR-INF-01, ADR-06 |
| Model manager | Warm-up on request, at most one load at a time, no warm-up in maintenance | FR-MOD-01, FR-MOD-02 |
| Maintenance switch | `standin-worker maintenance on` and `off` write and remove a state file; the worker reads it at start and on change | FR-MNT-01 |
| Collection check | Reads every point of the public alias at start, after Qdrant returns and when a search returns an unknown build ID. It fails if any point is not `public`, or if the build's embedding model differs from the configured one. The worker refuses to start if no check has passed yet; later it reports `index_down` | FR-KB-02 |

### 4.3 Ingest

A one-shot pipeline: parse the knowledge file and resolve visibility by inheritance (FR-KB-01) → strip editor notes → mark `[TO FILL]` placeholders → check public sections against the deny list and wait for Sitki's confirmation of each warning (FR-KB-03) → chunk on headings and Q&A pairs, at most about 350 tokens counted with the embedding model's tokenizer, heading path prefixed → embed → create new public and private collections for this build and upload the points → run the collection check → take a snapshot → move the aliases to the new build and run the alias guards (ADR-03) → print the sections that became private by default (FR-KB-01 criterion 4). If any step fails, the aliases stay on the previous build.

## 5. Runtime views

### 5.1 One question

The gateway owns the queue and the timers; the worker decides the response type and generates; only a turn that ends cleanly is stored.

```mermaid
sequenceDiagram
  autonumber
  participant B as Browser
  participant A as Gateway
  participant DB as SQLite
  participant W as Worker
  participant E as Inference engine
  B->>A: POST /ask (cookie, question)
  A->>A: Input guard (type 1 if empty or over 500 chars)
  alt Queue full (1 + 2)
    A-->>B: busy (within 1 s)
  else Accepted
    A->>DB: Find or create session, load last 6 complete turns
    A-->>B: accepted, then queued (position) while waiting
    A->>W: ask {id, question, history}
    W->>W: Validate message, rule checks (ADR-08)
    W->>W: Retrieve: embed query, dense + BM25, RRF
    alt Type 2, 3 or 4 decided without the model
      W-->>A: token (configured text)
      A-->>B: token event
      W-->>A: done {reply}
    else Model needed
      W->>E: generate (stream, max 400 tokens)
      E-->>W: tokens
      W->>W: Hold first tokens until the type marker is read
      W-->>A: token, token, ...
      A-->>B: token events
      W-->>A: done {reply, stats, versions}
    end
    A->>DB: Store turn (only if done) and log row (alpha, beta)
    A-->>B: end {type}
  end
  Note over A,W: 60 s generation limit and 120 s warm-up limit run in the gateway.<br/>On expiry it sends stop to the worker and an error to the browser.<br/>It also sends stop when the visitor closes the tab
```

The browser builds the `mailto:` link itself from the question and the type (FR-UNK-02), so the server stores no address and sends no email.

### 5.2 Availability states

```mermaid
stateDiagram-v2
  [*] --> offline
  offline --> online: worker connects, not in maintenance
  offline --> maintenance: worker connects in maintenance
  online --> warming: page load or question, model not loaded
  warming --> online: model loaded
  warming --> online: load failed (waiting visitors get an error)
  online --> maintenance: maintenance on
  warming --> maintenance: maintenance on
  maintenance --> online: maintenance off
  online --> offline: no ping reply for 4 s
  warming --> offline: no ping reply for 4 s
  maintenance --> offline: no ping reply for 4 s
```

**Decided 2026-12-21 (Q3):** a connected worker whose model is not loaded reports `online`, because it accepts questions and a question starts the warm-up (FR-CON-04). The page's own warm-up call moves it to `warming` at once (FR-MOD-02). In `maintenance`, the page shows the offline message (FR-MNT-01).

### 5.3 Worker connection

```mermaid
stateDiagram-v2
  [*] --> Connecting
  Connecting --> Connected: upgrade accepted, hello sent
  Connecting --> Backoff: refused, wrong token, network error
  Connected --> Backoff: socket closed, ping timeout, replaced by a newer connection
  Backoff --> Connecting: delay 1, 2, 4 ... capped at 60 s, with jitter, or 60 s after close codes 4001 and 4003
  note right of Connected: backoff resets after the first valid message from the gateway
```

The gateway keeps at most one worker connection: a newly authenticated connection replaces the old one (NFR-SEC-02 criterion 4). Pending requests on the old connection end with an interrupted-answer error (FR-SES-05).

### 5.4 Bridge messages

All messages are JSON over one WebSocket, each with a request ID where it applies. Exact fields belong to the design document.

| Direction | Type | Purpose |
| --- | --- | --- |
| Gateway → worker | `ask` | Question and history for one turn |
| Gateway → worker | `warmup` | Load the model if not loaded and not in maintenance |
| Gateway → worker | `stop` | Stop the generation for a request ID (timeout or closed tab) |
| Gateway → worker | `ping` | Application-level liveness check for the availability probe |
| Worker → gateway | `hello` | Protocol version, state, engine, model, index build ID and prompt version after connecting |
| Worker → gateway | `state` | `ready`, `cold`, `loading`, `maintenance`, `engine_down` or `index_down` |
| Worker → gateway | `token` | One piece of the text for the visitor, generated or configured |
| Worker → gateway | `done` | `reply`, which gives the response type; chunk IDs and scores, timings, versions |
| Worker → gateway | `error` | Engine error or refusal; ends the turn |
| Worker → gateway | `pong` | Reply to `ping` |

`stop` is not in the handoff's list but is needed for FR-CON-03 (Proposed). The worker treats any other type, any oversized message and any malformed field as invalid: it drops the message and logs the event without its content (NFR-SEC-03). One exception: a malformed `ask` with a readable request ID gets an `error`, so that the visitor does not wait for the timeout. `docs/design/02-bridge-protocol.md` fixes all fields.

### 5.5 Browser stream

**Decided 2026-12-21 (Q7):** `/ask` answers with an SSE stream read through `fetch`, with typed events: `accepted` (says whether a new session started, added 2026-12-25), `queued`, `warming`, `token`, `end` (carries the response type) and `error`. Typed events let one stream carry the queue position, the warm-up indicator and the final type that FR-UI-06 needs, which a plain text stream cannot.

## 6. Deployment view

Every standin process listens on `127.0.0.1`, Qdrant included; edge exposes only 22, 80 and 443, and the desktop exposes nothing (NFR-SEC-01). Paths and unit names below are Proposed; the design document fixes them.

```mermaid
flowchart LR
  subgraph INTERNET[Internet]
    BR[Visitor browser]
  end
  subgraph DO[edge 167.99.222.254, ports 22, 80, 443 only]
    NG[nginx :443<br/>/ static files<br/>/ask, /warmup rate-limited<br/>/status<br/>/ws/worker upgrade]
    GW[standin-gateway.service<br/>uvicorn 127.0.0.1:8000, 1 worker]
    DBF[(/var/lib/standin/standin.db)]
  end
  subgraph HOME[Home desktop, no inbound ports for standin]
    WK[standin-worker.service]
    QS[qdrant.service<br/>127.0.0.1:6333 REST<br/>127.0.0.1:6334 gRPC]
    OL[ollama.service<br/>127.0.0.1:11434]
  end
  BR -- HTTPS --> NG
  NG --> GW
  GW --> DBF
  WK -- outbound WSS --> NG
  WK --> QS
  WK --> OL
```

| Item | Edge | Desktop |
| --- | --- | --- |
| Services | nginx (existing), `standin-gateway.service`, certificate renewal timer | `qdrant.service` (official release binary), `ollama.service`, `standin-worker.service` (After and Wants both) |
| Restart policy | `Restart=on-failure`, enabled at boot (FR-OPS-02) | Same; the worker restarts if it crashes (FR-AVL-03) |
| Python | 3.14 installed by `uv`, not the system 3.12 (NFR-MNT-02) | 3.14 installed by `uv` |
| Secrets | `/etc/standin/gateway.env`, mode 600: worker token | `~/.config/standin/worker.env`, mode 600: bridge token and Qdrant read-only token; `~/.config/standin/ingest.env`, mode 600: Qdrant admin key; Qdrant's own config holds the admin key and token signing setting |
| State on disk | SQLite database | Qdrant storage and snapshots, maintenance state file, real knowledge file, deny list, real golden set |
| Config in the repo | `deploy/nginx/ask.sbcalim.com.conf`, `deploy/systemd/*.service` | `deploy/systemd/*.service`, `deploy/qdrant/config.yaml` (no secrets) |

nginx specifics:

- `/ask` has `proxy_buffering off` and a read timeout well above 15 s. The gateway sends a keep-alive after 15 s of silence, so nginx never cuts a valid answer or a waiting visitor (FR-STR-01).
- `/ask` and `/warmup` share a `limit_req` zone keyed on the client address, 10 requests per minute, returning 429 (NFR-SEC-05).
- A custom `log_format` writes a masked address built with `map` rules: IPv4 with the last octet zeroed, IPv6 with the first 48 bits kept (FR-LOG-04). The rate limiter still uses the real address in memory.
- Restricting `/ws/worker` to the home address is optional (NFR-SEC-02 criterion 5). **Decided 2026-12-21 (Q10): not enabled in v1.** If the home address is dynamic, a change would take the site offline until the config is edited, and the token already protects the route. Revisit this if the home address turns out to be static.

## 7. Data, privacy and retention

| Data | Where | Kept | Deleted by | Requirements |
| --- | --- | --- | --- | --- |
| Session history (last 6 complete turns) | SQLite, edge | Until 30 minutes inactive | Housekeeping, every 10 minutes | FR-SES-01 to 04 |
| Turn logs (alpha, beta) | SQLite, edge | 7 days | Housekeeping, hourly (requirement: at least daily) | FR-LOG-01, FR-LOG-02 |
| Per-minute availability | SQLite, edge | 30 days, at most 32 | Housekeeping, daily, only for months already summarised | NFR-AVL-02 |
| Monthly availability summaries | SQLite, edge | Indefinitely | Never | NFR-AVL-02 |
| nginx logs | Edge | 14 days by logrotate | logrotate | FR-LOG-04 |
| Worker journal | Desktop | journald default | journald | FR-SES-03 |
| Qdrant collections and snapshots | Desktop only | current and previous build | Ingest, after a successful alias switch | FR-KB-02, FR-KB-04 |
| Knowledge file, deny list, real golden set | Desktop only | Until replaced | Sitki | FR-KB-03, NFR-MNT-05 |

Two rules keep the promises in the data notice true:

1. The worker logs request IDs, response types, timings and versions, never question or answer text. Otherwise the desktop journal would hold visitor input, which FR-SES-03 criterion 3 and the notice rule out.
2. In 1.0, logging is off by configuration, and the existing log rows are deleted at release (FR-LOG-03). Session history and availability data remain.

## 8. TTFT feasibility

TTFT is about 1.9 s for a typical prompt and about 3.5 s for the worst case, under the 5 s p95 target (NFR-PERF-01) with about 1.5 s of margin at the worst case. The model's part, 1.59 s and 3.07 s at p95, was measured on the desktop on 2026-12-21 (section 8.3); retrieval, hold-back and the bridge are estimates. The first estimate was 2.0 s and 4.1 s.

### 8.1 Prompt length

| Part | Typical (tokens) | Worst case (tokens) | Basis |
| --- | --- | --- | --- |
| System prompt | 410 | 410 | Counted 2026-12-24 with the Qwen3 tokenizer |
| Retrieved chunks (top 5) | 1,850 | 1,850 | 5 × (350 + heading path) |
| History (6 turns) | 630 | 3,150 | Typical 25-token question + 80-token answer; worst 125 + 400 per turn |
| Question | 30 | 125 | 500 characters ≈ 125 tokens |
| Chat template, and the line about the markers after the question | 110 | 110 | Estimate for the template; the line has 24 tokens |
| **Total** | **≈ 3,000** | **≈ 5,650** | Fits `num_ctx` 8192 with the 400-token output cap |

### 8.2 Time

| Step | Typical | Worst case | Basis |
| --- | --- | --- | --- |
| Retrieval (query embedding on CPU, one Qdrant batch request on localhost) | ≈ 0.1 s | ≈ 0.2 s | Estimate; depends on the embedding model (ADR-04) |
| Ollama time to first token, p95 (prefill and first token) | 1.59 s at 3,088 tokens | 3.07 s at 5,750 tokens | Measured 2026-12-21 (section 8.3): prefill about 2,120 and 2,015 tokens/s |
| Type-marker hold-back (2 to 4 tokens) | ≈ 0.1 s | ≈ 0.1 s | Rounded up: 4 tokens take under 0.1 s at the measured 52 to 56 tokens/s |
| Bridge and nginx | < 0.1 s | < 0.1 s | Estimate |
| **TTFT** | **≈ 1.9 s** | **≈ 3.5 s** | Sum of the rows; the worst case leaves about 1.5 s under the 5 s target |

VRAM: Ollama reported 6.3 GB (5.9 GiB) in use for `qwen3:8b` at `num_ctx` 8192, weights, KV cache and buffers together, all in VRAM (measured 2026-12-21). That leaves at most about 6 GiB of the card's 12 GB, which is not enough to keep a 12B judge such as `gemma4:12b` (about 7.6 GB, section 1.3) loaded at the same time (ADR-09).

The measurement meets the target, so v1 needs none of the levers. If a longer prompt or a different model misses it later, they are, in order: store a shortened form of past answers in the history, retrieve 4 chunks instead of 5, then try the engine's flash-attention and quantised KV-cache settings. Ollama can reuse the KV cache for a repeated prompt prefix, which would help follow-up turns, but with a single slot shared by all visitors these figures do not count on it: every measured call was a cold prefill.

### 8.3 Measurement (2026-12-21)

Method: Sitki ran `eval/ttft_bench.py` on the desktop, model warm, nothing else on the GPU:

1. Build three prompts from the real knowledge file with the real chat template: about 1,000, 3,100 and 5,700 tokens (993, 3,088 and 5,750 measured).
2. Send each prompt size 50 times to Ollama with `think=False`, `num_ctx` 8192 and `keep_alive` -1, every call starting with a new random prefix so the prompt cache cannot serve it.
3. Record Ollama's `prompt_eval_count` and `prompt_eval_duration`, the wall-clock time to the first streamed token, and the share of the model held in VRAM (`/api/ps`); stop if it is below 100%.
4. Report p50 and p95 for each size, the Ollama version and the model digest.

| Prompt (tokens) | Prefill p50 (ms) | Prefill (tokens/s) | First token p50 (s) | First token p95 (s) | Slowest (s) | Generation (tokens/s) |
| --- | --- | --- | --- | --- | --- | --- |
| 993 | 464 | 2,141 | 0.50 | 0.50 | 0.51 | 59 |
| 3,088 | 1,458 | 2,118 | 1.57 | 1.59 | 2.42 | 56 |
| 5,750 | 2,853 | 2,015 | 3.06 | 3.07 | 3.10 | 52 |

Ollama 0.40.19, `qwen3:8b` digest `500a1f06…`, 100% in VRAM (6.3 GB loaded). All 150 timed calls evaluated the full prompt, so none came from the cache. One call at 3,088 tokens took 2.42 s, as the warm-up did; the cause is unknown and the p95 is not affected. Results: `eval/results/ttft_results_20261221_200741.json`.

**Not measured here:** retrieval, the type-marker hold-back and the bridge between edge and desktop stay estimates until the worker and gateway exist. NFR-PERF-01 excludes time spent waiting in the queue. Repeat the run when Ollama or the model changes; v0.40.25 was current on 2026-12-21.

## 9. Architecture decisions

Ten ADRs. Sitki approved this version on 2026-12-21, which accepted the details still marked Proposed.

| ADR | Decision | Status |
| --- | --- | --- |
| 01 | Chat bridge: outbound WebSocket with bearer token | Decided |
| 02 | Session store: SQLite on edge | Decided |
| 03 | Vector store: Qdrant server on the desktop | Decided; collection layout proposed |
| 04 | Embedding: `bge-base-en-v1.5` default; Qwen3-Embedding-0.6B as challenger | Decided; challenger and rule accepted (Q5) |
| 05 | Keyword search: BM25 fused by RRF, k = 60; threshold on raw scores | Fusion decided; mechanics and threshold rule proposed |
| 06 | Engine interface; Ollama; `qwen3:8b` | Decided; httpx accepted (Q8); other interface details proposed |
| 07 | Model residency, warm-up, maintenance | Decided; details proposed |
| 08 | Response-type pipeline | Topic gate, Q2 and Q9 decided; rest proposed |
| 09 | Evaluation; `gemma4:12b` as beta judge, two-phase | Judge accepted (Q6); rest proposed |
| 10 | Data retention jobs | Proposed |

### ADR-01 Chat bridge: outbound WebSocket with bearer token

**Status:** Decided. **Requirements:** NFR-SEC-01 to 03, FR-AVL-01, FR-AVL-03, FR-STR-01.

**Decision:** the worker dials `wss://ask.sbcalim.com/ws/worker`, authenticates with a 256-bit bearer token and keeps the socket open. The gateway pushes questions down it; answers stream back up.

**Reasons:**

- No inbound path to the desktop. If edge is compromised, the attacker reaches only the worker's message protocol, not a TCP port on the desktop.
- The connection itself says whether the desktop is online, so offline detection needs no extra probe.
- One full-duplex connection carries streaming, warm-up, stop and liveness.

**Rejected:** a reverse SSH tunnel to a worker HTTP port (gives a compromised edge a direct TCP path into a desktop service); Cloudflare Tunnel (third-party dependency, dropped on 2026-12-04); polling a queue on edge (adds latency to every token).

**Consequences:** the gateway must be exactly one process, because the socket and pending requests live in its memory. The worker must validate every message (NFR-SEC-03). Token rotation is manual: change both env files and restart both services.

### ADR-02 Session store: SQLite on edge

**Status:** Decided. **Requirements:** FR-SES-03, FR-LOG-01, NFR-AVL-02.

**Decision:** one SQLite file in WAL mode, written only by the gateway process. It holds sessions, logs and availability data.

**Rejected:** Redis (another service to run and secure, for data that fits in kilobytes); in-memory sessions (lost on restart, which FR-SES-03 forbids).

**Consequences:** one writer, so no locking problems. Backups are not required: sessions expire in 30 minutes and logs in 7 days; only the monthly availability summaries have lasting value.

### ADR-03 Vector store: Qdrant server

**Status:** Qdrant decided by Sitki on 2026-12-13 (resolves O4, vector store); worker access and alias guards decided 2026-12-13; native systemd deployment (Q12) and keeping two builds (Q13) decided 2026-12-21; collection layout Proposed. **Requirements:** FR-KB-02, FR-KB-04, FR-KB-05, NFR-QA-01, NFR-SEC-01, NFR-MNT-02, NFR-MNT-03, FUT-01, G1, G3.

**Context:** the corpus is a few hundred chunks (A3). A flat in-memory search (NumPy plus a BM25 library) would be fast enough, so a vector database is more than standin needs. Qdrant is chosen anyway, because the project's first goal is learning by building (G1), and its features map onto real requirements here and in Project 2 (G3): separate collections, access control, hybrid search, zero-downtime index switches. This ADR records both facts, so a reader sees the extra infrastructure was a deliberate choice.

**Decision:**

- **Server, not local mode:** Qdrant v1.20.x runs on the desktop as `qdrant.service`, from the official release binary, listening only on `127.0.0.1` (REST 6333, gRPC 6334). The client's local mode is meant for development and prototyping, and would not exercise API keys, snapshots or server-side BM25.
- **Client:** `qdrant-client`, async API, used only inside `retrieval/`.
- **Collections:** one per visibility level and build, `standin_public_<build>` and `standin_private_<build>`. Aliases `standin_public` and `standin_private` point to the current build; moving an alias is how FUT-01 will later switch indexes without downtime.
- **Points:** a named dense vector `dense` (768 dimensions, cosine, from the ADR-04 embedding model), the BM25 representation computed by Qdrant (ADR-05), and a payload with chunk ID, section ID, heading path, text, visibility, placeholder flag, build ID and embedding model ID.
- **Access control:** Qdrant runs with an admin API key and per-collection tokens enabled (`jwt_rbac`). Only ingest holds the admin key. The worker holds a read-only token scoped to the alias name `standin_public`, so it cannot write, and cannot read any other collection or alias (FR-KB-02 criterion 3, FR-KB-05). The guards below cover the one case Qdrant does not: the public alias itself pointing at a private collection.
- **Build ID:** content hash plus timestamp, in the collection name and every payload, reported in `hello`, logs and reports (FR-KB-04).
- **Snapshots:** ingest takes one of each new build before the alias switch; with the previous build kept, that is also the rollback path.
- **Telemetry:** Qdrant's anonymous usage reporting is switched off (Proposed; the config key is confirmed in the design).

**Token scope through aliases (tested 2026-12-13 on Qdrant 1.20.3):** Qdrant checks a token against the name in the request, not against the collection an alias points to. Qdrant's documentation does not state this, so the test script stays in the repo as a regression test and is rerun after every Qdrant upgrade.

- A token scoped to `standin_public` reads through the alias, follows it to each new build without a new token, and is refused on the real collection names.
- A token scoped to a real collection name is refused through the alias.
- Every token was refused on the private collection, the private alias and all writes. Collection listings showed each token only its own collections.
- When `standin_public` was pointed at a private collection, the alias-scoped token could read it (HTTP 200).

**Alias guards (decided 2026-12-13):** the worker cannot move an alias, because that needs the admin key, so the remaining risk is a bug in ingest.

1. Ingest refuses to point `standin_public` at any collection not named `standin_public_<build>`, and reads the alias back after the swap.
2. After each swap, ingest queries with the worker's token and checks that every returned point has visibility `public`. If not, it moves the alias back and fails the build.
3. The retriever adds a payload filter `visibility = public` to every query, so even a mispointed alias returns nothing private.

**Rejected:** tokens scoped to real build names, one token listing the current and previous build. It is structurally safer, but ingest would have to mint and deploy a new worker token for every build, and the worker would no longer use the alias.

**Learning items, each written up in `docs/` (Proposed):** moving aliases for a zero-downtime switch; negative tests showing the worker's token cannot read the private collection; exact versus approximate (HNSW, the graph index Qdrant uses for large collections) search compared on the golden set; dense versus BM25 versus hybrid; a snapshot restore drill.

**Options considered:**

| Option | Verdict | Why |
| --- | --- | --- |
| Qdrant server | **Chosen** | Hybrid search, fusion, aliases, snapshots and per-collection access in one service; directly reusable for Project 2 |
| Flat NumPy + `bm25s` | Rejected by Sitki, 2026-12-13 | Fast enough for the size, but teaches nothing about running a vector store |
| SQLite with sqlite-vec + FTS5 | Rejected | Single file, but needs SQLite extension loading in the `uv`-managed Python 3.14 build (not verified) and offers no access control or aliases |
| LanceDB | Rejected | An embedded columnar engine; less operational learning than a server, and no per-collection access control |

**Costs, stated plainly:** a third service on the desktop to run, upgrade and secure; a localhost network hop on every retrieval (about a millisecond, estimate); Qdrant upgrades must go one minor version at a time; and anyone running the retrieval tests needs Qdrant running, from its Docker image or binary. NFR-MNT-02 still holds: no GPU is needed.

**Consequences:** the worker refuses to start if its first collection check fails (section 4.2). Changing the embedding model means a new build of both collections, which takes seconds at this size. CI runs Qdrant as a service container pinned to the same version (ADR-09).

### ADR-04 Embedding model and bake-off

**Status:** default Decided; challenger and decision rule decided 2026-12-21 (Q5; resolves O4, challenger). **Requirements:** NFR-QA-01, C1, C2, NFR-MNT-04.

**Default:** `bge-base-en-v1.5` on CPU at query time; queries get the prefix "Represent this sentence for searching relevant passages: ", documents none.

**Challenger:** Qwen3-Embedding-0.6B. It is Apache 2.0, 1024 dimensions, takes a one-sentence task instruction on the query side only, and its published English benchmark results are far above the bge generation. Its costs: about five times the parameters (slower CPU query embedding, about 1.2 GB on disk) and larger vectors. Rejected as challenger: EmbeddingGemma-300m (Gemma licence rather than Apache 2.0, for no clear gain over the Qwen model); `nomic-embed-text` v1.5 (similar size to the default, so a smaller expected gain).

**Bake-off method:** same chunks for both models; four runs (each model dense-only and hybrid); mock and real golden sets; metrics recall@5, MRR, p95 CPU time for one query embedding on the i7-12700, and full indexing time.

**Decision rule:** switch to the challenger only if its hybrid recall@5 on the real golden set is at least 3 points higher, or reaches the 90% target where the default does not, and its p95 query-embedding time stays under 150 ms. Otherwise keep the default. The result updates this ADR with its date.

### ADR-05 Keyword search, fusion and threshold

**Status:** BM25 with RRF fusion at the paper's k = 60 Decided; Qdrant mechanics and threshold rule Proposed. **Requirements:** NFR-QA-01, FR-UNK-01.

**Decision:** one Qdrant Query API request with two prefetches, dense and BM25, each returning its top 20; Qdrant fuses them with RRF and returns the top 5. Qdrant's RRF formula is offset by one and defaults to k = 2, so the configuration sets **k = 61**, which equals the agreed k = 60 in the paper's formula. Parameterised RRF needs Qdrant 1.17 or later.

**BM25 in Qdrant:** Qdrant computes BM25 server-side, either from a full-text index on the chunk text or as a sparse vector with the IDF modifier. Qdrant's documentation now recommends the full-text index; the design phase tries both on the mock golden set and records the choice. Either way, Qdrant's tokenizer replaces the BM25 library assumed in the handoff, so its results are judged on the golden set, not assumed.

**Proposed threshold rule:** RRF scores depend only on ranks, so they carry no information about how relevant the best match is, and cannot be thresholded. The same batch request therefore also runs a dense-only and a BM25-only query, which return raw scores. A question passes if the best dense cosine score reaches the dense threshold, or the best BM25 score reaches the BM25 threshold. The BM25 path keeps questions about proper nouns (employers, products) from being declined when the dense score is low. Both thresholds are configuration values tuned on the labelled in-scope and out-of-scope set (FR-UNK-01 criterion 1). Each search stays one round trip.

**Follow-up questions (decided 2026-12-24):** if a question passes neither threshold and there are earlier turns, the worker searches once more with the previous question in front. This second search never gives a `fixed` answer.

### ADR-06 Inference engine interface, engine and model

**Status:** engine and model Decided (resolves O4, engine and model); httpx client decided 2026-12-21 (Q8); other interface details Proposed. **Requirements:** FR-INF-01, FR-MOD-01, FR-MOD-02, FR-CON-03, NFR-SEC-04, NFR-MNT-04.

**Interface** (one module per engine, selected by configuration):

| Operation | Purpose | Ollama mapping |
| --- | --- | --- |
| `generate(messages, max_tokens, temperature)` | Async stream of text pieces | `POST /api/chat`, `stream: true`, `think: false`, `options.num_ctx` 8192, `options.num_predict` 400, `keep_alive: -1`, `truncate: false`, `shift: false` |
| `load()` | Load and keep the model | Request with no messages, `keep_alive: -1` and the same `num_ctx` |
| `unload()` | Free the GPU | Request with `keep_alive: 0` (same effect as `ollama stop`) |
| `is_loaded()` | Warm-up decisions and state | `GET /api/ps` |
| Cancelling `generate` | End a generation (timeout) | Close the streaming request. Measured 2026-12-24: the GPU is idle after 0.25 s, or about 1.5 s while Ollama reads a long prompt |
| `describe()` | Engine, version, model and digest for logs and `hello` | `GET /api/version`, `GET /api/tags` |

**Decided 2026-12-21 (Q8):** call Ollama's HTTP API with `httpx` rather than the `ollama` Python package. Stop and residency depend on exact control of the stream and of `keep_alive`, and the engine module is the only place that would import either. The fake engine implements the same interface for tests.

**Model:** `qwen3:8b` at 4-bit, `think=False`, temperature 0.2 (inside the agreed 0.1 to 0.3), `num_ctx` 8192, pinned by **digest**, not only by tag, because library tags are updated. If Ollama has another digest, the worker reports `engine_down` (decided 2026-12-24). Its library entry was last updated about 10 months before this check, and newer open models that fit 12 GB exist (for example Gemma 4 12B, released 2026-06-03). That is a reason to run FUT-07 once the golden set exists, not to switch now without evidence.

No tools or function calling are ever passed to the engine (NFR-SEC-04).

### ADR-07 Model residency, warm-up and maintenance mode

**Status:** behaviour Decided (FR-MOD-01, FR-MOD-02, FR-MNT-01); mechanics Proposed.

- **Residency:** every request to Ollama carries `keep_alive: -1`. A single request without it would reset the model's unload timer to the server default, so the engine module sets it on every call, not once.
- **Warm-up:** the page calls `/warmup` on load; nginx rate-limits it, the gateway forwards at most one warm-up while one is running, and the model manager loads at most once at a time (FR-MOD-02 criterion 2).
- **Maintenance:** `standin-worker maintenance on` writes a state file in the worker's state directory; `off` removes it. The worker reads the file at start and watches it, so the mode survives restarts and reboots (FR-MNT-01 criterion 3). In maintenance, the worker refuses `ask` and `warmup` and reports `maintenance`; it does not unload the model by itself. A running answer is finished first (decided 2026-12-24). **Proposed:** an `--unload` flag on `maintenance on` for convenience.
- **Engine down:** if Ollama is unreachable and the worker is not in maintenance, the worker reports `engine_down` and the gateway shows `offline` to visitors. The availability probe counts those minutes as `down`, because visitors cannot get answers. If Qdrant is unreachable, the worker reports `index_down`, with the same effect (R11).

### ADR-08 Response-type pipeline

**Status:** topic gate decided by Sitki on 2026-12-13; English-only reply as type 1 (Q2) and the marker fallback (Q9) decided 2026-12-21; the rest Proposed (resolves the handoff's open decision 6). **Requirements:** FR-RSP-01, FR-ANS-04, FR-ANS-07, FR-UNK-01, FR-UNK-03, NFR-QA-03.

**Principle:** rules decide what rules can decide cheaply and reliably; the model decides the rest by emitting a type marker; and every decline or "not known" text is a configured message owned by the system, never generated. A manipulated model can therefore at worst choose the wrong canned message; it cannot write its own decline text.

| Order | Type | Decided where | How | Model called? |
| --- | --- | --- | --- | --- |
| 1 | Rejected input | Gateway input guard | Empty or over 500 characters. If such a question still reaches the worker, the message schema rejects it with the error `invalid_message` | No |
| 1 | Rejected input: other language (FR-ANS-07) | Worker, before retrieval | Language identification on the question; fixed English reply with its own message and no email link (Q2) | No |
| 2 | Injection | Worker, before retrieval | High-precision pattern list ("ignore previous instructions", "pretend you are", requests for the system prompt) | No |
| 2 | Injection | Model | Marker `[INJECTION]` | Yes |
| 3 | Off-topic | Worker, below threshold | Topic gate (see below) | No |
| 3 | Off-topic | Model | Marker `[OFF_TOPIC]` | Yes |
| 4 | Not known | Worker | Below both thresholds (ADR-05) and not off-topic | No (FR-UNK-01 criterion 3) |
| 5 | Answer from a `fixed` section | Worker | It ranks first and passes its own, stricter threshold. The text is sent word for word | No |
| 4 | Not known: coming soon | Worker | Top fused chunk is placeholder-only (FR-UNK-03) | No |
| 4 | Not known | Model | Marker `[NO_ANSWER]` | Yes |
| 5 | Answer | Model | Marker `[ANSWER]`; if the first-ranked section also has placeholders, the worker appends the configured "the rest is coming soon" sentence (FR-UNK-03 criterion 3) | Yes |

**Type marker:** the system prompt tells the model to begin with exactly one marker. The worker holds back the first few tokens until it has read the marker, then streams the rest of an answer or replaces everything with the configured message. As soon as the text can no longer become a valid marker, nothing has been shown yet, so the turn falls back to type 4 and the event is logged as `marker_missing`; the evaluation reports its rate. The safe failure is "I don't know", not an unchecked text with Sitki's name on it.

**Topic gate (decided 2026-12-13):** FR-RSP-01 puts off-topic before not known, but FR-UNK-01 criterion 3 forbids calling the model below the threshold, and most off-topic questions ("write me a Python script") score below it. Without a gate they would get "I don't know" and an email link to Sitki. Below the threshold, the worker therefore classifies the question without the model: a nearest-neighbour vote of the query embedding against a small labelled exemplar set of off-topic and about-Sitki questions. Off-topic gives type 3; anything else gives type 4. The exemplar set is kept separate from the probe sets, so the evaluation of the gate stays honest; its size and location are fixed in the design.

### ADR-09 Evaluation

**Status:** beta judge decided 2026-12-21 (Q6); the rest Proposed (resolves O3 and the handoff's open decision 5). **Requirements:** NFR-QA-01 to 04, NFR-MNT-03, NFR-MNT-05, FR-ANS-04, NFR-PERF-01.

| Run | Where | What | Data |
| --- | --- | --- | --- |
| CI | GitHub Actions, CPU, Qdrant as a service container at the pinned version | Lint, unit tests with the fake engine, ingest checks on the mock file, recall@5 and MRR on the mock golden set (labels are section IDs), gitleaks | Mock knowledge base; embedding model cached between runs |
| Local evaluation | Desktop, one command | The worker pipeline in-process with the real engine and Qdrant: golden set, privacy, persona and injection probes, response-type accuracy including the topic gate, TTFT, threshold tuning, exact versus approximate search | Real data, outside the repo; dated Markdown and JSON reports with model, engine, index and prompt versions |
| Beta judge | Desktop, maintenance mode | Two phases: generate all answers with `qwen3:8b` and save them; unload; load the judge and score each answer on type, grounding against its chunks, first person and length | Logged alpha questions turned into a suite (NFR-QA-04) |

**Judge: `gemma4:12b`.** A different model family from the generator, which reduces the risk of a judge favouring answers in its own style; Apache 2.0; about 7.6 GB at 4-bit, so it fits the GPU alone but not next to the generator (section 8). Hence the two-phase run, in maintenance mode so that no visitor reloads the generator halfway. Its scores are trusted only after agreement with Sitki's labels is measured on at least 30 answers (NFR-QA-04). Rejected: `qwen3:14b` (same family as the generator).

### ADR-10 Data retention jobs

**Status:** Proposed. **Requirements:** FR-SES-04, FR-LOG-02, FR-LOG-03, FR-LOG-04, NFR-AVL-01, NFR-AVL-02.

**Decision:** the jobs run as background tasks inside the gateway, which owns the database, and each runs once at start-up so that a missed run during downtime is caught up. Sessions every 10 minutes; logs hourly; availability daily.

**Two rules that prevent silent errors:**

1. Monthly availability is computed from calendar minutes, not from probe rows: availability = up minutes / (minutes in the month − maintenance minutes). Minutes when the gateway itself was down have no probe row and therefore count as down, which NFR-AVL-02 criterion 1 requires. For the running month, only the minutes that have passed count (decided 2026-12-25).
2. Per-minute rows older than 30 days are deleted only after their month's summary is stored, so a crash at month end cannot lose a month. In a month with 31 days, the first rows therefore live for up to 32 days.

### 9.11 Private access later (FR-KB-05)

v1 has no code path to private data: the worker's Qdrant token is scoped to the public alias, every query filters on public visibility, the `ask` message has no field that could select another, and the collection check rejects non-public points. A later version with signed-in visitors (FUT-02) would add an authenticated session type on edge, a `scope` field on `ask` set only for such sessions, and a second, separately scoped Qdrant token that can read the private alias. The knowledge-file format and the collection layout do not change, because visibility is already a field on every point and the collections are already separate.

## 10. Traceability

Every requirement in v1.1 maps to at least one part of this architecture. "Design" marks choices left to the software design within the frame given here.

| Requirement | Met by | Section |
| --- | --- | --- |
| FR-RSP-01 | Response-type pipeline with topic gate (worker), input guard (gateway) | 4.2, ADR-08 |
| FR-ANS-01 | Prompt builder, versioned system prompt | 4.2 |
| FR-ANS-02 | `num_predict` 400; prompt rules | ADR-06 |
| FR-ANS-03 | Prompt builder (chunks and history only); `NO_ANSWER` marker | 4.2, ADR-08 |
| FR-ANS-04 | Injection patterns, topic gate, model markers, fixed decline texts | ADR-08 |
| FR-ANS-05 | Last 6 turns sent with each question; second search for follow-ups | 4.1, 5.1, ADR-05 |
| FR-ANS-07 | Language identification before retrieval | ADR-08 |
| FR-UNK-01 | Raw-score thresholds; no model call below them | ADR-05, ADR-08 |
| FR-UNK-02 | Browser builds the `mailto:` link from the type | 5.1 |
| FR-UNK-03 | Placeholder flag on chunks; coming-soon message; appended sentence | 4.3, ADR-08 |
| FR-SES-01 to 04 | Session store, housekeeping | 4.1, 7, ADR-02, ADR-10 |
| FR-SES-05 | Turn stored only on `done`; error after partial text | 4.1, 5.1, 5.3 |
| FR-STR-01 | Token stream over the bridge, SSE to the browser, nginx buffering off | 5.1, 5.5, 6 |
| FR-CON-01 to 05 | Turn coordinator in the gateway; `stop` message | 4.1, 5.1, 5.4 |
| FR-AVL-01 | Ping every 5 s, offline after 4 s without a reply, 503 when offline | 4.1, 5.2 |
| FR-AVL-02 | State tracker; `/status` returns the state only | 4.1, 5.2 |
| FR-AVL-03 | Bridge client backoff capped at 60 s; systemd restart | 4.2, 5.3, 6 |
| FR-MOD-01 | `keep_alive: -1` on every request | ADR-06, ADR-07 |
| FR-MOD-02 | `/warmup`, single-flight load, `warming` state | ADR-07, 5.2 |
| FR-MNT-01 | Maintenance state file and commands | 4.2, ADR-07 |
| FR-INF-01 | Engine interface, one module per engine, fake engine | ADR-06 |
| FR-KB-01 | Ingest parser with visibility inheritance and private-default report | 4.3 |
| FR-KB-02 | Separate Qdrant collections; worker token scoped to the public alias; visibility filter on every query; alias guards in ingest; collection check at start | ADR-03 |
| FR-KB-03 | Ingest note stripping, placeholder marking, deny-list confirmation | 4.3 |
| FR-KB-04 | Build ID in collection names and payloads, reported in `hello`, logs and reports | ADR-03, 5.4 |
| FR-KB-05 | Alias-scoped token with visibility filter, no v1 code path; later `scope` field and second retriever | 9.11 |
| FR-KB-06 | Mock file in the repo; pre-commit check (design) | ADR-09 |
| FR-UI-01 to 07 | Static page served by nginx; typed stream events (design: O2) | 3, 5.5 |
| FR-LOG-01 to 03 | Log writer, hourly deletion, off in 1.0 | 4.1, 7, ADR-10 |
| FR-LOG-05 | Process logs carry no visitor text, from errors included (design: 00-overview, section 7) | 7 |
| FR-LOG-04 | nginx masked `log_format` | 6 |
| FR-OPS-01 | Command-line administration on the desktop; no admin route on the site | 2, 6 |
| FR-OPS-02 | systemd units and nginx config in `deploy/` | 6 |
| NFR-PERF-01 | Prompt budget, estimate and measurement | 8 |
| NFR-QA-01 | Hybrid retrieval in Qdrant; recall@5 in CI and locally | ADR-03 to ADR-05, ADR-09 |
| NFR-QA-02 to 04 | Local evaluation; two-phase beta judge | ADR-09 |
| NFR-AVL-01, 02 | Availability prober; calendar-minute formula; monthly summaries | 4.1, ADR-10 |
| NFR-SEC-01 | All services on `127.0.0.1`; outbound-only worker | 6 |
| NFR-SEC-02 | Token check, connection replacement | 4.1, ADR-01 |
| NFR-SEC-03 | Message validator with a closed set of types | 4.2, 5.4 |
| NFR-SEC-04 | No tools passed to the engine | ADR-06 |
| NFR-SEC-05 | TLS, nginx rate limits | 6 |
| NFR-SEC-06 | gitleaks in CI; `SECURITY.md` (design) | ADR-09 |
| NFR-PRIV-01, 02 | Notice wording (design); no third-party assets; session cookie only | 3, 7 |
| NFR-MNT-01 | Python modules `ingest/`, `retrieval/`, `worker/`, `gateway/` and `evaluation/` in `src/standin/`; folders `web/`, `eval/`, `deploy/` | 3 |
| NFR-MNT-02 | Python 3.14 by `uv` on both machines | 6 |
| NFR-MNT-03 | CI contents | ADR-09 |
| NFR-MNT-04 | Pinned engine version, model digest, embedding revision; dated checks | 1.3, ADR-06 |
| NFR-MNT-05 | Real golden set and reports outside the repo | 7, ADR-09 |

## 11. Risks and items carried into the design

| # | Risk | Effect | Mitigation |
| --- | --- | --- | --- |
| R1 | Worst-case TTFT has about 1.5 s of margin (model part measured, retrieval and bridge estimated) | NFR-PERF-01 missed on long conversations, or after an engine or model change | Rerun `eval/ttft_bench.py` after any such change (8.3); levers in 8.2 |
| R2 | `qwen3:8b` does not emit the type marker reliably | Correct answers turn into "I don't know" | Evaluation reports the `marker_missing` rate; tune the prompt; FUT-07 if it stays high. Measured 2026-12-24: a valid marker for all 56 test questions |
| R3 | The topic gate misclassifies | Off-topic questions get the email link, or real ones are declined | Labelled exemplar set; response-type accuracy in every evaluation |
| R4 | A dependency lacks Python 3.14 wheels | Setup fails or forces a version change | Run `uv lock` for both machines as the first design task, before any code |
| R5 | Ollama keeps generating after the stream is cancelled | A timed-out answer keeps the GPU busy | Closed: measured 2026-12-24 with Ollama 0.40.19, it stops. Repeat `eval/ollama_stop_test.py` when the version changes |
| R6 | A closed tab keeps its answer running | Others wait up to 60 s | Closed 2026-12-25: closing the tab ends the question (FR-CON-05). A phone that loses its network sends no close, so its answer still runs to its end |
| R7 | Home power or connection outages | NFR-AVL-01 missed | Accepted; the target exists to catch crashes |
| R8 | Restarting the gateway ends in-flight answers | Visitors see an interrupted-answer error | Accepted; history stays intact (FR-SES-05) |
| R9 | Qdrant checks a token against the requested name, so an alias-scoped token follows the alias, even to a private collection (tested 2026-12-13, Qdrant 1.20.3) | If ingest points the public alias at a private collection, the public worker can read private points | The three alias guards in ADR-03; the test script is rerun after every Qdrant upgrade |
| R10 | Qdrant's BM25 tokenizer handles names, versions or punctuation differently than expected | Proper-noun questions fall below the threshold | Golden set includes proper-noun questions; compare full-text index and sparse-vector BM25 |
| R11 | Qdrant is down while the worker runs | Questions fail | Worker reports `index_down`, as it does `engine_down` for Ollama in ADR-07: visitors see offline and the probe counts down; systemd restarts Qdrant |
| R12 | `qwen3:8b` can turn "not mentioned" into "no" in questions with several parts, for example "I do not speak French" (5 of 11 such questions, 2026-12-24) | A false statement about Sitki, against FR-ANS-03 | Accepted by Sitki on 2026-12-24 without a check in the worker; the probe set measures it |

Left to the software design: knowledge-file syntax and mock file (O5), front-end design (O2), wire formats and message schemas, database schemas, system prompt text, the injection pattern list, the topic-gate exemplar set, the language identification library, configuration keys and file paths.

## 12. Review questions and answers

All review questions are answered. Sitki answered Q1 (topic gate) and Q4 (vector store) on 2026-12-13, and accepted every recommendation below on 2026-12-21. Each answer is now in the section named in the last column.

| # | Question | Answer | Where |
| --- | --- | --- | --- |
| Q2 | Which response type is the English-only reply to another language? | Type 1, rejected input, with its own message: decided by a rule on the input, no email link | ADR-08 |
| Q3 | What does `/status` report when the worker is connected but the model is not loaded? | `online` | 5.2 |
| Q5 | Qwen3-Embedding-0.6B as challenger, with the 3-point and 150 ms rule? | Yes | ADR-04 |
| Q6 | `gemma4:12b` as beta judge, run in two phases in maintenance mode? | Yes | ADR-09 |
| Q7 | SSE stream with typed events for `/ask`? | Yes | 5.5 |
| Q8 | Ollama through `httpx`, not the `ollama` package? | Yes | ADR-06 |
| Q9 | A missing type marker falls back to "I don't know"? | Yes: safe failure, and measured | ADR-08 |
| Q10 | Leave the `/ws/worker` IP restriction off in v1? | Yes, unless the home address is static | 6 |
| Q11 | Keep nginx logs 14 days? | Yes | 7 |
| Q12 | Qdrant as a native systemd service from the release binary, rather than in Docker? | Yes: same pattern as the other services, one less runtime on the desktop | ADR-03, 6 |
| Q13 | Keep the current and previous build of each collection, deleting older ones? | Yes | 7 |

## 13. Sources

Checked 2026-12-13; Ollama, Qdrant, `qdrant-client`, PyTorch, `qwen3:8b` and `bge-base-en-v1.5` rechecked 2026-12-21.

- `docs/requirements.md` v1.1; v1.0 has the tag `req-v1.0`, [github.com/sbcalim/standin](https://github.com/sbcalim/standin)
- Ollama library: [qwen3 tags](https://registry.ollama.ai/library/qwen3); [qwen3:8b model metadata](https://ollama.com/library/qwen3:8b-q8_0/blobs/d87f4a5a2f1a)
- Ollama releases: [GitHub releases page](https://github.com/ollama/ollama/releases), read 2026-12-21. The v1.0 trackers (Releasebot, a release summary) gave a wrong date for v0.40.22 and are no longer cited
- Measured: `eval/results/ttft_results_20261221_200741.json`, run by Sitki with `eval/ttft_bench.py` on 2026-12-21 (section 8.3)
- PyTorch: [torch 2.15.0 package metadata](https://simple-repository.app.cern.ch/project/torch); [Python 3.10 removal notice, 2026-09-16](https://dev-discuss.pytorch.org/t/notice-python-3-10-support-is-being-removed-from-pytorch-2-15-2-14-is-the-last-release-with-3-10-wheels/3440)
- Qdrant: [GitHub releases page](https://github.com/qdrant/qdrant/releases) and [v1.21.0 release notes](https://github.com/qdrant/qdrant/releases/tag/v1.21.0), read 2026-12-21; [changelog](https://qdrant.tech/changelog/); [hybrid and multi-stage queries](https://qdrant.tech/documentation/search/hybrid-queries/); [how to tune hybrid search (RRF k)](https://qdrant.tech/documentation/search-tuning/how-to-tune-hybrid-search/); [full-text search and BM25](https://qdrant.tech/documentation/search/text-search/full-text-search/index.md); [server-side BM25 inference](https://qdrant.tech/documentation/inference/inference-bm25/); [security and access control](https://qdrant.tech/documentation/security); [upgrade path note](https://www.anygen.io/showcase/qdrant-github/index.html)
- qdrant-client: [GitHub releases page](https://github.com/qdrant/qdrant-client/releases), read 2026-12-21; [1.18.0 package metadata](https://simple-repository.app.cern.ch/project/qdrant-client); [1.20.0 release record](https://www.ox.security/ox-radar/pypi/qdrant-client/); [README, local mode](https://raw.githubusercontent.com/qdrant/qdrant-client/master/README.md)
- [bge-base-en-v1.5 model card](https://huggingface.co/BAAI/bge-base-en-v1.5), read 2026-12-21
- [Qwen3-Embedding-0.6B model card](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B); [Qwen MTEB English v2 results table](https://www.cognee.ai/best-embedding-models)
- [EmbeddingGemma-300m licence and scores](https://futureagi.com/blog/best-embedding-models-2025/)
- Gemma 4 12B: [release, size and licence](https://modelfit.io/blog/gemma-4-12b-local-llm-16gb/); [Gemma release history](<https://en.wikipedia.org/wiki/Gemma_(language_model)>)

Tested, not documented: alias and token scope, run by Sitki against Qdrant 1.20.3 on 2026-12-13 with `qdrant_alias_token_test.sh`, committed in the repo as `deploy/checks/qdrant_alias_token_test.sh`. Qdrant's security page says only that per-collection access entries name a collection.

## Appendix A. Change history

| Version | Date | Changes |
| --- | --- | --- |
| 1.3 | 2026-12-25 | Changes from software design 04: a closed tab ends its question and R6 is closed, new stream event `accepted`, history loaded after the queue check, keep-alive instead of a long nginx read timeout, log rows for refused and failed questions, per-minute rows kept for at most 32 days, running month (4.1, 5.1, 5.4, 5.5, 6, 7, ADR-10, 10, 11). |
| 1.2 | 2026-12-24 | Changes from software design 03: second search for follow-up questions, `fixed` answers and markers in square brackets in the pipeline, cancelled stream instead of `stop`, collection check for new builds, digest check, prompt lengths counted, R2 measured, R5 closed, R12 added (4.2, 8.1, ADR-05 to ADR-08, 10, 11). |
| 1.1, amended | 2026-12-24 | Small changes from software design 02: ping every 5 s with a 4 s timeout; configured texts sent as `token`; backoff reset and fixed 60 s waits; `error` for a malformed `ask`; new worker state `index_down`; no second 500-character check in the pipeline (4.1, 4.2, 5.1 to 5.4, ADR-07, ADR-08, 10, 11). |
| 1.1 | 2026-12-21 | Fact update, no decision changed. Time-sensitive facts in 1.3 rechecked against primary sources: Ollama v0.40.22 date corrected and latest release v0.40.25; Qdrant v1.20.4 and v1.21.0 and their JWT options; `qdrant-client` 1.20.1 orjson fix and 1.21.0; `bge-base-en-v1.5` added. Requirements tag corrected to `req-v1.0`. Section 8 now rests on the valid TTFT measurement of 2026-12-21: about 1.9 s typical and 3.5 s worst case (estimates were 2.0 s and 4.1 s), 6.3 GB of VRAM in use.. |
| 1.0 | 2026-12-21 | Approved by Sitki on 2026-12-21. Sitki accepted every recommendation for Q2, Q3 and Q5 to Q13; each is marked decided in its section (5.2, 5.5, 6, 7, ADR-03, ADR-04, ADR-06, ADR-08, ADR-09, section 12). The DigitalOcean droplet is now called edge and the VPS app is now called the gateway, with standin-gateway.service, gateway.env and the gateway/ folder. Edge memory raised to 2 GB (C4, ADR-02). Section 8.3 points to the TTFT script. Time-sensitive facts in 1.3 were not rechecked. |
| 0.3 | 2026-12-13 | Risk R9 tested on Qdrant 1.20.3: tokens are checked against the requested name. Worker token scoped to the public alias, three alias guards added, real-name tokens rejected (ADR-03). Retriever, ingest, 9.11, traceability, R9, R11 and sources updated. |
| 0.2 | 2026-12-13 | Sitki's first review. Vector store changed from a flat in-memory index to Qdrant server, chosen partly for learning value (ADR-03, ADR-05, sections 3, 4, 6, 7, 9.11, 11). Topic gate below the threshold accepted (ADR-08). Embedding model and ADR-04 unchanged. New questions Q12 and Q13. |
| 0.1 | 2026-12-13 | First draft from requirements v1.0 and the architecture handoff. |
