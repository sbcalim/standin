# standin: Software Design 02, Bridge Protocol

2026-12-25 · Sitki

## 1. Introduction

The gateway and the worker exchange ten strictly checked JSON messages over one WebSocket, one question at a time. Every accepted question ends in exactly one `done` or `error`.

| Field | Value |
| --- | --- |
| Document | `docs/design/02-bridge-protocol.md` |
| Version | 1.2 |
| Date | 2026-12-25 |
| Author | Claude (drafted), Sitki (owner, reviewer) |
| Status | Approved by Sitki on 2026-12-24; v1.1 holds the changes from document 03, approved by Sitki on the same day; v1.2 holds the change from document 04, approved by Sitki on 2026-12-25 |
| Inputs | `docs/requirements.md` v1.0, `docs/architecture.md` v1.1, design documents 00 and 01 v1.0 |
| Next document | `docs/design/03-worker.md` |

**Decided** means Sitki has agreed. Everything else was **Proposed** by Claude; Sitki accepted it by approving this version on 2026-12-24. **Tested** means Claude ran it on 2026-12-23 with a small gateway and worker on localhost: Python 3.14.6, FastAPI 0.168.4, uvicorn 0.58.0, websockets 17.4, pydantic 2.14.4. The prototype is not part of the repository, and nginx and TLS (Transport Layer Security) were not in the path.

**Not here:** how the worker chooses a reply and builds the prompt (`03-worker.md`); the queue, sessions and database (`04-gateway.md`); the events and texts of the browser stream (`05-web.md`).

## 2. One complete turn

The gateway sends `ask`; the worker answers with one or more `token` messages and then `done`. This example starts with the model not loaded.

```mermaid
sequenceDiagram
  autonumber
  participant G as Gateway
  participant W as Worker
  G->>W: ask (id, question, history)
  Note over G: 120 s load clock runs
  W-->>G: state loading
  W-->>G: state ready
  Note over G: 60 s generation clock starts
  W-->>G: token (id, text)
  W-->>G: token (id, text)
  W-->>G: done (id, reply, scores, timings)
  Note over G: stores the turn
```

The messages of a short turn, with the mock person of document 01:

```json
{"type": "ask", "id": "019b4d2e-7c10-7a3b-8f21-5d0c9e6b4a17", "question": "What is GrowBus written in?", "history": []}
{"type": "token", "id": "019b4d2e-7c10-7a3b-8f21-5d0c9e6b4a17", "text": "GrowBus, which I maintain, is written in C++20."}
{"type": "done", "id": "019b4d2e-7c10-7a3b-8f21-5d0c9e6b4a17", "reply": "answer", "chunks": [{"id": "work-tallgrass/1", "score": 0.032}], "best_dense": 0.71, "best_bm25": 6.4, "timings": {"retrieval_ms": 95, "first_token_ms": 1710, "total_ms": 2120, "prompt_tokens": 2980, "output_tokens": 11}, "build_id": "20261222T210000Z-4e5f6a7b", "engine_version": "0.40.25"}
```

**Who writes which text (decided 2026-12-23, Q3).** The worker sends all text of a turn that it completes as `token` messages: generated answers, `fixed` answers, declines, “I don’t know” and “the rest is coming soon”. The gateway treats them all alike. It still owns the messages for cases where the worker cannot speak: empty or too long input, busy, offline, timeout and interrupted answer.

### Rules for a turn

1. The gateway has at most one open turn. A second `ask` during an open one gets `error` with the kind `busy`.
2. The worker ends every `ask` that it accepts with exactly one `done` or `error`, also after `stop`.
3. A `done` without any `token` before it is invalid, because the visitor would see nothing.
4. The gateway stores the turn only on `done` (FR-SES-05).
5. All `token` texts of one turn together hold at most 4,000 characters. The worker ends generation there, as it does at the 400-token cap. The gateway checks the sum as well.

### `stop` and late messages

- On a timeout, the gateway shows the error, sends `stop` and may send the next `ask` at once. It does not wait for the worker to confirm.
- When the visitor closes the tab, the gateway does the same, without showing an error (decided 2026-12-25, `04-gateway.md`).
- The worker cancels the generation and sends `error` with the kind `stopped`. It starts a new `ask` only when the cancelled one has ended.
- The gateway drops well-formed messages whose request ID is not the open turn. The worker ignores a `stop` for a turn that is not running.

**Tested:** `stop` in the middle of an answer cancelled it, and its late `token` and `error` messages were dropped. With a stuck worker and a second question waiting, the first visitor got the timeout error and the second an answer (FR-CON-03 criterion 1). Ollama really stops generating: measured on the desktop on 2026-12-24 (R5, `03-worker.md`).

## 3. Messages

Each message is one flat JSON object in one WebSocket text frame. The field `type` selects the schema, and there is no separate envelope. The schemas are frozen pydantic models in `src/standin/protocol/`, in strict mode, and reject unknown fields.

- **Every field is required.** A field without a value is sent as `null`, so a forgotten field is an error and not a silent gap.
- **`id`** is the request ID, a UUIDv7 made by the gateway. In `ping` and `pong` it identifies the ping.
- **Text lengths** count Unicode characters, as Python’s `len` does. JavaScript counts an emoji as two, so `05-web.md` must count the same way as the server.
- **Names** in the tables below are strings of 1 to 100 characters.

### Gateway to worker

| Type | Field | Value |
| --- | --- | --- |
| `ask` | `id` | Request ID |
|  | `question` | 1 to 500 characters |
|  | `history` | 0 to 6 complete turns, oldest first, each with `question` (1 to 500) and `answer` (1 to 4,000 characters) |
| `warmup` | none | Load the model if it is not loaded and not in maintenance |
| `stop` | `id` | The turn to cancel |
| `ping` | `id` | Sent once after connecting and then every minute (section 6) |

### Worker to gateway

| Type | Field | Value |
| --- | --- | --- |
| `hello` | `protocol` | Protocol version, an integer; 1 for this document |
|  | `state` | Worker state (section 7) |
|  | `engine`, `model`, `model_digest`, `prompt_version`, `build_id` | Names. They hold for every turn of this connection, except `build_id` |
| `state` | `state` | The new worker state, sent on every change |
| `token` | `id`, `text` | 1 to 4,000 characters. A `fixed` answer or a decline may be one single `token` |
| `done` | `id`, `reply` | How the turn ended; see below |
|  | `chunks` | 0 to 5 objects with the chunk `id` and its fused `score`, best first |
|  | `best_dense`, `best_bm25` | The raw scores that the thresholds use (ADR-05); `null` without retrieval |
|  | `timings` | `retrieval_ms`, `first_token_ms`, `total_ms`, `prompt_tokens`, `output_tokens`; `null` where the step did not run. `output_tokens` is also `null` when the worker cancelled the model |
|  | `build_id` | The build that this turn used |
|  | `engine_version` | `null` if the model was not called |
| `error` | `id`, `kind` | Kind from section 8 |
|  | `error_type`, `where`, `safe_text` | Error class or `null`; up to 10 code locations; text of the safe types in document 00, section 7.1, up to 500 characters, or `null` |
| `pong` | `id`, `state` | ID of the `ping`; the current worker state |

`done` carries no section IDs, because a chunk ID starts with its section ID (document 01, section 5). It carries no model or prompt version either: the gateway takes those from `hello` when it writes the turn log (FR-LOG-01). `build_id` is the exception, because a new build can go live while the worker runs.

### `reply` values

The worker sends one value, and `protocol` derives the response type of FR-RSP-01 from it. Two separate fields could contradict each other.

| `reply` | Response type | Email link |
| --- | --- | --- |
| `other_language` | 1, rejected input | No |
| `injection` | 2, injection | No |
| `off_topic` | 3, off-topic | No |
| `not_known` | 4, not known | Yes |
| `not_written` | 4, not known (FR-UNK-03) | Yes |
| `answer` | 5, answer | No |
| `answer_incomplete` | 5, answer, ending with “the rest is coming soon” | No |
| `answer_fixed` | 5, answer from a `fixed` section | No |

**Tested:** the schemas rejected an extra field, an unknown type, a message in the wrong direction, seven history turns, a number sent as text, a missing `null` field, half an emoji (a lone surrogate) and 5,000 nested brackets. Two things pass: a repeated JSON key, where one of the values is kept and still checked, and a UUID of another version. Neither is a risk, so there is no extra check.

## 4. Size limits

A message larger than 256 KiB to the worker, or 64 KiB to the gateway, closes the connection before its content is parsed. No valid message can reach either limit.

| Direction | Largest valid message | Bytes, measured | Limit | Set with |
| --- | --- | --- | --- | --- |
| To the worker | `ask` with six full turns, only control characters | 165,252 | 262,144 | `max_size` in websockets |
| To the gateway | `token` with 4,000 control characters | 24,070 | 65,536 | `ws_max_size` in uvicorn |

Control characters are the worst case, because JSON writes each one as six bytes. The same `ask` in plain English letters has 27,752 bytes.

- **Two layers.** The library limit protects memory. The field lengths of section 3 decide what is valid.
- **Compression is off on both sides.** The messages are small, and a compressed message could expand to a much larger one in memory.
- **The limits are constants in `protocol/`**, not settings. Changing a field length changes the protocol, and two machines with different values would reject each other’s messages (decided 2026-12-23, Q6).

**Tested:** an oversized message ended the connection in both directions, the visitor got an error at once, and the worker reconnected by itself.

## 5. Connecting

A connection counts only after a valid token and a valid `hello`. Until then the old connection, if there is one, stays in use.

1. The worker opens `wss://ask.sbcalim.com/ws/worker` with the header `Authorization: Bearer <token>`.
2. The gateway compares the header with `hmac.compare_digest`, on bytes, before it accepts the WebSocket. A wrong or missing token gets HTTP 403 and a log line without the token (NFR-SEC-02).
3. The worker sends `hello` within 5 seconds. Anything else as the first message closes the connection.
4. The gateway reads the protocol version first, with a small model that ignores all other fields. A `hello` of another version may have fields that this one does not know.
5. The gateway checks the full `hello`, makes this connection the current one and closes the old one in a background task. An open turn on the old connection ends as interrupted.
6. The gateway sends a first `ping`. This tells the worker that its `hello` was accepted.

### Protocol version

**Decided 2026-12-23 (Q2, Q5):** if the versions differ, the gateway closes with code 4001 and both sides log it. The worker keeps running and tries again every 60 s. Until the versions match, the site shows offline.

The versions must be equal, because unknown fields are rejected and so every schema change breaks the older side. Any change to a message, a value list or a length therefore raises the version by one. The names `type` and `protocol` in `hello` may never change.

The two machines can be updated in either order, and the connection recovers without a manual step (FR-AVL-03):

- **Worker last:** the updated worker connects as soon as it starts.
- **Gateway last:** the waiting worker connects at its next attempt, at most 60 s after the gateway is back.

### Close codes

| Code | Sent by | Meaning | What the worker does |
| --- | --- | --- | --- |
| 4001 | Gateway | Different protocol version | Waits 60 s, then reconnects |
| 4002 | Gateway | No valid `hello` within 5 s | Reconnects with backoff |
| 4003 | Gateway | Replaced by a newer connection | Waits 60 s, then reconnects |
| 1001 | Worker | Worker shuts down | Exits |
| 1009 | Library | Message too large | Reconnects with backoff |
| 1011, 1012, 1006, others | Library or network | Ping timeout, gateway restart, lost connection | Reconnects with backoff |

**Why 60 s after 4003:** a worker that can still read this code is alive, so a second worker must be running with the same token. With a short delay the two would replace each other every few seconds.

**Tested:** a wrong token got 403. With different versions, and an unknown field in `hello`, the worker got 4001, tried again after 60 s, and connected by itself once the gateway had the same version. A new connection took over at once, also when the old worker was frozen.

## 6. Liveness and reconnecting

Each side sends a WebSocket ping every 5 seconds and gives up after 4 seconds without a reply. The gateway then notices a dead worker within about 9 seconds, inside the 10 seconds of FR-AVL-01 (decided 2026-12-23, Q7).

### Two kinds of ping

|  | WebSocket ping | `ping` message |
| --- | --- | --- |
| Question it answers | Is the other process alive and connected? | Can the worker answer visitors now? |
| Sent by | Both sides, by the library | Gateway only |
| When | Every 5 s | After `hello`, then every minute |
| Reply | Automatic, no code of ours | `pong` with the worker state |
| No reply | After 4 s the connection is closed | After 5 s the minute counts as `down`; the connection stays |
| Used for | Offline state (FR-AVL-01) | Availability record (NFR-AVL-02) |

**Tested** by freezing one process while the other kept running:

| uvicorn implementation | Interval and timeout | Dead worker noticed after |
| --- | --- | --- |
| `websockets-sansio` | 5 s and 10 s | 14.7 s |
| `websockets-sansio` | 5 s and 5 s | 9.7 s |
| **`websockets-sansio` (chosen)** | **5 s and 4 s** | **8.6 to 8.9 s** |
| `websockets` (older) | 5 s and 5 s | 19.8 s |

- The library timeout starts at the ping, not at the last sign of life. “Ping every 5 s, offline after 10 s” from the architecture must therefore not be entered as 5 and 10.
- The gateway names the implementation, `ws="websockets-sansio"`, instead of relying on `auto`. The older one took too long to report the loss.
- The worker noticed a frozen gateway after 11.7 s with 5 and 5. No requirement limits this direction.
- The pings also keep the connection open through nginx, whose read timeout must stay well above 5 s (`07-deploy.md`).

### Reconnecting

After a lost or refused connection the worker waits 1, 2, 4, 8, 16, 32 and then 60 seconds. Each delay is multiplied by a random factor between 0.5 and 1, so it never exceeds 60 s (FR-AVL-03). A wrong token is retried in the same way. After the close codes 4001 and 4003 the delay is always 60 s.

**The backoff resets on the first valid message from the gateway**, which is the `ping` of section 5, step 6. Sending `hello` is not enough: a gateway that refuses every `hello` would be asked again about once per second.

The worker uses its own loop, not the automatic reconnect of the websockets library, because the delay depends on the close code.

**Tested:** after a gateway restart the worker reconnected without help, and its backoff was reset.

## 7. Worker states and timers

The worker reports one of six states, and the gateway derives from it what visitors see, what the availability record says and which clock runs.

| Worker state | Meaning | `/status` | Availability | Accepts `ask` |
| --- | --- | --- | --- | --- |
| `ready` | Model loaded | `online` | `up` | Yes |
| `cold` | Model not loaded | `online` | `up` | Yes, and starts loading |
| `loading` | Model is loading | `warming` | `up` | Yes, waits for the load |
| `maintenance` | Switched off by Sitki | `maintenance` | `maintenance` | No |
| `engine_down` | Ollama not reachable | `offline` | `down` | No |
| `index_down` | Qdrant not reachable | `offline` | `down` | No |
| No connection | No valid `hello`, or connection lost | `offline` | `down` | No |

- **`index_down` is new.** R11 asks for it, but the architecture lists only `engine_down`. A separate state shows in the log which service failed.
- If several states apply, the worker reports the first of: `maintenance`, `index_down`, `engine_down`, `loading`, `cold`, `ready`.
- When `/warmup` arrives, the gateway sends `warmup` only in the state `cold`. The worker answers with `state`, and loads at most once at a time.
- An `ask` that crosses a state change on the way gets `error` with the kind `maintenance` or `unavailable`.

### Timers

Both clocks run in the gateway and use the monotonic clock. The `state` messages switch between them, so no extra message type is needed.

| Clock | Starts | Ends | On expiry |
| --- | --- | --- | --- |
| Generation, 60 s | `ask` sent in the state `ready`, or `ready` received during a turn | `done` or `error` | `stop`, error to this visitor, next question starts |
| Load, 120 s | `warmup` sent, `ask` sent in the state `cold`, or `loading` received, whichever is first | `ready` | Error to every waiting visitor, and `stop` if a turn is open |

- **A turn has only one clock running.** `loading` during a turn stops the generation clock, and `ready` starts it again from zero.
- **The load clock belongs to the load, not to the question.** A question that arrives 100 s into a load waits at most 20 s more.
- **After an expired load** the load may still finish. The next question starts a new load clock.
- The worker checks that the model is loaded at the start of each turn. If Ollama has dropped it unnoticed, the worker reports `loading` first.
- Retrieval counts towards the 60 s. Waiting in the queue counts towards neither clock.

**Tested** with shortened limits: a 2 s load with a 1 s generation limit still gave an answer (FR-CON-03 criterion 2), and a 2 s load with a 1 s load limit gave the error (FR-CON-04).

## 8. Errors and invalid messages

An invalid message is never processed. It ends the open turn at once where possible, so that no visitor waits for a timeout.

### Error kinds

| `kind` | When |
| --- | --- |
| `invalid_message` | A malformed `ask` with a readable request ID |
| `busy` | An `ask` while another turn is open; a fault in the gateway |
| `maintenance` | An `ask` in maintenance mode |
| `unavailable` | Ollama or Qdrant not reachable |
| `load_failed` | The model did not load |
| `engine_error` | Ollama failed during generation |
| `internal` | Any other exception in the worker |
| `stopped` | Reply to `stop` |
| `shutting_down` | The worker received `SIGTERM` during the turn |

An `error` never contains question or answer text, and never quotes the rejected message (document 00, section 7). The gateway chooses the visitor’s message: “interrupted” if text was already shown, otherwise the general error message.

### What each side does with an invalid message

| Received by | Message | Reaction |
| --- | --- | --- |
| Worker | Malformed `ask` with a readable request ID | Replies with `error`, kind `invalid_message` (decided, Q1) |
| Worker | Anything else: other types, malformed messages, binary frames | Drops it and logs the event without its content (NFR-SEC-03) |
| Gateway | Invalid message during a turn | Ends the turn with an error, sends `stop`, stores nothing, keeps the connection (decided, Q4) |
| Gateway | Invalid message with the readable ID of another turn, or without an open turn | Drops and logs it |
| Gateway | A second `hello` | Drops and logs it |
| Both | Message above the size limit | The library closes the connection (section 4) |

- **A question over 500 characters** cannot reach the worker through a correct gateway. If it does, it is a malformed `ask` and gets `invalid_message`.
- **The gateway cannot just drop a bad `token`.** The answer would have a gap and would still be stored as complete.
- **An `ask` without a readable ID** leaves the worker nobody to answer. The visitor waits for the 60 s limit. Only a fault in the gateway can cause this.

**Tested:** a malformed `ask` and a 501-character question each gave the visitor an error within 0.01 s. A `token` with an extra field and a binary frame each ended the turn, and the next question was answered. The marked text in the bad `token` appeared in neither log.

## 9. Settings

The times of the connection are settings; the shape and size of the messages are not.

```toml
# config/standin.toml: keys added by this document
[bridge]
url = "wss://ask.sbcalim.com/ws/worker"   # for local tests, ws://127.0.0.1:8000/ws/worker in config/local.toml
open_timeout_s = 10
hello_timeout_s = 5
ping_interval_s = 5
ping_timeout_s = 4        # interval + timeout must stay below 10 (FR-AVL-01)
pong_timeout_s = 5        # reply to the ping message
close_timeout_s = 2
backoff_max_s = 60        # also the fixed wait after close codes 4001 and 4003
```

- `generation_timeout_s` and `warmup_timeout_s` already exist under `[gateway]` (document 00, section 6).
- Both processes check at start that interval plus timeout is below 10 s, and exit with code 78 if not.
- The worker accepts `ws://` only for `127.0.0.1` and `localhost`. Any other address without TLS ends it with code 78, so the token never travels unencrypted.
- The token stays in `STANDIN_BRIDGE_TOKEN` (document 00, section 6).

## 10. Review questions, changes and open checks

Sitki answered every question on 2026-12-23.

| # | Question | Answer | Section |
| --- | --- | --- | --- |
| Q1 | What happens to a malformed `ask` with a readable ID? | `error` with the kind `invalid_message` | 8 |
| Q2 | What happens when the protocol versions differ? | The gateway refuses the connection with its own close code. The first answer for the worker, exit code 78, was replaced by Q5 | 5 |
| Q3 | Who sends the texts that the model does not write? | The worker sends all of them | 2 |
| Q4 | What does the gateway do with an invalid message during an answer? | End the turn, keep the connection | 8 |
| Q5 | Exit 78 on a version mismatch breaks FR-AVL-03. Amend the requirement? | No. The worker retries every 60 s, which meets FR-AVL-03 and recovers by itself | 5 |
| Q6 | Keep field and message sizes as constants in `protocol/`, although document 00 puts limits in the settings file? | Yes, because they are part of the protocol version | 4 |
| Q7 | Use 5 s and 4 s for the ping instead of “10 s of silence”? | Yes, because 5 and 5 leaves no margin to the 10 s of FR-AVL-01 | 6 |

### Changes to approved documents

These follow from this document and were made with its approval on 2026-12-24.

| Document | Before | Change |
| --- | --- | --- |
| Architecture 4.1, 5.2 and traceability | 10 s of silence means disconnected | Ping every 5 s, 4 s timeout |
| Architecture 5.1 | `done` with a message key for types decided without the model | Text as `token`, then `done` with `reply` |
| Architecture 5.3 | Backoff resets after a successful hello; a replaced worker starts again at 1 s | Resets after the first valid message from the gateway; fixed 60 s after 4001 and 4003 |
| Architecture 5.4 | Every malformed message is dropped; five worker states | `error` for a malformed `ask`; new state `index_down` |
| ADR-08 | The worker repeats the 500-character check as type 1 | It gives `invalid_message` |
| Document 00, section 6 | Limits in the settings file | Exception for protocol sizes |

### Open checks

- [ ] The connection through nginx with TLS: pings, close codes and the 256 KiB `ask` (`07-deploy.md`).
- [x] Ollama stops generating after `stop` (R5, `03-worker.md`).

## 11. Tests and traceability

Unit tests cover the schemas; the rest runs end to end over a real WebSocket on localhost with the fake engine.

| Requirement or decision | Met by | Test level | Section |
| --- | --- | --- | --- |
| FR-RSP-01, FR-UI-06 | `reply` values and the derived response type | Unit | 3 |
| FR-SES-02 | `history` with at most 6 turns | Unit | 3 |
| FR-SES-05 | Turn stored only on `done`; invalid messages end the turn | End to end | 2, 8 |
| FR-CON-01, FR-CON-03 | One open turn; generation clock; `stop` | End to end | 2, 7 |
| FR-CON-04 | Load clock, switched by `state` | End to end | 7 |
| FR-AVL-01, FR-AVL-02 | Ping settings; state table | End to end | 6, 7 |
| FR-AVL-03 | Backoff and its reset; retry after a version mismatch | End to end | 5, 6 |
| FR-MNT-01, FR-MOD-02 | `maintenance` state; `warmup` | End to end | 7 |
| FR-KB-04, FR-LOG-01 | Fields of `hello` and `done` | Unit | 3 |
| FR-LOG-05 | `error` without visitor text; canary test | End to end | 8 |
| NFR-AVL-02 | `ping` and `pong` every minute | End to end | 6, 7 |
| NFR-SEC-02 | Token check, replacement of the old connection | End to end | 5 |
| NFR-SEC-03 | Closed set of strict schemas, size limits | Unit, end to end | 3, 4, 8 |
| R11 | `index_down` | End to end | 7 |

## 12. Sources

- Everything marked Tested: Claude’s workspace, 2026-12-23, with the versions in section 1.
- Names and defaults of the library options (`ws_max_size`, `ws_ping_interval`, `max_size`): read in the installed source of uvicorn 0.58.0 and websockets 17.4, 2026-12-23.

## Appendix A. Change history

| Version | Date | Changes |
| --- | --- | --- |
| 1.2 | 2026-12-25 | Change from software design 04: the gateway also sends `stop` when a visitor closes the tab. The messages are unchanged, so the protocol version stays 1. |
| 1.1 | 2026-12-24 | Changes from software design 03: `output_tokens` can be `null` after a cancelled model, and the check of `stop` with Ollama is done. The messages are unchanged, so the protocol version stays 1. |
| 1.0 | 2026-12-24 | Approved by Sitki. The architecture and document 00 now contain the changes of section 10. The diagram check is done. |
| 0.2 | 2026-12-23 | Q5 to Q7 answered. After a version mismatch the worker retries every 60 s instead of exiting with code 78, so FR-AVL-03 needs no exception. |
| 0.1 | 2026-12-23 | First draft. Q1 to Q4 answered by Sitki before writing. |
