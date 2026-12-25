# standin: Software Design 04, Gateway

2026-12-25 · Sitki

## 1. Introduction

The gateway takes a question, puts it in a queue of one running and two waiting, and passes the worker’s text to the browser. A question ends as soon as its visitor leaves, and only complete answers enter the session history.

| Field | Value |
| --- | --- |
| Document | `docs/design/04-gateway.md` |
| Version | 1.0 |
| Date | 2026-12-25 |
| Author | Claude (drafted), Sitki (owner, reviewer) |
| Status | Approved by Sitki on 2026-12-25 |
| Inputs | `docs/requirements.md` v1.0, `docs/architecture.md` v1.2, design documents 00 v1.1, 01 v1.0, 02 v1.1 and 03 v1.0 |
| Next document | `docs/design/05-web.md` |

**Decided** means Sitki has agreed. Everything else was **Proposed** by Claude; Sitki accepted it by approving this version on 2026-12-25. **Tested** means Claude ran it on 2026-12-25 with a small gateway and a fake worker on localhost: Python 3.14.6, FastAPI 0.168.4, uvicorn 0.58.0, websockets 17.4, pydantic 2.14.4 and SQLite 3.53.1. Some tests also went through nginx 1.24.0 with TLS (Transport Layer Security). The prototype is not part of the repository.

**Not here:** the page and its texts for each event (`05-web.md`); the judging of logged answers (`06-eval-and-ci.md`); nginx, rate limits, file paths and systemd units (`07-deploy.md`). The messages to the worker are fixed in document 02.

## 2. One question on its way

The gateway checks the question, finds the session, reads the history, and only then puts the question in the queue. This example has another question running.

```mermaid
sequenceDiagram
  autonumber
  participant B as Browser
  participant G as Gateway
  participant D as SQLite
  participant W as Worker
  B->>G: POST /ask (cookie, question)
  G->>G: Input guard, worker available, place free
  G->>D: Find or create session, read up to six turns
  G-->>B: accepted (new_session)
  G-->>B: queued (position 1)
  Note over G: the running question ends
  G->>W: ask (id, question, history)
  W-->>G: token
  G-->>B: token
  W-->>G: done (reply)
  G->>D: Store turn and log row in one transaction
  G-->>B: end (type, reply)
```

| Part | Module in `gateway/` | Owns |
| --- | --- | --- |
| Routes and input guard | `routes.py` | HTTP bodies, status codes, the cookie |
| Turn coordinator | `coordinator.py` | Queue, open turn, both clocks |
| Worker link | `link.py` | The WebSocket, the worker’s state |
| Store | `store.py` | All SQL (Structured Query Language) and schema changes |
| Jobs | `jobs.py` | Minute probe and housekeeping |

**The coordinator has no `await`.** Each event, such as a new question, a `token`, an expired clock or a closed tab, is one ordinary function call that runs to its end. No other event can interrupt it, so the queue needs no lock. It passes messages on through `asyncio` queues, and other tasks send them.

## 3. Routes and browser stream

Three public routes serve the page. A question that is refused gets a normal HTTP error; an accepted one gets a stream that ends in exactly one `end` or `error`.

| Route | Request | Success | Purpose |
| --- | --- | --- | --- |
| `POST /ask` | JSON with one field, `question` | 200, `text/event-stream` | Ask a question |
| `GET /status` | None | 200, `{"state": "online"}` | One of `online`, `warming`, `maintenance`, `offline`; nothing else (FR-AVL-02) |
| `POST /warmup` | No body | 204, always | Loads the model if needed (section 6) |
| `GET /ws/worker` | WebSocket | Upgrade | Worker only (document 02) |

FastAPI’s own documentation pages are switched off. Every answer carries `Cache-Control: no-store`.

### Input guard

The checks run in this order, and the first failure ends the request:

| Check | Status | `code` | In the turn log |
| --- | --- | --- | --- |
| `Content-Type` is not JSON | 415 | `bad_request` | No, there is no readable question |
| Body over 64 KiB | 413 | `too_long` | No, the gateway stops reading |
| Not valid JSON, an unknown field, or not a text | 422 | `bad_request` | No, there is no readable question |
| Only spaces or nothing | 422 | `empty` | Yes |
| Over 500 characters | 422 | `too_long` | Yes, the full question |
| Worker not available | 503 | `offline` | Yes |
| One running and two waiting | 503 | `busy` | Yes |

- The body of each error is `{"code": "busy", "message": "..."}`, with the message from the settings.
- `busy` is 503 and not 429, because nginx uses 429 for its rate limit and the page must tell the two apart.
- Characters are counted as typed, spaces included, with Python’s `len`. The page must count in the same way.
- The JSON rule also means that another website cannot send questions from a visitor’s browser: browsers ask for permission before they send JSON to a foreign site, and the gateway never gives it.

**Tested:** each row of the table. 500 emoji were accepted and 501 refused; half an emoji (a lone surrogate) was refused as `bad_request`. `busy` came within 4 ms and the question did not reach the worker.

### Events of the stream

The stream uses server-sent events (SSE): a line `event:` with the name and a line `data:` with JSON.

| Event | Data | Sent |
| --- | --- | --- |
| `accepted` | `new_session`: true or false | Once, first |
| `queued` | `position`: 1 or 2 | While waiting, on arrival and on every change |
| `warming` | Empty | When the model is loading |
| `token` | `text` | For each `token` of the worker |
| `end` | `type`: 1 to 5; `reply`: value from document 02 | Last, after a complete answer |
| `error` | `code`, `message` | Last, after anything else |

- **`accepted` is new** and part of architecture 5.5 since v1.3. With `new_session` the page can say that the conversation starts again. Otherwise the visitor still sees the old conversation after 30 minutes, while the bot has forgotten it.
- **`end` has no email link.** The page builds it for type 4 (FR-UNK-02).
- **Keep-alive:** after 15 s without an event the gateway sends an SSE comment, which browsers ignore.

**Why the keep-alive is needed:** a waiting visitor can hear nothing for up to 180 s, a full load and a full answer of the question before. **Tested** with nginx’s read limit set to 3 s: a silent answer was cut off after 3 s without keep-alive, and lasted until the gateway’s own limit with it.

| `code` in `error` | When |
| --- | --- |
| `timeout` | One of the two clocks expired |
| `interrupted` | Any other failure after text was shown |
| `offline` | The question was waiting when the worker became unavailable |
| `error` | Any other failure before text was shown |

## 4. Sessions and history

A session starts with the first accepted question and ends 30 minutes after the last one. Its history holds the last six complete turns.

### Cookie (decided 2026-12-25)

- A visitor who only opens the page gets no cookie. Refused questions do not create a session either.
- `Set-Cookie: standin_session=<id>; Path=/; Secure; HttpOnly; SameSite=Lax`, without `Expires` or `Max-Age` (FR-SES-01).
- The ID and the log ID are 128 random bits each, drawn separately (document 00, section 10).
- An unknown or expired ID is never reused. The visitor gets a new ID, an empty history and `new_session: true`.
- Only an accepted question extends the 30 minutes. Opening the page or a refused question does not.

### History

| Rule | Reason |
| --- | --- |
| A turn is stored only on `done` (document 02) | A half answer would mislead the next one (FR-SES-05) |
| Declined and “I don’t know” turns are stored too | The worker decides what to leave out (document 03, section 6) |
| The answer is stored exactly as it was sent | The worker recognises its own messages by their text |
| Older turns than the last six are deleted at once | Nothing reads them again |
| History is read when the question arrives (decided 2026-12-25) | As in architecture 5.1 |

**Known limit, accepted.** A visitor with two tabs can ask a second question while the first is still being answered. The second one does not see the first answer, so “Since when?” may find nothing.

**Tested:** after nine turns, exactly turns 3 to 8 went to the worker with the ninth. Two visitors never saw each other’s history. After a restart of the gateway a session went on with its history. An expired session got a new cookie and an empty history.

## 5. Queue, clocks and closed tabs

Questions run in order of arrival, one at a time. Whatever ends a question also frees its place at once.

| What happens | Running question | Waiting questions |
| --- | --- | --- |
| `done` | Stored, `end` | Next one starts, the others move up |
| `error` from the worker, or an invalid message | `error` or `interrupted` | Next one starts |
| Visitor closes the tab | `stop` to the worker, not stored | Next one starts |
| Waiting visitor closes the tab | Goes on | Removed, the others move up |
| 60 s generation clock expires | `stop`, `timeout` | Next one starts |
| 120 s load clock expires | `stop`, `timeout` | All end with `timeout` |
| Worker connection lost | `error` or `interrupted` | All end with `offline` |
| Worker reports `maintenance`, `engine_down` or `index_down` | Goes on until the worker ends it | All end with `offline` |
| A new worker connection replaces the old one | `error` or `interrupted` | Stay, if the new worker accepts questions |

### Closed tabs (decided 2026-12-25)

This is the requirement FR-CON-05, a plan for later (FUT-06) until requirements v1.0. `stop` already exists for the timeout, and Ollama stops within 0.25 s during an answer (document 03, section 8). A finished answer that nobody read would block the next visitor and enter the history.

- The gateway notices the closed connection, sends `stop`, and starts the next question without waiting for a reply.
- While the model is loading, `stop` ends the question but not the load (document 03, section 9).
- Reloading the page counts as closing it.
- The cleanup belongs to the HTTP response, so it runs however the response ends.
- **Limit:** a phone that loses its network sends no close. Its question then runs to its normal end or to the timeout.

**Tested:** `stop` left the gateway 6 ms after the visitor closed the connection, and 7 ms through nginx with TLS. After 60 connections that were cut within 3 ms of the request, no place in the queue stayed taken.

### No waiting for a lost worker (decided 2026-12-25)

When the worker is not available, waiting questions end at once with the offline message. The gateway does not hold them in case the worker returns.

### Clocks

Document 02, section 7, fixes both clocks. The gateway adds these rules:

- Each clock is one timer in the coordinator. Starting it again replaces the old timer.
- The load clock also starts when a question is sent in the state `loading` and no load clock is running, which is the case after an expired load.
- If the worker goes from `loading` back to `cold`, the load has failed. The load clock stops, and the worker ends the turn with `load_failed`.

**Tested** with short limits: a load of 2.2 s and an answer passed a generation limit of 2 s. An expired load clock ended the running and the waiting question at the same moment. After a stuck answer the next question was answered.

## 6. Worker link and states

The link holds at most one worker connection and one known state. Document 02 fixes the messages, close codes and pings; this section fixes how the gateway carries them out.

1. Compare the `Authorization` header with `hmac.compare_digest`, on bytes, before accepting. A wrong or missing token gets 403.
2. Accept, and wait at most 5 s for `hello`. Read `protocol` first, then check the whole message.
3. Give the new connection to the coordinator, which ends an open turn of the old one. Close the old connection in a background task.
4. Send the first `ping`, then read messages until the connection ends.

- **One task writes.** Every connection has its own outgoing queue and one task that sends from it. `ask`, `stop` and `ping` therefore leave in the order in which the coordinator produced them, and a slow connection never blocks the coordinator.
- **A late end is ignored.** If a replaced connection closes, the coordinator compares it with the current one and does nothing.
- **uvicorn options:** `ws="websockets-sansio"`, `ws_ping_interval` 5, `ws_ping_timeout` 4, `ws_max_size` 65,536, `ws_per_message_deflate` off.

| Worker state | `/status` | New question |
| --- | --- | --- |
| `ready`, `cold` | `online` | Accepted |
| `loading` | `warming` | Accepted, waits for the load |
| `maintenance` | `maintenance` | 503 `offline` |
| `engine_down`, `index_down`, no connection | `offline` | 503 `offline` |

**Warm-up:** `/warmup` sends `warmup` only if the state is `cold` and no load clock is running, and it starts the load clock. Several page views in the same moment therefore cause one message. The route answers 204 in every case, and the page learns the result from `/status`.

**Tested:** after a replacement, the running question ended as interrupted and the new worker got the waiting one. In maintenance, the running answer was finished and stored while the waiting question got the offline message. A warm-up changed the status from online to warming and back.

## 7. Database and turn log

One SQLite file holds five tables. The turn log keeps every readable question and the text its visitor saw, also when the question failed or was refused.

```sql
CREATE TABLE sessions (
  id               TEXT PRIMARY KEY,           -- cookie value
  log_id           TEXT NOT NULL UNIQUE,
  last_question_at TEXT NOT NULL
) STRICT;
CREATE INDEX sessions_last ON sessions (last_question_at);

CREATE TABLE turns (                           -- history, at most six per session
  id         INTEGER PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
  question   TEXT NOT NULL,
  answer     TEXT NOT NULL
) STRICT;
CREATE INDEX turns_session ON turns (session_id, id);

CREATE TABLE turn_log (                        -- alpha and beta only
  id             INTEGER PRIMARY KEY,
  created_at     TEXT NOT NULL,
  log_id         TEXT,                         -- null if refused without a session
  request_id     TEXT,                         -- null if refused
  outcome        TEXT NOT NULL,
  response_type  INTEGER,
  reply          TEXT,
  question       TEXT NOT NULL,
  answer         TEXT NOT NULL,                -- as shown, also partial or empty
  queue_ms       INTEGER,
  ttft_ms        INTEGER,
  total_ms       INTEGER,
  cold           INTEGER,                      -- 1 if the turn waited for a load
  chunks         TEXT,                         -- JSON: chunk IDs and scores
  best_dense     REAL,
  best_bm25      REAL,
  timings        TEXT,                         -- JSON: the worker's own timings
  engine         TEXT,
  engine_version TEXT,
  model          TEXT,
  model_digest   TEXT,
  prompt_version TEXT,
  build_id       TEXT
) STRICT;
CREATE INDEX turn_log_created ON turn_log (created_at);

CREATE TABLE probes (
  minute TEXT PRIMARY KEY,                     -- 2026-12-25T20:31Z
  result TEXT NOT NULL CHECK (result IN ('up', 'down', 'maintenance'))
) STRICT;

CREATE TABLE months (
  month       TEXT PRIMARY KEY,                -- 2026-12
  up          INTEGER NOT NULL,
  down        INTEGER NOT NULL,
  maintenance INTEGER NOT NULL
) STRICT;
```

Times are text in UTC, such as `2026-12-25T20:31:05Z` (document 00, section 10). All have the same length, so comparing the text compares the time.

### What is logged (decided 2026-12-25)

| `outcome` | `response_type` | `answer` |
| --- | --- | --- |
| `done` | From `reply` | The whole answer |
| `closed_tab`, `timeout`, `load_timeout`, `interrupted`, `invalid_message` | `null` | The part that was shown |
| An error kind of the worker, such as `engine_error` | `null` | The part that was shown |
| `empty`, `too_long` | 1 | Empty |
| `offline`, `busy` | `null` | Empty |

- **One row per readable question.** The only questions without a row are those the gateway cannot read: a body over 64 KiB or invalid JSON (section 3).
- An empty `answer` in the last two rows means that only a fixed message was shown. `outcome` says which one.
- `ttft_ms` runs from the request to the first `token`, without the time in the queue. NFR-PERF-01 uses the rows with `cold` 0.
- `engine`, `model`, `model_digest` and `prompt_version` come from `hello`; `build_id` and `engine_version` come from `done`.
- The session row holds the cookie value and the log ID together. When it is deleted, nothing connects the log to a cookie any more.
- With `turn_logging` off, no row is written, and the gateway deletes all existing rows at start (FR-LOG-03). **Switching it off by accident therefore deletes the log.**

**Reading the log:** there is no command for it. The `sqlite3` program can read the file while the gateway runs. `07-deploy.md` gives the full command, because it fixes the path and the user:

```sql
SELECT created_at, outcome, question, answer FROM turn_log ORDER BY id;
```

Copies made in this way are Sitki’s to delete within 7 days (decided 2026-12-25). The gateway also deletes its own rows after 7 days (decided 2026-12-25, section 8).

### SQLite settings

| Setting | Value | Reason |
| --- | --- | --- |
| `journal_mode` | `WAL` (write-ahead logging) | A second program can read while the gateway writes |
| `synchronous` | `NORMAL` | A power cut may lose the last turns, but does not damage the file |
| `foreign_keys` | On | Deleting a session deletes its turns |
| `secure_delete` | On | SQLite otherwise leaves deleted text in the file |
| `busy_timeout` | 2,000 ms | A short lock does not fail a turn |
| File mode | 600 | Only the service user can read it |

- **Deleting really deletes.** Tested with 300 marked rows: with SQLite’s default, all marked texts were still in the file after the delete. With `secure_delete` and a checkpoint of the write-ahead log, none was left. Housekeeping therefore ends with `PRAGMA wal_checkpoint(TRUNCATE)`.
- **SQL runs on the event loop**, without a thread. Storing the longest possible turn took 0.02 ms at the median and 3.6 ms at most in 3,000 runs in Claude’s workspace. edge will be slower, but there is room.
- **Schema changes** are numbered scripts in `store.py`. `PRAGMA user_version` holds the last number, and each script runs at start in one transaction. If the file is newer than the code, the gateway exits with code 78.

## 8. Availability and housekeeping

The gateway records one result per minute, sums up each month when it ends, and deletes old data by itself.

### Minute probe

At the start of each UTC minute the gateway sends `ping` and waits up to 5 s for `pong`.

| Result | When |
| --- | --- |
| `up` | `pong` with `ready`, `cold` or `loading` |
| `maintenance` | `pong` with `maintenance` |
| `down` | Any other state, no `pong` in time, or no connection |

The `ping` after `hello` (document 02, section 5) is not recorded. If the clock is set back, the first result for a minute stays.

### Monthly summary

ADR-10 stays as it is (decided 2026-12-25):

```text
down         = minutes in the month − up − maintenance
availability = up / (minutes in the month − maintenance)
```

- Minutes without a row count as down, because the gateway itself was off.
- **The launch month shows a low value**, because the minutes before the launch count as down. Accepted: Sitki reads the figures himself and ignores that month.
- The gateway writes a summary for every finished month since the first probe. A month in which it never ran gets a row with only down minutes.
- For the running month, the command uses the minutes that have passed so far (decided 2026-12-25). Otherwise it would show about 50% in the middle of a perfect month.

`standin-gateway availability` prints one line per month and the running month last. It opens the file read-only, so it works while the gateway runs.

**Tested** with an invented January 2027: two hours without rows and one day of maintenance gave 99.722%, the value worked out by hand. A second run changed nothing.

### Jobs

| Job | Every | Deletes or writes |
| --- | --- | --- |
| Sessions | 10 min | Sessions without a question for more than 30 minutes, with their turns |
| Turn log | 1 h | Rows older than 7 days (FR-LOG-02) |
| Availability | 24 h | Missing monthly summaries first, then probe rows older than 30 days in summarised months |

- Each job also runs once at start, before the first request.
- **Probe rows can live up to 32 days.** On 31 January the row of 1 January is 30 days old, but January has no summary yet. The job runs once a day, which adds up to one more day. NFR-AVL-02 allows this since requirements v1.1.

## 9. Start, stop, settings and log

`standin-gateway run` starts one uvicorn process on `127.0.0.1:8000`. All its times, limits and texts are in the settings file.

### Start

1. Read settings and the bridge token. Exit with code 78 if something is missing.
2. Open the database and apply schema changes.
3. If `turn_logging` is off, delete all rows of the turn log.
4. Run each housekeeping job once, then start the jobs and the probe in a `TaskGroup`.
5. Listen. The site shows `offline` until the worker connects.

### Stop

On `SIGTERM`, uvicorn accepts no new connections and closes the worker’s WebSocket. The coordinator treats this as a lost worker, so every open stream ends with an error by itself, and no extra shutdown code is needed for it. `timeout_graceful_shutdown` is 5 s as a safety net.

**Tested:** with one running and one waiting question, both visitors got their error, and the process ended after 0.14 s. uvicorn then ends itself with the signal `SIGTERM`, not with exit code 0; `07-deploy.md` checks that systemd counts this as a normal stop.

### Settings

```toml
# config/standin.toml: keys added by this document
[gateway]
port = 8000
database = "/var/lib/standin/standin.db"   # final path in 07-deploy.md
keepalive_s = 15
max_body_bytes = 65536
shutdown_s = 5
session_idle_min = 30
session_cleanup_min = 10
log_keep_days = 7
log_cleanup_min = 60
probe_keep_days = 30
probe_cleanup_h = 24

[gateway_texts]
empty = "Please type a question first."
too_long = "That question is too long. Please use at most 500 characters."
bad_request = "I could not read that request. Please reload the page and try again."
busy = "Other visitors are ahead of you. Please try again shortly."
offline = "I'm offline at the moment. Please try again later."
timeout = "That took too long, so I stopped. Please try again."
interrupted = "The answer was cut off. Please ask again."
error = "Something went wrong. Please try again."
```

- `queue_waiting`, `generation_timeout_s`, `warmup_timeout_s` and `turn_logging` already exist (document 00, section 6).
- The address `127.0.0.1` is fixed in the code, so that no setting can open the gateway to the network (NFR-SEC-01).
- The six turns and 500 characters are constants in `protocol/` (document 02, section 4).

### Process log

| Event | Level | Fields |
| --- | --- | --- |
| `question_refused` | INFO | Code |
| `turn_end` | INFO | Request ID, outcome, type, queue, first-token and total time |
| `turn_invalid_message` | WARNING | Request ID, error kind |
| `worker_connected`, `worker_lost` | INFO, WARNING | Protocol version, build ID; close code |
| `worker_refused` | WARNING | Reason: token, version or `hello` |
| `state` | INFO | Old and new state |
| `load_timeout` | WARNING | Number of questions ended |
| `job_done` | INFO | Job, rows deleted, months written |
| `turn_log_cleared` | WARNING | Rows deleted because `turn_logging` is off |

No event holds a question, an answer, a cookie, a log ID or an address (document 00, section 7).

## 10. Review questions, changes and open checks

Sitki answered every question on 2026-12-25. The checks at the end of this section are still open.

### Answered after the first draft (2026-12-25)

| # | Question | Answer | Section |
| --- | --- | --- | --- |
| Q1 | Does the automatic deletion after 7 days stay? | Yes. FR-LOG-02 requires it, and the data notice must also be true when nobody deletes by hand. Sitki’s own deletion covers the copies he makes | 7, 8 |
| Q2 | May the running month count only the minutes that have passed? | Yes. Finished months follow ADR-10 unchanged | 8 |

### Answered before writing (2026-12-25)

| Question | Answer | Section |
| --- | --- | --- |
| What happens to a question when its tab is closed? | It ends, running or waiting. A running one is stopped and not stored | 5 |
| When is the history read? | When the question arrives. A second question may miss the first answer | 4 |
| What do waiting visitors see when the worker disappears? | The offline message, at once | 5 |
| When does a visitor get the cookie? | With the first accepted question | 4 |
| What does the turn log hold for failed and refused questions? | Every question and answer | 7 |
| May alpha questions be kept for longer than 7 days? | No. Sitki deletes his copies within 7 days, and the data notice stays as it is | 7 |
| From when does availability count? | As in ADR-10. Sitki ignores the first month | 8 |

### Changes to approved documents

These follow from this document and were made with its approval on 2026-12-25: requirements v1.1, architecture v1.3 and document 02 v1.2.

| Document | Before | Change |
| --- | --- | --- |
| Requirements, FUT-06 and 3.5 | A closed tab holds the GPU until its answer ends | Moves into v1 as FR-CON-05: closing the tab ends the question |
| Requirements, FR-LOG-01 | One log entry for each turn | Also for refused and failed questions, with `outcome` |
| Requirements, NFR-AVL-02 criterion 2 | Per-minute results are deleted after 30 days | After 30 days and once the month is summarised, at most 32 days |
| Architecture 5.1 | History is loaded before the queue check | After it, still on arrival |
| Architecture 5.5 | Five events | Six, with `accepted` |
| Architecture 6 | nginx read timeout above 60 s plus 120 s | Above the 15 s keep-alive is enough |
| Architecture 11, R6 | Closed tabs accepted | Closed |
| Document 02, section 2 | `stop` on a timeout and after an invalid message | Also when the visitor leaves |
| Requirements, NFR-AVL-02 criterion 4; ADR-10 | Nothing about the running month | Only the minutes that have passed count |
| Architecture 4.1 and 7 | One log row per turn; per-minute rows kept for 30 days | One log row per readable question; at most 32 days |

### Open checks

- [ ] Diagram in section 2 on GitHub.
- [ ] Closed tabs with a real phone and browser (`05-web.md`).
- [ ] Write times of SQLite on edge (`07-deploy.md`).
- [ ] systemd and the end by `SIGTERM` (`07-deploy.md`).
- [ ] **For `06-eval-and-ci.md`:** NFR-QA-04 turns logged alpha questions into a lasting test suite, but no copy may outlive 7 days. The suite therefore needs questions in Sitki’s own words, or NFR-QA-04 must change.

## 11. Tests, traceability and sources

The coordinator, the store and the jobs are unit tests with an injected clock. The rest runs end to end over real HTTP and WebSocket connections with the fake engine.

| Requirement or decision | Met by | Test level | Section |
| --- | --- | --- | --- |
| FR-UI-04, FR-RSP-01 type 1 | Input guard | End to end | 3 |
| FR-STR-01, FR-UI-06 | Stream events, error codes, keep-alive | End to end | 3 |
| FR-SES-01 | Cookie, 30 minutes | Unit, end to end | 4 |
| FR-SES-02, FR-SES-03 | Six turns from the gateway’s own store | Unit, end to end | 4, 7 |
| FR-SES-04 | Session job every 10 minutes | Unit | 8 |
| FR-SES-05 | Stored only on `done` | End to end | 4, 5 |
| FR-CON-01, FR-CON-02 | Coordinator, 503 `busy` | Unit, end to end | 3, 5 |
| FR-CON-03, FR-CON-04 | Two clocks | Unit, end to end | 5 |
| FR-CON-05 | Closed tab ends the question | End to end | 5 |
| FR-AVL-01, FR-AVL-02, FR-MOD-02 | State table, `/status`, `/warmup` | End to end | 6 |
| FR-LOG-01 to 03 | Turn log, deletion, `turn_logging` | Unit, end to end | 7, 8 |
| FR-LOG-05 | Fixed event fields; canary test | End to end | 9 |
| NFR-AVL-01, NFR-AVL-02 | Probe, summaries, `availability` command | Unit | 8 |
| NFR-PERF-01 | `ttft_ms`, `queue_ms`, `cold` | Unit | 7 |
| NFR-SEC-01, NFR-SEC-02 | Fixed address; token check, replacement | End to end | 6, 9 |
| NFR-PRIV-02 | One cookie, only after a question | End to end | 4 |

**Sources**

- Everything marked Tested: Claude’s workspace, 2026-12-25, with the versions in section 1. One difference: the prototype stored times as numbers, and the schema of section 7 was then run separately.
- Shutdown order and the exit signal: read in the installed source of uvicorn 0.58.0, 2026-12-25, and confirmed by the test in section 9.
- Not tested here: the token check, `hello`, the version check and the pings, which document 02 tested; and the timer of the minute probe and the process log events, which need the real code.

## Appendix A. Change history

| Version | Date | Changes |
| --- | --- | --- |
| 1.0 | 2026-12-25 | Approved by Sitki. Q1 and Q2 answered. The requirements, the architecture and document 02 now contain the changes of section 10. |
| 0.1 | 2026-12-25 | First draft. Seven questions answered by Sitki before writing. |
