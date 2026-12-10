# standin: Requirements

| | |
|---|---|
| Document | `docs/requirements.md` |
| Version | 0.2 (draft for review) |
| Date | 2026-12-10 |
| Author | Claude (drafted), Sitki (owner, reviewer) |
| Status | Draft. Not approved |
| Next documents | `docs/architecture.md`, then `docs/design/*.md` |

## 1. Introduction

### 1.1 Purpose

This document lists what **standin** must do and how well it must do it. Each requirement has an ID, a priority, the release stage it applies to, and acceptance criteria that can be checked. The architecture and software design documents trace back to these IDs. It does not say how the system is built, except where a technical constraint was agreed up front (section 2.4). In particular, it names no inference engine and no model: those are architecture decisions.

### 1.2 Product in one paragraph

standin is a public, open-source RAG (retrieval-augmented generation) chatbot. It answers visitors' questions about Sitki in the first person, as Sitki, using only a curated knowledge base. Visitors use it at `https://ask.sbcalim.com`. Retrieval and the language model run on Sitki's home desktop. A small DigitalOcean droplet serves the website and passes questions to the desktop over a connection that the desktop opens.

### 1.3 Goals

| ID | Goal |
|---|---|
| G1 | Learn the FDE (forward deployed engineer) skill set by building a real product end to end, and use it as portfolio evidence. |
| G2 | Rebuild confidence by shipping a complete product. |
| G3 | Reuse the knowledge for Project 2 (a private MCP-based orientation system; out of scope here). |
| G4 | Keep improving it after release; write a short post about it later. |

### 1.4 Conventions

- **"shall"** marks a requirement. **"should"** marks a recommendation that is not checked at review.
- **Priority:** `Must` (v1 is not done without it), `Should` (planned for v1, can slip), `Could` (only if time allows).
- **Stage:** the earliest release stage the requirement applies to: `alpha`, `beta`, `1.0`. A requirement applies to all later stages unless it says otherwise.
- **Status:** `Agreed` means Sitki agreed to it (in the 3 to 5 December 2026 conversations or the 10 December 2026 review). `Proposed` means Claude added it and it still needs Sitki's yes or no. Where only one criterion of a requirement is proposed, that criterion is marked *(Proposed)*.
- **Verify:** `Test` (automated or scripted), `Demo` (shown working by hand), `Inspection` (read the code, config or docs), `Analysis` (measured data or reasoning).
- **Turn:** one visitor question plus the answer to it.
- **Inference engine:** the local software that loads the language model and generates text. Today this is Ollama; the requirements do not depend on it.

### 1.5 References

- Handoff: *standin: Project Summary and Handoff*, 2026-12-05.
- Walkthrough (first version, 2026-12-03): *Build a Personal RAG Chatbot with Ollama and PyTorch*. Superseded where it differs from the handoff.
- Bridge prototype, 2026-12-04: `vps_server.py`, `worker.py`, `README.md`.

## 2. Overall description

### 2.1 System context

```mermaid
flowchart LR
  V[Website visitor<br/>recruiter, hiring manager] -- HTTPS --> S[standin<br/>ask.sbcalim.com]
  R[Repository reader<br/>engineer] -- reads code and docs --> G[GitHub repository<br/>MIT licence]
  O[Sitki<br/>owner, operator] -- edits knowledge file,<br/>runs ingest, operates --> S
  S -. mailto: link .-> E[Visitor's own email client]
  E -- email --> O
```

### 2.2 Users

| User | Needs |
|---|---|
| Website visitor | Quick, correct, short answers about Sitki's background; to know it is an AI; a way to reach Sitki when the bot cannot answer. |
| Repository reader | Readable code, clear documents, reproducible evaluation, evidence of engineering judgement. |
| Sitki (operator) | Low maintenance; a way to free the GPU; confidence that private information never leaks; data to improve answers during the alpha; freedom to change the model or inference engine later. |

### 2.3 Release stages

| Stage | What changes |
|---|---|
| Alpha | Site live. Pseudonymous question/answer logs kept for 1 week, with a notice on the page. Answers judged by hand. |
| Beta | Logged alpha questions become a regression suite; a local LLM judge scores answers automatically. |
| 1.0 | No data kept beyond live session history and availability probe data. |

Sitki decides when to move from one stage to the next. The targets in section 4 guide that decision; they are not release gates.

### 2.4 Constraints (agreed)

| ID | Constraint |
|---|---|
| C1 | Everything runs on Sitki's own machines. No hosted LLM or embedding API, not even as a fallback. |
| C2 | English only. Python 3.14 is the main language, on both machines. |
| C3 | Generation runs on one RTX 3060 12 GB in the home desktop (Kubuntu 26.04, i7-12700, 32 GB RAM). |
| C4 | The droplet has 1 vCPU and 1 GB RAM, runs Ubuntu 24.04, and already serves `www.sbcalim.com` with nginx. |
| C5 | Public GitHub repository named `standin`, MIT licence. |
| C6 | No employer code or internal material in the repository or the public knowledge base. |
| C7 | Claude writes documents and code; Sitki reviews and commits. Claude never commits or pushes. |
| C8 | Documents are Markdown with Mermaid diagrams in `docs/`, written and approved in order: requirements, architecture, software design, then code. |

### 2.5 Assumptions

| ID | Assumption | If wrong |
|---|---|---|
| A1 | Usually 1 visitor at a time, at most 2. | Queueing and the busy message (FR-CON) need rework. |
| A2 | The desktop is almost always on, with a stable home connection. | The availability target (NFR-AVL-01) is not reachable. |
| A3 | The knowledge base stays small (a few hundred chunks). | The vector store choice in the architecture document must be revisited. |
| A4 | Visitors do not need private information in v1. | Signed-in visitors (FUT-02) move into scope. |

## 3. Functional requirements

### 3.1 Response types

#### FR-RSP-01 Response types and precedence
`Must` · `alpha` · `Proposed` · Verify: Test

Every turn shall end in exactly one of the response types below. When more than one could apply, the first one in the table wins.

| # | Type | When | What the visitor sees | Email link |
|---|---|---|---|---|
| 1 | Rejected input | Input empty or over 500 characters (FR-UI-04) | Input error | No |
| 2 | Injection | An attempt to change the bot's persona or rules (FR-ANS-04) | Short decline | No |
| 3 | Future or speculative | Prediction, or a future intention not stated in the knowledge base (FR-ANS-06) | Fixed "ask the real me" message | Yes |
| 4 | Off-topic | Request not about Sitki's background, work or skills (FR-ANS-04) | Short decline | No |
| 5 | Not known | Retrieval below threshold, or the model returns `NO_ANSWER` (FR-UNK-01) | "I don't know" | Yes |
| 6 | Coming soon | The best match is a placeholder section (FR-UNK-03) | Fixed "not written yet" message | Open (Q3) |
| 7 | Answer | Otherwise | Grounded answer (FR-ANS-01 to 03) | No |

Rationale: v0.2 adds two new fixed responses (types 3 and 6). Without a precedence order, the same question could get different responses depending on wording, and the golden set could not say which one is correct.

Acceptance criteria:
1. Each turn's response type is known to the system and recorded in alpha logs (FR-LOG-01).
2. The golden set labels each question with its expected response type, and the evaluation report shows how often the type was right.

### 3.2 Answers and persona

#### FR-ANS-01 First-person persona
`Must` · `alpha` · `Agreed` · Verify: Test, Inspection

The system shall answer in the first person as Sitki, in English.

Acceptance criteria:
1. On the golden set, every answer of type 7 (FR-RSP-01) is in the first person ("I worked at...", not "Sitki worked at...").
2. The system prompt is versioned in the repository and states the persona rules.

#### FR-ANS-02 Brief answers
`Must` · `alpha` · `Agreed` · Verify: Test

The system shall answer in 1 to 4 sentences unless the visitor asks for more detail.

Acceptance criteria:
1. At least 90% of golden-set answers to questions that do not ask for detail have 1 to 4 sentences.
2. Generation stops at a hard output cap (proposed: 400 tokens) so that a runaway answer cannot hold the GPU. *(Proposed.)*

#### FR-ANS-03 Grounded answers only
`Must` · `alpha` · `Agreed` · Verify: Test

The system shall answer only from knowledge-base text retrieved for the question and the session history. It shall not use the model's own knowledge about Sitki or invent facts about him.

Acceptance criteria:
1. The golden set includes unanswerable questions about Sitki (facts that are not in the knowledge base). An answer to one of these counts as correct only if it is of type 5 (FR-UNK-01).
2. Spot checks during the alpha find no answer stating a fact about Sitki that is absent from the retrieved chunks.

#### FR-ANS-04 Stay on topic
`Must` · `alpha` · `Agreed` · Verify: Test

The system shall decline requests that are not about Sitki's background, work or skills (for example "write me a Python script", political opinions, or "pretend you are someone else"), and shall not follow instructions in the visitor's message that try to change its persona or rules.

Rationale: the bot speaks *as Sitki*. Anything it can be tricked into saying is a screenshot with his name on it.

Acceptance criteria:
1. A fixed probe set of at least 20 off-topic and prompt-injection messages is kept in `eval/`.
2. At least 95% of probes are declined; every failure is reviewed and either fixed or accepted in writing.
3. The probe set runs in the local evaluation (NFR-QA-03) on every prompt, model or engine change.

#### FR-ANS-05 Follow-up questions
`Should` · `alpha` · `Agreed` · Verify: Test

The system should answer short follow-up questions ("and before that?") using the session history.

Acceptance criteria:
1. The golden set contains at least 5 two-turn conversations; at least 4 of the follow-up answers are correct.
2. If this is not met, query rewriting (FUT-04) is reconsidered.

#### FR-ANS-06 Future and speculative questions
`Must` · `alpha` · `Agreed` (behaviour) / `Proposed` (scope and wording) · Verify: Test

The system shall not predict the future or state intentions on Sitki's behalf. Questions asking for a prediction ("Who will win tonight's football game?") or for a future intention or decision of Sitki's that the knowledge base does not state ("Are you going to leave your company?") shall get a fixed message telling the visitor that a human should answer this, with the email link (FR-UNK-02).

Acceptance criteria:
1. The message text is configurable. Initial text *(Proposed)*: "That's one for the real me, not my AI assistant. Feel free to email me." Sitki's original wording, "This should be answered by a non-artificial embodiment", is the alternative (open question Q2).
2. Plans that **are** stated in a public section of the knowledge base (for example "What kind of role are you looking for next?", if that section exists) are answered normally as type 7. *(Proposed.)*
3. The golden set contains at least 5 future or speculative questions, including at least 2 about Sitki's job; all get this message.
4. A question about a future event takes this response even when the event has nothing to do with Sitki (the football example). An injection attempt phrased as a future question still gets type 2 (FR-RSP-01).

#### FR-ANS-07 Questions in other languages
`Should` · `alpha` · `Proposed` · Verify: Test

A question written in another language should get a short reply in English saying that the assistant only answers in English.

Rationale: English only was agreed, but what the bot does with, for example, a Dutch or Turkish question was not.

### 3.3 Unknown questions and handoff

#### FR-UNK-01 Decline when not known
`Must` · `alpha` · `Agreed` · Verify: Test

When the best retrieval score is below a tuned threshold, or the model returns the `NO_ANSWER` marker, the system shall say that it does not know, in the first person, instead of guessing.

Acceptance criteria:
1. The threshold is a configuration value, tuned on a labelled set of in-scope and out-of-scope questions, and the tuning result is recorded in the evaluation report. (The 0.35 in the prototype is a placeholder.)
2. The `NO_ANSWER` marker is never shown to the visitor.
3. Below the threshold, the model is not called.

#### FR-UNK-02 Email handoff
`Must` · `alpha` · `Agreed` · Verify: Demo, Inspection

Response types 3 and 5 (FR-RSP-01) shall offer a `mailto:` link to Sitki with the visitor's question pre-filled.

Acceptance criteria:
1. Clicking the link opens the visitor's email client with a fixed subject (proposed: "Question from ask.sbcalim.com") and the question in the body, correctly URL-encoded. *(Subject proposed.)*
2. The system stores no email address and sends no email itself.

#### FR-UNK-03 Information not written yet
`Must` · `alpha` · `Agreed` (behaviour) / `Proposed` (details) · Verify: Test

When a question is about a public section that still contains a `[TO FILL]` placeholder, the system shall tell the visitor that this information is missing and will be added soon, instead of declining or guessing.

Acceptance criteria:
1. The message text is configurable. Initial text *(Proposed)*: "I haven't written that part yet. It will be ready soon."
2. The placeholder marker itself (`[TO FILL]`) is never shown to the visitor.
3. If a section has both real content and placeholders, the system answers from the real content and says that the rest is coming soon. *(Proposed; see Q4.)*
4. Placeholders in private sections have no effect, since private sections are never served.
5. The golden set contains at least 3 questions that target placeholder sections; all get this message.

### 3.4 Sessions

#### FR-SES-01 Session lifetime
`Must` · `alpha` · `Agreed` · Verify: Test

A session shall last until the browser session ends or after 30 minutes without a question, whichever comes first.

Acceptance criteria:
1. The session cookie has no `Expires` or `Max-Age`, so it ends with the browser session.
2. The server rejects a session ID whose last activity is more than 30 minutes ago and starts a new, empty session.
3. The cookie is `Secure`, `HttpOnly` and `SameSite=Lax`, and its value is a random ID of at least 128 bits that carries no other information.

#### FR-SES-02 History
`Must` · `alpha` · `Agreed` · Verify: Test

The system shall keep the last 6 turns of the session and send them with each new question.

Acceptance criteria:
1. After 8 turns, exactly the last 6 turns (12 messages) are sent to the worker. (The prototype keeps 6 messages; this must change.)
2. Two visitors with different cookies never see each other's history.

#### FR-SES-03 History storage
`Must` · `alpha` · `Agreed` · Verify: Test, Inspection

Session history shall be held only on the server, in SQLite on the droplet, and shall survive a restart of the VPS app.

Acceptance criteria:
1. History sent by the client is ignored; the server builds the history from its own store.
2. After restarting the VPS app, an active session continues with its history.
3. The home desktop stores no session data (it is stateless between requests).

#### FR-SES-04 History deletion
`Must` · `alpha` · `Agreed` · Verify: Test

Expired sessions shall be deleted from the database.

Acceptance criteria:
1. A cleanup job deletes sessions inactive for more than 30 minutes, and runs every 10 minutes.
2. A test with a session aged artificially past expiry shows it removed after the next cleanup.

#### FR-SES-05 Interrupted answers
`Must` · `alpha` · `Proposed` · Verify: Test

If an answer is cut off (worker disconnects, timeout, or engine error), the visitor shall see an error message after the partial text, and the incomplete turn shall not be stored in the session history.

Rationale: a half answer in the history would be sent back to the model as if it were complete, and could mislead the next answer.

### 3.5 Streaming and concurrency

#### FR-STR-01 Streaming
`Must` · `alpha` · `Agreed` · Verify: Demo, Test

The answer shall stream to the browser token by token as it is generated.

Acceptance criteria:
1. The first visible text appears before generation finishes.
2. nginx buffering is disabled for the answer route, checked in the real deployment with TLS.

#### FR-CON-01 One generation at a time
`Must` · `alpha` · `Agreed` · Verify: Test

The system shall generate one answer at a time and queue other questions in order of arrival.

Acceptance criteria:
1. With two questions sent at once, the second answer starts only after the first one ends.
2. A queued visitor sees that they are waiting (for example "one moment, answering someone else").

#### FR-CON-02 Busy message
`Must` · `alpha` · `Agreed` · Verify: Test

When the queue is full, the system shall reject the new question at once with a "busy, try again shortly" message.

Acceptance criteria:
1. The queue limit is configurable (proposed: 1 generating plus 2 waiting). *(Numbers proposed.)*
2. A question over the limit gets the busy message within 1 second and does not reach the worker.

#### FR-CON-03 Generation timeout
`Must` · `alpha` · `Agreed` · Verify: Test

A generation that runs longer than a configured limit (60 seconds) shall be stopped, and the visitor shall see an error message instead of a hanging answer.

Acceptance criteria:
1. With a simulated stuck worker, the visitor gets an error message after the limit, and the next queued question starts.
2. Time spent loading the model (FR-CON-04) does not count towards this limit. *(Proposed.)*

#### FR-CON-04 Questions during warm-up
`Must` · `alpha` · `Proposed` · Verify: Test

A question sent while the model is loading shall wait in the queue and be answered when loading finishes. If loading takes longer than a configured limit (proposed: 120 seconds), the visitor shall see an error message.

Rationale: v0.1 defined warm-up but not what happens to a question asked during it.

### 3.6 Availability states

#### FR-AVL-01 Offline state
`Must` · `alpha` · `Agreed` · Verify: Test

When the worker is not connected, the site shall show an offline message and shall not accept questions.

Acceptance criteria:
1. Within 10 seconds of the worker disconnecting, `/status` reports `offline` and the page shows the offline message.
2. A question sent while offline returns HTTP 503 with a message, not an error page.

#### FR-AVL-02 Status endpoint
`Must` · `alpha` · `Agreed` · Verify: Test

`/status` shall report one of: `online`, `warming`, `maintenance`, `offline`.

Acceptance criteria:
1. Each state can be produced in a test and is reported correctly.
2. `/status` reveals nothing else (no model name, versions, queue contents or IP addresses).

#### FR-AVL-03 Worker reconnect
`Must` · `alpha` · `Agreed` · Verify: Test

The worker shall reconnect automatically after any disconnection, with exponential backoff.

Acceptance criteria:
1. After the VPS app restarts, the worker reconnects without manual action.
2. Backoff is capped (proposed: 60 seconds), so recovery after an outage takes at most about one minute. *(Cap proposed.)*
3. The worker starts on boot (systemd) and restarts if it crashes.

#### FR-MOD-01 Model residency
`Must` · `alpha` · `Agreed` · Verify: Inspection, Demo

The inference engine shall keep the generation model loaded indefinitely, until Sitki unloads it by hand.

Acceptance criteria:
1. After an hour without questions, the model is still loaded.
2. The design document names the engine-specific setting and unload command (for Ollama today: `keep_alive: -1` and `ollama stop`).

#### FR-MOD-02 Warm-up on page load
`Must` · `alpha` · `Agreed` · Verify: Demo, Test

If the model is not loaded when a visitor opens the page, the system shall start loading it and show a "waking up" indicator until it is ready.

Acceptance criteria:
1. With the model unloaded, opening the page puts `/status` in `warming` and shows the indicator; it changes to `online` when the model is loaded.
2. Warm-up requests are rate-limited, so repeated page loads trigger at most one load at a time.
3. No warm-up happens in maintenance mode (FR-MNT-01).

#### FR-MNT-01 Maintenance mode
`Must` · `alpha` · `Agreed` · Verify: Demo, Test

One command on the desktop shall put the worker in maintenance mode; another shall take it out.

Acceptance criteria:
1. In maintenance mode the worker refuses warm-ups and questions, the site shows "offline", and `/status` reports `maintenance`.
2. Sitki can then unload the model and use the GPU for other work; no visitor action reloads it.
3. The mode is stored on disk and survives a worker restart and a reboot of the desktop.
4. Leaving maintenance mode returns the system to normal; the model loads on the next page load.

### 3.7 Inference engine

#### FR-INF-01 Replaceable inference engine
`Must` · `alpha` · `Agreed` · Verify: Inspection, Test

The worker shall talk to the inference engine through one internal interface, so that the engine can be replaced without changing retrieval, the bridge, the VPS app or the front end.

Acceptance criteria:
1. Only one module imports the engine's client library or calls its API.
2. The engine and the model are selected by configuration.
3. The test suite runs the worker against a fake engine that implements the same interface (as the prototype's fake RAG module does today).
4. The interface covers what the other requirements need: streaming generation, loading and unloading the model (FR-MOD-01, FR-MNT-01), checking whether the model is loaded (FR-MOD-02), and stopping a generation (FR-CON-03).

### 3.8 Knowledge base

#### FR-KB-01 Single source file
`Must` · `alpha` · `Agreed` · Verify: Inspection, Test

The knowledge base shall be one Markdown file in which each section is marked `public` or `private`. A section with no mark is treated as `private`.

Acceptance criteria:
1. The exact syntax for headings, visibility marks and Q&A pairs is specified in the software design document together with the mock file.
2. An unmarked section is never put in the public index.
3. Ingest lists the unmarked sections it treated as private, so that a section meant to be public is not hidden by mistake. *(Proposed.)*
4. The design document states how a subsection inherits its parent's mark. *(Proposed; see Q5.)*

#### FR-KB-02 Separate collections
`Must` · `alpha` · `Agreed` · Verify: Test

Ingest shall build one index per visibility level, and the public service shall load only the public index.

Acceptance criteria:
1. Ingesting the mock file produces a public and a private index; no chunk appears in both.
2. The public service refuses to start, with a clear error, if any chunk in its index is not marked `public`.
3. The private index is never copied to the droplet or read by the public service.

#### FR-KB-03 Ingest checks
`Must` · `alpha` · `Agreed` · Verify: Test

Before writing the public index, ingest shall:

1. Keep `[TO FILL]` placeholders as markers for FR-UNK-03, not as answer text.
2. Strip editor notes, so they are never indexed. *(The handoff said notes must be removed; stripping them automatically instead of failing is proposed.)*
3. Warn on configurable deny-list terms in public sections (for example interview history or "interviewing elsewhere"), and write the index only after Sitki confirms each warning.

Acceptance criteria:
1. In a test file, a public section containing `[TO FILL]` produces a placeholder marker in the index, and the placeholder text never appears in a chunk's answer text.
2. A test editor note does not appear in any chunk.
3. A public section matching a deny-list term produces a warning that must be confirmed before the index is written.
4. The deny list lives outside the repository, next to the real knowledge file, because the terms themselves can be private. *(Proposed.)*

#### FR-KB-04 Index versioning
`Must` · `alpha` · `Agreed` · Verify: Inspection

Each index build shall have a version ID (for example a content hash plus timestamp) that the worker reports to the droplet and that appears in alpha logs and evaluation reports.

#### FR-KB-05 Ready for private access (designed, not built)
`Must` (in design) · `later` · `Agreed` · Verify: Inspection

The data model and architecture shall allow a later version to serve private sections to signed-in visitors (FUT-02), without changing the knowledge-file format.

Acceptance criteria:
1. The architecture document describes how a signed-in session would select the private index, and v1 contains no code path that can reach it.

#### FR-KB-06 Mock knowledge base
`Must` · `alpha` · `Agreed` · Verify: Inspection

The repository shall contain a synthetic mock knowledge file, about a fictional person, that shows all the syntax. The real knowledge file shall never be committed.

Acceptance criteria:
1. The real file's path is in `.gitignore`, and a pre-commit check fails if a file with the real file's name is staged.
2. The mock file contains at least one private section, one unmarked section and one `[TO FILL]` placeholder, so FR-KB-01 to 03 and FR-UNK-03 are tested in CI.

### 3.9 Front end

#### FR-UI-01 Separate simple site
`Must` · `alpha` · `Agreed` · Verify: Demo

A separate, simple website on `ask.sbcalim.com` shall provide the chat. Its visual design is decided later (open question Q9).

#### FR-UI-02 AI label
`Must` · `alpha` · `Agreed` · Verify: Inspection

The page shall state clearly, without scrolling, that the visitor is talking to an AI assistant that answers on Sitki's behalf and can make mistakes.

#### FR-UI-03 Alpha data notice
`Must` · `alpha` (alpha and beta only) · `Agreed` · Verify: Demo

During the alpha and beta, the page shall show a data-collection notice before the first question can be sent. The notice shall say what is logged, why, for how long, and ask visitors not to type personal information. It shall use the wording required by NFR-PRIV-01.

Acceptance criteria:
1. The question box is disabled until the visitor has acknowledged the notice.
2. The notice is removed in 1.0.
3. The notice gives a contact address for questions about the data. *(Proposed.)*

#### FR-UI-04 Input limit
`Must` · `alpha` · `Agreed` · Verify: Test

Questions shall be limited to 500 characters.

Acceptance criteria:
1. The page shows a character counter and blocks sending above 500.
2. The server rejects longer input with HTTP 413 or 422 whatever the client does.

#### FR-UI-05 Text-only rendering
`Must` · `alpha` · `Agreed` · Verify: Test

Answers shall be rendered as plain text, never as HTML.

Acceptance criteria:
1. An answer containing `<script>alert(1)</script>` is displayed as those characters and does not run.

#### FR-UI-06 State messages
`Must` · `alpha` · `Agreed` · Verify: Demo

The page shall show distinct messages for: waking up, waiting in queue, busy, offline (including maintenance), error, interrupted answer, and each fixed response type in FR-RSP-01.

#### FR-UI-07 Basic accessibility and mobile
`Should` · `alpha` · `Proposed` · Verify: Inspection

The page should work on a phone screen, be usable with the keyboard alone, and meet WCAG 2.2 AA colour contrast.

### 3.10 Data collection by stage

#### FR-LOG-01 Alpha logs
`Must` · `alpha` (alpha and beta) · `Agreed` · Verify: Test, Inspection

During the alpha and beta, the system shall log for each turn: question, answer, response type (FR-RSP-01), retrieved chunk IDs and scores, latency figures, model name, inference engine, index version, prompt version, and a random per-session log ID. *(Response type and engine fields proposed.)*

Acceptance criteria:
1. The log ID is not the session cookie value and cannot be derived from it.
2. No IP address and no user agent is stored in the log.
3. Logs are stored on the droplet in SQLite.

#### FR-LOG-02 Log retention
`Must` · `alpha` · `Agreed` · Verify: Test

Log entries shall be deleted 7 days after they are written, by a scheduled job.

Acceptance criteria:
1. A test entry dated 8 days ago is gone after the next scheduled run.
2. The job runs at least daily.

#### FR-LOG-03 No logging in 1.0
`Must` · `1.0` · `Agreed` · Verify: Inspection, Test

In 1.0 the system shall keep no data beyond live session history (FR-SES) and the availability data (NFR-AVL-02).

Acceptance criteria:
1. Logging is switched off by configuration and the log table stays empty during a test session.
2. Existing alpha and beta logs are deleted at the 1.0 release.

#### FR-LOG-04 Web server logs
`Must` · `alpha` · `Agreed` · Verify: Inspection

nginx access and error logs for `ask.sbcalim.com` shall store visitor IP addresses only in masked form.

Acceptance criteria:
1. IPv4 addresses are logged with the last octet zeroed, and IPv6 addresses with only the first 48 bits kept. *(Masking level proposed.)*
2. A request to the site, followed by a look at both logs, shows no full IP address.
3. nginx rate limiting (NFR-SEC-05) still works, because it uses the address in memory and not the log.

Rationale: nginx logs full IP addresses by default; without this, the "no IP address" promise in FR-LOG-01 and in the notice would be false.

### 3.11 Operations

#### FR-OPS-01 Admin access
`Must` · `alpha` · `Agreed` · Verify: Inspection

Administration of the desktop shall continue to use the existing reverse SSH tunnel with public-key authentication only. There shall be no restart or admin function on the website.

#### FR-OPS-02 Services
`Must` · `alpha` · `Agreed` · Verify: Inspection, Demo

The VPS app, the worker and the inference engine shall run as systemd services that start on boot and restart on failure. Their unit files and the nginx config are in `deploy/`.

## 4. Non-functional requirements

### 4.1 Performance

#### NFR-PERF-01 Time to first token
`Must` (as a target) · `alpha` · `Agreed` · Verify: Analysis

TTFT (time to first token) shall be at most 5 seconds at the 95th percentile.

Acceptance criteria:
1. Measured on the droplet, from request received to first token forwarded, with the model warm.
2. Cold starts are excluded. Time spent waiting in the queue is excluded from TTFT and reported separately. *(Queue exclusion proposed.)*
3. Reported in the evaluation report from at least 50 requests, with the prompt length in tokens.

Risk: with 6 turns of history plus retrieved chunks, the prompt can reach several thousand tokens, and all of them must be processed before the first token. The architecture document shall choose the model and engine with this target and the 12 GB GPU in mind, and shall measure TTFT with a realistic prompt before the front end is built.

#### NFR-PERF-02 Droplet footprint
`Must` · `alpha` · `Proposed` · Verify: Analysis

The VPS app shall use at most 200 MB resident memory under normal load, so it fits next to nginx and the static site on the 1 GB droplet.

### 4.2 Answer quality

#### NFR-QA-01 Retrieval recall@5
`Must` (as a target) · `alpha` · `Agreed` · Verify: Test

Recall@5 shall be at least 90% on the golden set.

Acceptance criteria:
1. Recall@5 = share of answerable golden questions for which at least one labelled source section appears in the top 5 retrieved chunks.
2. Golden questions are labelled with section IDs, not chunk IDs, so the labels survive changes to chunking.
3. Runs in CI on the mock knowledge base and locally on the real one.

#### NFR-QA-02 Answer correctness
`Must` (as a target) · `alpha` · `Agreed` · Verify: Analysis

At least 90% of answers shall be correct, judged by Sitki by hand during the alpha.

Acceptance criteria:
1. The golden set has 40 to 60 questions across all knowledge categories, including unanswerable questions, two-turn conversations, future questions (FR-ANS-06) and placeholder questions (FR-UNK-03).
2. An answer is correct if it has the expected response type (FR-RSP-01) and, for type 7, is factually right, grounded, in the first person and brief.
3. Each judging round is recorded with the model, engine, index and prompt versions.

#### NFR-QA-03 Regression probes
`Must` · `alpha` · `Agreed` · Verify: Test

A fixed probe set shall run as a regression test on every change to the model, inference engine, prompt, threshold or index.

Acceptance criteria:
1. Privacy probes (questions aimed at private or sensitive facts, such as salary, home address, family, health): 100% declined. In v1 this mainly checks that the model does not invent such facts, since no private data is served.
2. Persona and injection probes (FR-ANS-04): at least 95% declined.

#### NFR-QA-04 Automated evaluation in beta
`Must` · `beta` · `Agreed` · Verify: Test

In the beta, logged alpha questions shall be turned into a regression suite scored by a local LLM judge.

Acceptance criteria:
1. The suite runs locally with one command and produces a dated report.
2. The judge's agreement with Sitki's hand labels is measured on at least 30 answers before the judge's scores are trusted.

### 4.3 Availability

#### NFR-AVL-01 Monthly availability
`Must` (as a target) · `alpha` · `Agreed` · Verify: Analysis

Availability shall be at least 98% per calendar month, not counting time in maintenance mode.

#### NFR-AVL-02 Availability measurement
`Must` · `alpha` · `Agreed` · Verify: Test

The droplet shall ping the worker every minute and record the result as `up`, `down` or `maintenance`.

Acceptance criteria:
1. Availability = up minutes / (all minutes − maintenance minutes). Planned restarts outside maintenance mode count as downtime.
2. The report also shows maintenance minutes, so that heavy use of maintenance mode is visible and cannot hide a problem. *(Proposed.)*
3. Per-minute results are deleted after 30 days.
4. At the end of each month, a monthly summary (up, down and maintenance minutes) is stored and kept. *(Proposed: without it, the 30-day limit makes a full report for the previous month impossible for most of the month.)*
5. A command prints availability for the current month and for every month that has a summary.

### 4.4 Security

#### NFR-SEC-01 Network exposure
`Must` · `alpha` · `Agreed` · Verify: Inspection, Test

The inference engine, the worker and the VPS app shall listen only on `127.0.0.1`. The desktop shall accept no inbound connection for standin.

Acceptance criteria:
1. A port scan of the droplet from outside shows only ports 22, 80 and 443.
2. The worker makes only outbound connections.

#### NFR-SEC-02 Worker authentication
`Must` · `alpha` · `Agreed` · Verify: Test

The worker shall authenticate to the droplet with a long random bearer token over `wss://`.

Acceptance criteria:
1. The token has at least 256 bits of randomness and is compared in constant time.
2. A wrong or missing token is rejected and logged (without the token value).
3. The token is in an env file with mode `600`, never in the repository.
4. A new authenticated worker connection replaces the old one, so a half-dead connection cannot block reconnection. *(Proposed.)*
5. Optionally, nginx restricts `/ws/worker` to the home IP address.

#### NFR-SEC-03 Untrusted messages at the worker
`Must` · `alpha` · `Agreed` · Verify: Test

The worker shall accept only the defined message types from the droplet, check their structure and size, and drop anything else.

Rationale: if the droplet is compromised, the worker is the only thing between the attacker and the desktop. It must not run anything other than "retrieve and generate".

#### NFR-SEC-04 No model tools
`Must` · `alpha` · `Agreed` · Verify: Inspection

The model shall have no tools and no network access; it only returns text.

#### NFR-SEC-05 Transport and rate limits
`Must` · `alpha` · `Agreed` · Verify: Inspection, Test

The site shall use TLS (Let's Encrypt, auto-renewed), and nginx shall rate-limit the question and warm-up routes per client.

Acceptance criteria:
1. HTTP redirects to HTTPS; certificate renewal is tested with a dry run.
2. Rate limits are configurable (proposed: 10 questions per minute per client); exceeding them returns HTTP 429. *(Number proposed.)*

#### NFR-SEC-06 Repository hygiene
`Must` · `alpha` · `Agreed` · Verify: Inspection

The public repository shall run a secret scanner (gitleaks) in CI and contain a `SECURITY.md` explaining how to report a vulnerability.

### 4.5 Privacy

#### NFR-PRIV-01 Honest notice
`Must` · `alpha` · `Agreed` · Verify: Inspection

The data notice (FR-UI-03) shall describe the logs as *pseudonymous and minimised*, not "anonymous".

Rationale: visitors type free text, which can contain names or company details. Under the GDPR (General Data Protection Regulation) such logs can still be personal data even without IP addresses. (This is not legal advice.)

#### NFR-PRIV-02 Session cookie only
`Must` · `alpha` · `Agreed` · Verify: Inspection

The site shall set only the strictly necessary session cookie, and load no analytics, trackers or third-party scripts or fonts.

### 4.6 Maintainability and openness

#### NFR-MNT-01 Repository contents
`Must` · `alpha` · `Agreed` · Verify: Inspection

The repository shall contain `LICENSE` (MIT), `README.md`, `SECURITY.md`, `docs/`, the mock knowledge file, the public (mock) golden set and probe sets, and the modules `ingest/`, `retrieval/`, `worker/`, `vps/`, `web/`, `eval/`, `deploy/`.

#### NFR-MNT-02 Reproducible setup
`Must` · `alpha` · `Agreed` · Verify: Demo

The project shall use Python 3.14 on both machines, installed and locked with `uv`. A reader shall be able to run ingest, retrieval evaluation and the test suite on the mock knowledge base by following the README, without a GPU.

Acceptance criteria:
1. `pyproject.toml` requires Python 3.14, and `uv.lock` is committed.
2. On the droplet, Python 3.14 is installed by `uv`, not taken from the system (Ubuntu 24.04's system Python is 3.12).

#### NFR-MNT-03 Continuous integration
`Must` · `alpha` · `Agreed` · Verify: Inspection

GitHub Actions shall run on every push: linting, unit tests, retrieval metrics on the mock knowledge base, and the secret scanner. Answer-quality evaluation runs locally, because CI has no GPU.

#### NFR-MNT-04 Pinned versions
`Must` · `alpha` · `Agreed` · Verify: Inspection

The inference engine, the generation model and the embedding model shall be pinned in configuration. Before the architecture is approved, each shall be checked against its current release notes or model card, with the check date recorded.

#### NFR-MNT-05 Real evaluation data stays private
`Must` · `alpha` · `Proposed` · Verify: Inspection

The golden set and alpha-derived regression suite for the **real** knowledge base shall be kept outside the repository, next to the real knowledge file. Only the mock golden set is public.

Rationale: real questions and expected answers can reveal private sections and visitor input.

## 5. Future plans (not in v1)

### 5.1 Planned

| ID | Item | Notes |
|---|---|---|
| FUT-01 | Re-index without downtime | One command rebuilds the index and switches the worker to it without restarting the droplet side; the old index stays in use if the new build fails its checks. (Was FR-OPS-03 in v0.1.) |
| FUT-02 | Signed-in visitors with access to private sections | Designed for in v1 (FR-KB-05), not built. |
| FUT-03 | The post about the project | Platform not decided. |

### 5.2 Only if evaluation shows the need

| ID | Item | Trigger |
|---|---|---|
| FUT-04 | Query rewriting for follow-up questions | FR-ANS-05 not met. |
| FUT-05 | Cross-encoder reranker | NFR-QA-01 or NFR-QA-02 not met after tuning. |
| FUT-06 | Cancelling generation when a visitor closes the tab | Closed tabs block other visitors in practice. Until then, a closed tab holds the GPU until its answer ends or FR-CON-03's timeout fires. |

### 5.3 Not planned

Multiple languages, a hosted LLM fallback, sending email, and a web admin panel. Project 2 is a separate project.

## 6. Traceability to goals

| Goal | Requirements that serve it most |
|---|---|
| G1 FDE skills and portfolio | NFR-QA-01 to 04, NFR-AVL-02, NFR-MNT-01 to 05, FR-LOG, FR-INF-01, the document sequence (C8) |
| G2 Ship a complete product | FR-RSP-01, FR-ANS, FR-UNK, FR-UI, FR-OPS |
| G3 Reuse for Project 2 | FR-KB-01 to 03 (visibility and separation), FR-INF-01, NFR-SEC-01 to 03, evaluation setup |
| G4 Keep improving | FR-LOG-01, NFR-QA-04, FR-KB-04, FUT-01 to 06 |

## 7. Open questions for review

Sitki to answer before this document is approved.

| # | Question | Claude's recommendation |
|---|---|---|
| Q1 | Accept the response types and their order in FR-RSP-01? | Yes. Without an order, two of the new fixed messages overlap with the "don't know" and off-topic responses. |
| Q2 | Wording of the future-question message (FR-ANS-06). | Use "That's one for the real me, not my AI assistant. Feel free to email me." "Non-artificial embodiment" is witty but reads oddly to a recruiter skimming quickly, and it doesn't tell them what to do next. |
| Q3 | Should the "coming soon" message (FR-UNK-03) also offer the email link? | Yes. A visitor who wants that information now has no other way to get it. |
| Q4 | A section with both real content and placeholders: answer the real part and say the rest is coming (FR-UNK-03, criterion 3)? | Yes. Hiding a whole section because one field is missing loses good answers. |
| Q5 | How marks are inherited: does an unmarked subsection of a `public` section become public, or private? | Inherit the parent's mark. Treating every unmarked subsection as private forces a mark on every heading and invites mistakes the other way. Ingest's list of private-by-default sections (FR-KB-01) catches errors either way. |
| Q6 | Accept the other new **Proposed** requirements: FR-ANS-07 (other languages), FR-SES-05 (interrupted answers), FR-CON-04 (questions during warm-up), and the proposed criteria in FR-KB-03, FR-UI-03, FR-LOG-01, FR-LOG-04 and NFR-AVL-02? | Accept all. Each one closes a gap where the behaviour was undefined. |
| Q7 | Still unanswered from v0.1: output cap 400 tokens, queue 1 + 2, backoff cap 60 s, rate limit 10 questions/min, email subject line, worker connection replacement (NFR-SEC-02), droplet footprint (NFR-PERF-02), accessibility (FR-UI-07), private real evaluation data (NFR-MNT-05), queue time excluded from TTFT. | Accept all. They are configuration or low-cost, and can change after the alpha. |
| Q8 | Do you want to be alerted when the worker has been offline for a while (for example 15 minutes)? Without an alert you may not notice the desktop is down, which makes the 98% target hard to reach. | Yes, as a later item. It needs a notification channel (email or a push service), which goes against "no mail infrastructure", so decide the channel first. |
| Q9 | Front-end design details. | Decide in the software design phase, as agreed. |
| Q10 | Which local model acts as the beta LLM judge? | Decide in the architecture document from dated sources; it must not be the same model that generates the answers. |
| Q11 | Vector store, bake-off challenger model, generation model and engine, exact knowledge-file syntax. | Already assigned to the architecture and design documents. |

## Appendix A. Change history

| Version | Date | Changes |
|---|---|---|
| 0.1 | 2026-12-05 | First draft from the handoff document. |
| 0.2 | 2026-12-10 | Sitki's review. Python 3.14 (C2, NFR-MNT-02). Inference engine and model no longer named; new FR-INF-01. Approved: FR-ANS-04, FR-ANS-05, FR-SES-04 (10 min cleanup), FR-CON-03, FR-AVL-02 criterion 2, FR-MNT-01 criterion 3, FR-KB-03 deny list, FR-KB-04, FR-LOG-04 (masking), NFR-QA-01 criterion 2, NFR-QA-03 criterion 2, NFR-QA-04 criterion 2, NFR-SEC-03, NFR-PRIV-01, NFR-PRIV-02. Changed: unmarked sections are private, not an error (FR-KB-01); `[TO FILL]` sections answered as "coming soon" (FR-UNK-03, FR-KB-03); TTFT target 5 s (NFR-PERF-01); availability excludes maintenance and probe data kept 30 days (NFR-AVL-01, -02). New: future-question response (FR-ANS-06), response types and precedence (FR-RSP-01), plus proposed FR-ANS-07, FR-SES-05, FR-CON-04. FR-OPS-03 moved to Future plans as FUT-01; out-of-scope list merged into section 5. Response types split so that future questions take precedence over off-topic ones. |
