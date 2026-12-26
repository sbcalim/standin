# standin: Software Design 00, Overview

2026-12-26 · Sitki

## 1. Introduction

standin is one Python 3.14 package with separate dependency groups for edge and the desktop, one versioned settings file, and process logs that never contain visitor text. The other seven design documents build on these rules.

| Field | Value |
| --- | --- |
| Document | `docs/design/00-overview.md` |
| Version | 1.2 |
| Date | 2026-12-26 |
| Author | Claude (drafted), Sitki (owner, reviewer) |
| Status | Approved by Sitki on 2026-12-22 (v1.0); v1.1 holds the changes from documents 02 and 03, approved by Sitki on 2026-12-24; v1.2 holds the changes from document 05, approved by Sitki on 2026-12-26 |
| Inputs | `docs/requirements.md` v1.0, `docs/architecture.md` v1.1 |
| Next document | `docs/design/01-knowledge-and-ingest.md` |

This document fixes the repository layout, module boundaries, dependencies, configuration, logging, process behaviour and test approach. It does not fix message schemas, database schemas, routes or individual setting names beyond the examples; documents 01 to 07 do.

**Decided** means Sitki has agreed. Everything else is **Proposed** by Claude; Sitki accepted it by approving this version on 2026-12-22. **Tested** means Claude ran it on 2026-12-21 in a throwaway project on Ubuntu 24.04 (x86-64, Python 3.14.6, `uv` 0.11.32).

## 2. Python 3.14 check (R4)

Every planned dependency installs on Python 3.14 from ready-made wheels, so R4 blocks nothing. The check resolved 96 packages and installed them with source builds forbidden (`--no-build`), so a missing wheel would have failed the run.

| Package | Version checked | Used by | What ran |
| --- | --- | --- | --- |
| FastAPI, uvicorn, websockets | 0.168.4, 0.58.0, 17.4 | Gateway (websockets also in the worker) | Import; request validation |
| pydantic | 2.14.4 | All | Models, strict settings, error text |
| `qdrant-client` | 1.20.1 | Retrieval | Create, upsert and query in local mode |
| PyTorch | 2.16.0 | Retrieval | Forward pass of a BERT-base model on CPU |
| sentence-transformers, transformers | 6.3.0, 5.27.1 | Retrieval | Import |
| httpx | 0.29.0 | Ollama engine | Import |
| lingua-language-detector | 2.2.0 | Worker | Six short questions |
| ruff, mypy, pytest, pytest-asyncio | 0.17.8, 2.5.0, 9.2.0, 1.5.0 | Development | ruff, pytest and pytest-asyncio installed only; mypy run at 2.4.1 |

**CPU-only PyTorch:** Claude’s workspace cannot reach PyTorch’s own package index, so Sitki ran the check on the desktop on 2026-12-22. It installed, and the version ends in `+cpu`. The check on edge is still open (section 11).

**Size:** the default PyTorch package brings the CUDA libraries, and the full environment took 6.1 GB, at least 3.2 GB of it NVIDIA libraries. The gateway environment took 14 MB.

**Finding for `03-worker.md`:** language detection is unreliable on very short input. Lingua, set to six languages, rated “Kubernetes” as most likely German (0.47) and “C++ or Python?” as English by only 0.23 to 0.22. The worker must decline a question only at high confidence, or real questions get the English-only reply.

## 3. Repository layout

**Decided 2026-12-21:** all Python code lives in one package under `src/standin/`. Top-level packages named `worker` or `gateway` would be generic import names that collide easily. The `src/` folder also makes tests run against the installed package, not against files that happen to be in the current directory.

```text
standin/
  pyproject.toml, uv.lock, .python-version
  README.md, LICENSE, SECURITY.md
  src/standin/
    common/        settings, logging, IDs, clock
    protocol/      bridge messages, used by gateway and worker
    gateway/       runs on edge
    worker/        runs on the desktop
      engines/     engine interface, ollama.py, fake.py
    retrieval/     embedding and Qdrant
    ingest/        knowledge file to collections
    evaluation/    metrics, runs, reports
  config/standin.toml        versioned settings
  config/local.toml          machine overrides, ignored by git
  config/topic_exemplars.toml  example questions for the topic gate
  kb/mock/                   mock knowledge file
  eval/mock/                 mock golden set
  eval/probes/               probe sets
  eval/results/              measurements cited by the documents
  eval/ttft_bench.py, ollama_stop_test.py, prompt_test.py
  web/site/                  the page, no build step; the only folder nginx serves
  web/CLAUDE.md, dev_server.py   rules and test server for changing the page
  deploy/                    nginx, systemd, Qdrant config, checks
  tests/unit/, tests/integration/, tests/e2e/, tests/web/
  docs/, docs/design/
```

- The package is `evaluation`, not `eval`, because `eval` is a Python built-in. The `eval/` folder holds data and standalone scripts only.
- `protocol/` is new compared with the architecture. The gateway and the worker must agree on every message, so the schema exists once.
- `fake.py` is in the package, not in `tests/`, so a reader can start the whole system without a GPU (NFR-MNT-02).
- NFR-MNT-01 lists `ingest/`, `retrieval/`, `worker/` and `vps/` as folders. Its wording changes to these paths, with `gateway/` for `vps/`.

## 4. Module boundaries

The gateway and the worker share only `common` and `protocol`; each outside service has exactly one module that talks to it. An arrow means “may import”. `common` is left out because every module may import it.

```mermaid
flowchart TB
  GW[gateway] --> P[protocol]
  WK[worker] --> P
  WK --> R[retrieval]
  IN[ingest] --> R
  EV[evaluation] --> WK
  EV --> R
  WK --> EN[worker.engines.ollama]
  EN --> HX([httpx])
  R --> QC([qdrant_client])
  R --> TO([torch, sentence_transformers])
```

CI checks these rules with `import-linter`, so a wrong import fails the build:

| Rule | Why |
| --- | --- |
| `gateway` and `worker` never import each other | They run on different machines |
| `gateway` never reaches `retrieval`, `ingest` or `evaluation`, directly or indirectly | edge holds no model and no index (C4) |
| Only `retrieval` imports `qdrant_client`, `torch` and `sentence_transformers` | One place enforces the visibility filter (ADR-03) |
| Only `worker.engines.ollama` imports `httpx` | FR-INF-01 criterion 1 |

**Tested:** all four rules pass on a skeleton of this layout. Importing `retrieval` from `gateway`, and `httpx` and `qdrant_client` from `worker`, each broke the matching rule.

The third rule has a consequence for ingest: it needs the embedding model’s tokenizer to size chunks, so `retrieval` must expose a token counter.

## 5. Dependencies

One `pyproject.toml` and one `uv.lock` cover both machines, and each machine installs only its own group. edge therefore never installs PyTorch or the Qdrant client.

| Machine or job | Command |
| --- | --- |
| edge | `uv sync --locked --no-editable --group gateway` |
| Desktop | `uv sync --locked --no-editable --group worker --group ingest` |
| Development and CI | `uv sync --locked --group dev` |

```toml
# enough for the install check in section 11; commands, build system and import rules are added with the code
[project]
name = "standin"
version = "0.1.0"
requires-python = "==3.14.*"
dependencies = ["pydantic>=2.14"]

[dependency-groups]
gateway = ["fastapi>=0.136", "uvicorn>=0.45", "websockets>=16"]
retrieval = ["qdrant-client>=1.20.1,<1.21", "sentence-transformers>=6", "torch>=2.15"]
worker = [{ include-group = "retrieval" }, "httpx>=0.28", "lingua-language-detector>=2.2", "websockets>=16"]
ingest = [{ include-group = "retrieval" }]
lint = ["ruff", "mypy", "import-linter"]
dev = [{ include-group = "gateway" }, { include-group = "worker" }, { include-group = "lint" }, "pytest", "pytest-asyncio", "pytest-playwright", "axe-playwright-python"]

[tool.uv]
default-groups = []
exclude-newer = "7 days"
exclude-newer-package = { torch = false }
environments = ["sys_platform == 'linux' and platform_machine == 'x86_64'"]

[tool.uv.sources]
torch = { index = "pytorch-cpu" }

[[tool.uv.index]]
name = "pytorch-cpu"
url = "https://download.pytorch.org/whl/cpu"
explicit = true
```

- **PyTorch without CUDA:** embedding runs on the CPU (ADR-04), so the desktop needs no CUDA libraries, and embedding cannot take VRAM from the answer model by accident.
- **Seven-day wait on new releases (decided 2026-12-22, Q1):** `uv lock` ignores packages younger than seven days, which gives others time to find a broken or malicious release. PyTorch is exempt because its index may not publish upload dates. For an urgent security fix, exempt that one package and note why in the commit.
- **Exact versions** come from `uv.lock`, which also stores file hashes. `pyproject.toml` holds only lower bounds, plus a cap that keeps `qdrant-client` on the server’s minor version.
- **Upgrades** happen on purpose, about once a month: `uv lock --upgrade`, then the tests, then the local evaluation if anything in `retrieval` changed.
- `uv` itself, Ollama, Qdrant, the model digest and the embedding revision are pinned outside `uv.lock`: the models in `config/standin.toml`, the programs in `07-deploy.md`.
- The language detector was chosen in `03-worker.md` and belongs to the worker group.

## 6. Configuration and secrets

**Decided 2026-12-21:** settings that are not secret live in the committed file `config/standin.toml`; secrets live only in environment files with mode 600. A changed threshold or model digest is then a reviewable commit.

```toml
# config/standin.toml (example; documents 01 to 07 add the final keys)
[retrieval]
embedding_model = "BAAI/bge-base-en-v1.5"
embedding_revision = "<commit hash>"
qdrant_url = "http://127.0.0.1:6333"
rrf_k = 61               # k = 60 in the paper's formula (ADR-05)
top_k = 5

[engine]
kind = "ollama"          # or "fake"
model = "qwen3:8b"
model_digest = "<sha256>"
num_ctx = 8192
max_tokens = 400

[gateway]
queue_waiting = 2
generation_timeout_s = 60
warmup_timeout_s = 120
turn_logging = true          # questions and answers; false in 1.0

[logging]                    # read by every process
error_text_logging = false   # stays off (section 7.2)
```

**Rules**

1. `config/local.toml`, if present, overrides single keys on one machine, for example the path of the real knowledge file. Git ignores it.
2. Nothing else overrides settings. Environment variables carry secrets only.
3. Decided 2026-12-22 (Q2): the code has no default values. Every key must be in the file, so the file always shows the real setting.
4. An unknown key, a missing key or a wrong type stops the process with exit code 78 and names the key. **Tested** with a misspelt key.
5. Settings are read once at start and cannot change while running. A change needs a restart.
6. Each process logs a short hash of its merged settings at start. Evaluation reports store the same hash, so a result can be matched to its settings.
7. Decided 2026-12-23 (document 02, Q6): the field lengths and message sizes of the bridge protocol are constants in `protocol/`, not settings. They are part of the protocol version, and both machines must have the same values.

| Secret | In file | Read by |
| --- | --- | --- |
| `STANDIN_BRIDGE_TOKEN` | `gateway.env` on edge, `worker.env` on the desktop | Gateway, worker |
| `STANDIN_QDRANT_READ_TOKEN` | `worker.env` | Worker; ingest, for alias guard 2 |
| `STANDIN_QDRANT_ADMIN_KEY` | `ingest.env` | Ingest only |

The code holds secrets as pydantic `SecretStr`, which prints as asterisks. Each process reads only the secrets it needs, and the worker refuses to start if the admin key is in its environment.

## 7. Logging

**Decided 2026-12-22 (Q3):** the process logs (journald) contain no visitor text or IP addresses. Questions and answers are kept only in the turn log, during the alpha and beta. A second, independent setting for full error text exists but stays off in every release stage.

|  | Turn log | Process log |
| --- | --- | --- |
| Purpose | Test and improve the answers | Run the system |
| Holds | Question, answer and the other FR-LOG-01 fields | Events, error types, code locations, safe text only |
| Setting | `turn_logging` | None, always on |
| Alpha and beta | On | On |
| 1.0 | Off | On |
| Where | SQLite on edge | journald, on edge and the desktop |
| Kept | 7 days | journald’s own limits |

Log severity does not decide what is written. It controls how often a line appears, not what the line contains.

### 7.1 Process log

Each line is one JSON object on standard output, written with Python’s own `logging` module:

```json
{"ts": "2026-12-21T19:43:22.150+00:00", "level": "INFO", "logger": "standin.worker", "event": "turn_done", "request_id": "r1", "duration_ms": 12}
```

Visitor text could reach the logs in five ways, and each one is closed:

| Path into the log | Closed by |
| --- | --- |
| A developer logs the question as a field | The formatter writes only fields on a fixed list and drops the rest |
| A developer puts it in the message | The message is a fixed event name; ruff’s `G` rules reject formatted log messages |
| An exception carries it | The type and code locations are always written; the text only for the safe types below, otherwise “withheld” |
| A pydantic error quotes the rejected input | Only the error kind and the names of known fields are written; an unknown field name shows as `<unknown>` |
| A library logs it | Library records keep only level, logger name, file and line; libraries log from `WARNING` up |

**Safe types**, whose text is written, up to 500 characters:

- standin’s own errors. Their text is a fixed name such as `prompt_too_long`, never a value.
- `OSError` and its subclasses: network, timeout and file errors.
- `sqlite3.Error`. SQL always uses bound parameters, so values never appear in the statement.
- `httpx.ConnectError` and `httpx.TimeoutException`. The Ollama engine registers these two at start, because `common` may not import `httpx` (section 4). Other httpx errors stay withheld, because a protocol error can quote part of a response.

The same rules apply to every exception in a chain. A new type joins the list only with a test showing that its text cannot carry input.

**Tested 2026-12-22** with a marked question. The text of `int()`, dictionary lookup, enum and pydantic unknown-field errors quoted the marked text; connection, file and SQLite errors did not. Under these rules, none of six failures, one of them chained, put it in the process log. Searching the text for the question and removing it was rejected: a question with a line break is escaped in the error text, so an exact search misses it.

uvicorn runs with its access log off, because it would record client addresses; nginx keeps the masked access log (FR-LOG-04).

### 7.2 Error text setting

- `error_text_logging` is `false` in the committed settings, and the rest of the design assumes it stays so. It has no table, no field in the bridge messages, no deletion job and no text in the data notice.
- If it is set to `true`, the formatter writes the full text of errors and library messages, pydantic included, to that machine’s own process log. Each machine reads its own setting.
- It is meant for a development machine without real visitors. The data notice does not cover it, so it must not be on while visitors can use the site.
- With it off, a failed turn still leaves the error type and code locations in the process log. In alpha and beta the turn log also holds the question, which is often enough to repeat the failure.

### 7.3 Data notice

The notice appears in the alpha and beta only (FR-UI-03). Draft for `05-web.md`:

> This is a test version. Your questions and the answers are stored for 7 days, so that I can improve the answers. The logs are pseudonymous and kept to a minimum: they hold no name and no full IP address, unless you type them yourself. Please don’t type personal information. Questions about this data: ask@sbcalim.com.

### 7.4 The canary test

The end-to-end test sends a question that contains a unique string, through success, timeout, malformed-message and crash paths. The fake engine returns a second string, which checks answers the same way. It runs with the committed settings, once with turn logging on and once with it off:

1. Neither string ever appears in a process log line.
2. The turn log holds rows only when `turn_logging` is on.
3. No bridge `error` message contains either string.
4. The committed settings have `error_text_logging` off.

## 8. Process behaviour

Four commands start everything. Their options are fixed in the document named in the last column.

| Command | Runs | Details in |
| --- | --- | --- |
| `standin-gateway run` | systemd, edge | `04-gateway.md` |
| `standin-gateway availability` | By hand: monthly report (NFR-AVL-02) | `04-gateway.md` |
| `standin-worker run` | systemd, desktop | `03-worker.md` |
| `standin-worker maintenance on`, `off`, `status` | By hand | `03-worker.md` |
| `standin-ingest build`, `rollback` | By hand | `01-knowledge-and-ingest.md` |
| `standin-eval` | By hand and in CI | `06-eval-and-ci.md` |

**Two kinds of failure.** A problem that a restart cannot fix ends the process with exit code 78, and the systemd units list 78 under `RestartPreventExitStatus`. Without that, a typing error in the settings would restart forever.

| Situation | Behaviour |
| --- | --- |
| Wrong settings, missing secret, collection check failed and none has passed since the start (FR-KB-02) | Exit 78, no restart |
| Collection check failed after an earlier one passed | Keep running, report `index_down`, check again every 60 s (`03-worker.md`) |
| Qdrant or Ollama not reachable | Keep running, report unavailable, retry (ADR-07, R11) |
| Gateway not reachable | Keep running, reconnect with backoff (FR-AVL-03) |
| Unexpected exception while handling one question | End that turn with an error, keep running |
| Unexpected exception anywhere else | Exit 1, systemd restarts |

**Shutdown:** on `SIGTERM` a process takes no new questions, ends the running turn as interrupted (FR-SES-05), closes its connections and exits within 10 seconds.

## 9. Testing and static checks

Most behaviour is tested without a GPU, and the full path from HTTP request to answer runs in CI with the fake engine.

| Level | Covers | Needs | Runs in |
| --- | --- | --- | --- |
| Unit | One module: parser, pipeline rules, queue, timers, schemas | Nothing | CI |
| Integration | Ingest and retrieval against a real Qdrant, including the token and alias guards | Qdrant, embedding model | CI |
| End to end | Gateway and worker over a real WebSocket on localhost, fake engine; the canary test | Qdrant, embedding model | CI |
| Local | Real Ollama: stop, residency, TTFT, answer quality | GPU | Desktop (`06-eval-and-ci.md`) |

- **No Qdrant local mode in tests.** Claude used it in section 2 only to check the package. It does not exercise tokens or server-side BM25, which are the parts most likely to break.
- **Time is injected.** Code asks a clock object for the time, so tests of the 60-second, 30-minute and 7-day limits run at once instead of waiting.
- **The fake engine is scriptable:** it can answer, omit the type marker, stall, or fail halfway. Those are the cases behind FR-CON-03, FR-SES-05 and ADR-08.
- **Each acceptance criterion marked `Test`** in the requirements has at least one test that carries its ID as a pytest marker. A script lists the criteria without a test.
- **No coverage target.** The list of untested criteria says more than a percentage.

**Static checks in CI:** `ruff format --check`, `ruff check`, `import-linter`, and `mypy --strict` on `src/` (**decided 2026-12-21**). Tests are checked with mypy’s default settings. The line length is 100. `mypy` runs with every group installed, because it reports missing packages as errors.

## 10. Shared conventions

| Topic | Rule | Reason |
| --- | --- | --- |
| Stored and logged time | UTC, ISO 8601 | No ambiguity when the clocks change |
| Durations and timeouts | Monotonic clock | A clock correction cannot end a turn early |
| Availability months | Calendar months in UTC (decided 2026-12-22, Q4) | A day always has 1,440 minutes, so the ADR-10 formula stays exact |
| Request ID | `uuid.uuid7()`, in the standard library since Python 3.14 | Sorts by time, easy to follow in logs |
| Session cookie and log ID | `secrets.token_urlsafe(16)`, 128 random bits, drawn separately | A UUIDv7 contains the time, so it is not fully random (FR-SES-01, FR-LOG-01) |
| Data that crosses a process or file boundary | Frozen pydantic model, unknown fields rejected | NFR-SEC-03 |
| Data inside one process | Frozen dataclass | No validation cost where the types are already checked |
| Concurrency | One asyncio event loop per process; tasks run in a `TaskGroup` | A failed background task cannot go unnoticed |
| Blocking work | Embedding runs in one worker thread, never on the event loop | A blocked loop would miss heartbeats and show the site as offline |
| Visitor-facing texts | In `config/standin.toml`, never in code. The page’s own texts are in `web/site/config.js` (document 05) | ADR-08 |

The event loop is the main difference from a multi-threaded C++ service. Code between two `await` points cannot be interrupted, so most shared state needs no lock. The price is that one slow function without an `await` stops everything, heartbeats included.

## 11. Review questions and open checks

Sitki answered every question on 2026-12-22. The checks below are still open.

| # | Question | Answer | Section |
| --- | --- | --- | --- |
| Q1 | Wait seven days before accepting new package releases? | Yes; urgent fixes can be exempted | 5 |
| Q2 | No default values in code? | Yes | 6 |
| Q3 | Drop the text of exceptions and library messages from the logs? | From the process logs, yes, except text known to be safe. Full error text has its own setting, which stays off | 7 |
| Q4 | Count availability months in UTC instead of Amsterdam time? | Yes | 10 |
| Q5 | Show a data notice in 1.0 while error text logging is on? | No. The setting stays off, so there is no notice or warning for it | 7.2 |
| Q6 | Refuse to start with error text logging on when the process is connected to the public site? | No start-up check. The committed setting and the canary test are the safeguard | 7.2 |

**Machine checks for Sitki, before any code depends on the lock file.** Save the block from section 5 as `pyproject.toml` in an empty folder, then run:

- [x] Desktop: `uv lock && uv sync --no-build --no-install-project --group dev`, then `uv run --no-sync python -c "import torch; print(torch.__version__)"`. The version should end in `+cpu`.
- [ ] edge: `uv sync --locked --no-build --no-install-project --group gateway`, with the `uv.lock` from the desktop.
- [ ] The diagram in section 4 renders in GitHub’s preview. Assumed for now; fixed later if it does not.

## 12. Traceability and sources

| Requirement or decision | Met by | Section |
| --- | --- | --- |
| NFR-MNT-01 | Repository layout | 3 |
| NFR-MNT-02, C2, R4 | Python 3.14, `uv.lock`, dependency groups, fake engine | 2, 3, 5 |
| NFR-MNT-03 | Test levels and static checks (pipeline in `06-eval-and-ci.md`) | 9 |
| NFR-MNT-04 | Pins in `uv.lock` and `config/standin.toml` | 5, 6 |
| FR-INF-01 | Import rule for the engine module; fake engine | 4, 9 |
| FR-KB-02 | Import rule for Qdrant; exit 78 when the collection check fails | 4, 8 |
| FR-SES-03, FR-LOG-01 to 05, FR-UI-03, section 7 of the architecture | Process logs without visitor text; turn logging off in 1.0; error text setting stays off | 7 |
| NFR-SEC-02, NFR-SEC-03 | Secret handling; strict models | 6, 10 |
| FR-OPS-02, FR-AVL-03 | Exit codes and restart behaviour | 8 |

**Sources**

- Versions: Python Package Index metadata and Claude’s own install, 2026-12-21.
- Seven-day wait: [uv supply-chain guide](https://pydevtools.com/handbook/how-to/how-to-protect-against-python-supply-chain-attacks-with-uv/), search result read 2026-12-21. It also notes that private indexes may lack upload dates.
- `RestartPreventExitStatus`: not checked against the systemd manual yet; `07-deploy.md` tests it.

## Appendix A. Change history

| Version | Date | Changes |
| --- | --- | --- |
| 0.1 | 2026-12-21 | First draft. Layout, configuration and type checking decided by Sitki; R4 checked in Claude’s workspace. 2026-12-22: Q1 to Q5 answered; section 7 rewritten, with two separate logging settings; Q6 added. |
| 1.0 | 2026-12-22 | Approved by Sitki. Q6 answered, contact address added, and the pyproject.toml block in section 5 completed so that it can be used as it stands. |
| 1.0, amended | 2026-12-24 | Section 6, rule 7: protocol sizes are constants in code, from software design 02. |
| 1.1 | 2026-12-24 | Changes from software design 03: a collection check that fails later does not end the worker (8), the language detector joins the worker group (2, 5), new files in the layout (3). |
| 1.2 | 2026-12-26 | Changes from software design 05: folders for the page and its tests (3), two browser-test packages (5), the page’s own texts in its own file (10). |
