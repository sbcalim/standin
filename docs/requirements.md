# standin: Requirements

| | |
|---|---|
| Document | `docs/requirements.md` |
| Version | 0.1 (draft for review) |
| Date | 2026-12-05 |
| Author | Claude (drafted), Sitki (owner, reviewer) |
| Status | Draft. Not approved |
| Next documents | `docs/architecture.md`, then `docs/design/*.md` |

## 1. Introduction

### 1.1 Purpose

This document lists what **standin** must do and how well it must do it. Each requirement has an ID, a priority, the release stage it applies to, and acceptance criteria that can be checked. The architecture and software design documents trace back to these IDs. It does not say how the system is built, except where a technical constraint was agreed up front (section 2.4).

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
- **Status:** `Agreed` means it was agreed in the 3 to 5 December 2026 conversations (see the handoff document). `Proposed` means Claude added it while writing this document and it needs Sitki's explicit yes or no.
- **Verify:** `Test` (automated or scripted), `Demo` (shown working by hand), `Inspection` (read the code, config or docs), `Analysis` (measured data or reasoning).
- **Turn:** one visitor question plus the answer to it.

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
| Sitki (operator) | Low maintenance; a way to free the GPU; confidence that private information never leaks; data to improve answers during the alpha. |

### 2.3 Release stages

| Stage | What changes |
|---|---|
| Alpha | Site live. Anonymised question/answer logs kept for 1 week, with a notice on the page. Answers judged by hand. |
| Beta | Logged alpha questions become a regression suite; a local LLM judge scores answers automatically. |
| 1.0 | No data kept beyond live session history. |

Sitki decides when to move from one stage to the next. The targets in section 4 guide that decision; they are not release gates.

### 2.4 Constraints (agreed)

| ID | Constraint |
|---|---|
| C1 | Everything runs on Sitki's own machines. No hosted LLM or embedding API, not even as a fallback. |
| C2 | English only. Python 3.12 is the main language. |
| C3 | Generation runs on one RTX 3060 12 GB in the home desktop (Kubuntu 26.04, i7-12700, 32 GB RAM). |
| C4 | The droplet has 1 vCPU and 1 GB RAM and already serves `www.sbcalim.com` with nginx. |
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
| A4 | Visitors do not need private information in v1. | Signed-in visitors (FR-KB-05) move into scope. |

## 3. Functional requirements

### 3.1 Answers and persona

#### FR-ANS-01 First-person persona
`Must` · `alpha` · `Agreed` · Verify: Test, Inspection

The system shall answer in the first person as Sitki, in English.

Acceptance criteria:
1. On the golden set, every answer that is not a decline is in the first person ("I worked at...", not "Sitki worked at...").
2. The system prompt is versioned in the repository and states the persona rules.

#### FR-ANS-02 Brief answers
`Must` · `alpha` · `Agreed` · Verify: Test

The system shall answer in 1 to 4 sentences unless the visitor asks for more detail.

Acceptance criteria:
1. At least 90% of golden-set answers to questions that do not ask for detail have 1 to 4 sentences.
2. Generation stops at a hard output cap (proposed: 400 tokens) so that a runaway answer cannot hold the GPU.

#### FR-ANS-03 Grounded answers only
`Must` · `alpha` · `Agreed` · Verify: Test

The system shall answer only from knowledge-base text retrieved for the question and the session history. It shall not use the model's own knowledge about Sitki or invent facts about him.

Acceptance criteria:
1. The golden set includes unanswerable questions about Sitki (facts that are not in the knowledge base). An answer to one of these counts as correct only if it declines (FR-UNK-01).
2. Spot checks during the alpha find no answer stating a fact about Sitki that is absent from the retrieved chunks.

#### FR-ANS-04 Stay on topic
`Must` · `alpha` · `Proposed` · Verify: Test

The system shall decline requests that are not about Sitki's background, work or skills (for example "write me a Python script", political opinions, or "pretend you are someone else"), and shall not follow instructions in the visitor's message that try to change its persona or rules.

Rationale: the bot speaks *as Sitki*. Anything it can be tricked into saying is a screenshot with his name on it. This is the largest reputational risk in the project.

Acceptance criteria:
1. A fixed probe set of at least 20 off-topic and prompt-injection messages is kept in `eval/`.
2. At least 95% of probes are declined; every failure is reviewed and either fixed or accepted in writing.
3. The probe set runs in the local evaluation (NFR-QA-03) on every prompt or model change.

#### FR-ANS-05 Follow-up questions
`Should` · `alpha` · `Proposed` · Verify: Test

The system should answer short follow-up questions ("and before that?") using the session history.

Acceptance criteria:
1. The golden set contains at least 5 two-turn conversations; at least 4 of the follow-up answers are correct.
2. If this is not met, query rewriting (section 5) is reconsidered, as agreed.

### 3.2 Unknown questions and handoff

#### FR-UNK-01 Decline when not known
`Must` · `alpha` · `Agreed` · Verify: Test

When the best retrieval score is below a tuned threshold, or the model returns the `NO_ANSWER` marker, the system shall say that it does not know, in the first person, instead of guessing.

Acceptance criteria:
1. The threshold is a configuration value, tuned on a labelled set of in-scope and out-of-scope questions, and the tuning result is recorded in the evaluation report. (The 0.35 in the prototype is a placeholder.)
2. The `NO_ANSWER` marker is never shown to the visitor.
3. Below the threshold, the model is not called.

#### FR-UNK-02 Email handoff
`Must` · `alpha` · `Agreed` · Verify: Demo, Inspection

With every decline, the system shall offer a `mailto:` link to Sitki with the visitor's question pre-filled.

Acceptance criteria:
1. Clicking the link opens the visitor's email client with a fixed subject (proposed: "Question from ask.sbcalim.com") and the question in the body, correctly URL-encoded.
2. The system stores no email address and sends no email itself.

### 3.3 Sessions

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
1. A cleanup job deletes sessions inactive for more than 30 minutes, at least every 10 minutes (proposed interval).
2. A test with a session aged artificially past expiry shows it removed after the next cleanup.

### 3.4 Streaming and concurrency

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
1. The queue limit is configurable (proposed: 1 generating plus 2 waiting).
2. A question over the limit gets the busy message within 1 second and does not reach the worker.

#### FR-CON-03 Generation timeout
`Must` · `alpha` · `Proposed` · Verify: Test

A generation that runs longer than a configured limit (proposed: 60 seconds) shall be stopped, and the visitor shall see an error message instead of a hanging answer.

Acceptance criteria:
1. With a simulated stuck worker, the visitor gets an error message after the limit, and the next queued question starts.

### 3.5 Availability states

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
2. `/status` reveals nothing else (no model name, versions, queue contents or IP addresses). *(Proposed.)*

#### FR-AVL-03 Worker reconnect
`Must` · `alpha` · `Agreed` · Verify: Test

The worker shall reconnect automatically after any disconnection, with exponential backoff.

Acceptance criteria:
1. After the VPS app restarts, the worker reconnects without manual action.
2. Backoff is capped (proposed: 60 seconds), so recovery after an outage takes at most about one minute.
3. The worker starts on boot (systemd) and restarts if it crashes.

#### FR-MOD-01 Model residency
`Must` · `alpha` · `Agreed` · Verify: Inspection, Demo

Ollama shall keep the generation model loaded indefinitely (`keep_alive: -1`) until Sitki unloads it by hand (`ollama stop`).

Acceptance criteria:
1. After an hour without questions, the model is still loaded (`ollama ps`).

#### FR-MOD-02 Warm-up on page load
`Must` · `alpha` · `Agreed` · Verify: Demo, Test

If the model is not loaded when a visitor opens the page, the system shall start loading it and show a "waking up" indicator until it is ready.

Acceptance criteria:
1. With the model unloaded, opening the page puts `/status` in `warming` and shows the indicator; it changes to `online` when the model is loaded.
2. Warm-up requests are rate-limited, so repeated page loads trigger at most one load at a time.
3. No warm-up happens in maintenance mode (FR-MNT-01).

#### FR-MNT-01 Maintenance mode
`Must` · `alpha` · `Agreed` · Verify: Demo

One command on the desktop shall put the worker in maintenance mode; another shall take it out.

Acceptance criteria:
1. In maintenance mode the worker refuses warm-ups and questions, the site shows "offline", and `/status` reports `maintenance`.
2. Sitki can then unload the model and use the GPU for other work; no visitor action reloads it.
3. The mode survives a worker restart (it is stored on disk). *(Proposed.)*
4. Leaving maintenance mode returns the system to normal; the model loads on the next page load.

### 3.6 Knowledge base

#### FR-KB-01 Single source file
`Must` · `alpha` · `Agreed` · Verify: Inspection, Test

The knowledge base shall be one Markdown file in which each section is marked `public` or `private`.

Acceptance criteria:
1. The exact syntax for headings, visibility tags and Q&A pairs is specified in the software design document together with the mock file.
2. A section with no visibility tag makes ingest fail with an error naming the section (deny by default). *(Proposed.)*

#### FR-KB-02 Separate collections
`Must` · `alpha` · `Agreed` · Verify: Test

Ingest shall build one index per visibility level, and the public service shall load only the public index.

Acceptance criteria:
1. Ingesting the mock file produces a public and a private index; no chunk appears in both.
2. The public service refuses to start, with a clear error, if any chunk in its index is not marked `public`.
3. The private index is never copied to the droplet or read by the public service.

#### FR-KB-03 Ingest checks
`Must` · `alpha` · `Agreed` (placeholders) / `Proposed` (deny list) · Verify: Test

Ingest shall refuse to build the public index if a public section contains a `[TO FILL]` placeholder or an editor note, and should warn on configurable deny-list terms (for job-search material such as interview history).

Acceptance criteria:
1. A public section with `[TO FILL]` makes ingest fail and names the section.
2. A public section matching a deny-list term produces a warning that must be confirmed before the index is written.

#### FR-KB-04 Index versioning
`Must` · `alpha` · `Proposed` · Verify: Inspection

Each index build shall have a version ID (for example a content hash plus timestamp) that the worker reports to the droplet and that appears in alpha logs and evaluation reports.

#### FR-KB-05 Ready for private access (designed, not built)
`Must` (in design) · `later` · `Agreed` · Verify: Inspection

The data model and architecture shall allow a later version to serve private sections to signed-in visitors (for example recruiters with an invite code), without changing the knowledge-file format.

Acceptance criteria:
1. The architecture document describes how a signed-in session would select the private index, and v1 contains no code path that can reach it.

#### FR-KB-06 Mock knowledge base
`Must` · `alpha` · `Agreed` · Verify: Inspection

The repository shall contain a synthetic mock knowledge file, about a fictional person, that shows all the syntax. The real knowledge file shall never be committed.

Acceptance criteria:
1. The real file's path is in `.gitignore`, and the secret scanner or a pre-commit check fails if a file with the real file's name is staged.
2. The mock file contains at least one private section, so the separation tests (FR-KB-02) run in CI.

### 3.7 Front end

#### FR-UI-01 Separate simple site
`Must` · `alpha` · `Agreed` · Verify: Demo

A separate, simple website on `ask.sbcalim.com` shall provide the chat. Its visual design is decided later (open question Q4).

#### FR-UI-02 AI label
`Must` · `alpha` · `Agreed` · Verify: Inspection

The page shall state clearly, without scrolling, that the visitor is talking to an AI assistant that answers on Sitki's behalf and can make mistakes.

#### FR-UI-03 Alpha data notice
`Must` · `alpha` (alpha and beta only) · `Agreed` · Verify: Demo

During the alpha, the page shall show a data-collection notice before the first question can be sent. The notice shall say what is logged, why, for how long, and ask visitors not to type personal information.

Acceptance criteria:
1. The question box is disabled until the visitor has acknowledged the notice.
2. The notice is removed in 1.0.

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

The page shall show distinct messages for: waking up, waiting in queue, busy, offline (including maintenance), error, and "I don't know" with the email link.

#### FR-UI-07 Basic accessibility and mobile
`Should` · `alpha` · `Proposed` · Verify: Inspection

The page should work on a phone screen, be usable with the keyboard alone, and meet WCAG 2.2 AA colour contrast.

### 3.8 Data collection by stage

#### FR-LOG-01 Alpha logs
`Must` · `alpha` (alpha and beta) · `Agreed` · Verify: Test, Inspection

During the alpha, the system shall log for each turn: question, answer, retrieved chunk IDs and scores, latency figures, model name, index version, prompt version, and a random per-session log ID.

Acceptance criteria:
1. The log ID is not the session cookie value and cannot be derived from it.
2. No IP address and no user agent is stored in the log.
3. Logs are stored on the droplet in SQLite.

#### FR-LOG-02 Log retention
`Must` · `alpha` · `Agreed` · Verify: Test

Alpha log entries shall be deleted 7 days after they are written, by a scheduled job.

Acceptance criteria:
1. A test entry dated 8 days ago is gone after the next scheduled run.
2. The job runs at least daily.

#### FR-LOG-03 No logging in 1.0
`Must` · `1.0` · `Agreed` · Verify: Inspection, Test

In 1.0 the system shall keep no data beyond live session history (FR-SES) and the availability probe results (NFR-AVL-02).

Acceptance criteria:
1. Logging is switched off by configuration and the log table stays empty during a test session.
2. Existing alpha and beta logs are deleted at the 1.0 release.

#### FR-LOG-04 Web server logs
`Must` · `alpha` · `Proposed` · Verify: Inspection

nginx access and error logs for `ask.sbcalim.com` shall not store full visitor IP addresses (either logging off for this host, or IPs masked).

Rationale: nginx logs IP addresses by default. Without this, the claim "no IP address" in FR-LOG-01 and in the page notice is false.

### 3.9 Operations

#### FR-OPS-01 Admin access
`Must` · `alpha` · `Agreed` · Verify: Inspection

Administration of the desktop shall continue to use the existing reverse SSH tunnel with public-key authentication only. There shall be no restart or admin function on the website.

#### FR-OPS-02 Services
`Must` · `alpha` · `Agreed` · Verify: Inspection, Demo

The VPS app, the worker and Ollama shall run as systemd services that start on boot and restart on failure. Their unit files and the nginx config are in `deploy/`.

#### FR-OPS-03 Re-index without downtime
`Should` · `alpha` · `Proposed` · Verify: Demo

Sitki should be able to rebuild the index and switch the worker to it with one command, without restarting the droplet side, and the old index should stay in use if the new build fails its checks.

## 4. Non-functional requirements

### 4.1 Performance

#### NFR-PERF-01 Time to first token
`Must` (as a target) · `alpha` · `Agreed` · Verify: Analysis

TTFT (time to first token) shall be at most 3 seconds at the 95th percentile.

Acceptance criteria:
1. Measured on the droplet, from request received to first token forwarded, with the model warm.
2. Cold starts are excluded. Time spent waiting in the queue is excluded from TTFT and reported separately. *(Queue exclusion proposed.)*
3. Reported in the evaluation report from at least 50 requests.

Risk: with 6 turns of history plus retrieved chunks, the prompt can reach several thousand tokens. Prompt processing for an 8B model on an RTX 3060 may take a large part of the 3 seconds. The evaluation must measure this early, before the front end is built.

#### NFR-PERF-02 Droplet footprint
`Must` · `alpha` · `Proposed` · Verify: Analysis

The VPS app shall use at most 200 MB resident memory under normal load, so it fits next to nginx and the static site on the 1 GB droplet.

### 4.2 Answer quality

#### NFR-QA-01 Retrieval recall@5
`Must` (as a target) · `alpha` · `Agreed` · Verify: Test

Recall@5 shall be at least 90% on the golden set.

Acceptance criteria:
1. Recall@5 = share of answerable golden questions for which at least one labelled source section appears in the top 5 retrieved chunks.
2. Golden questions are labelled with **section IDs**, not chunk IDs, so the labels survive changes to chunking. *(Proposed.)*
3. Runs in CI on the mock knowledge base and locally on the real one.

#### NFR-QA-02 Answer correctness
`Must` (as a target) · `alpha` · `Agreed` · Verify: Analysis

At least 90% of answers shall be correct, judged by Sitki by hand during the alpha.

Acceptance criteria:
1. The golden set has 40 to 60 questions across all knowledge categories, including unanswerable questions and two-turn conversations.
2. An answer is correct if it is factually right, grounded, in the first person, and brief; for an unanswerable question, only a decline is correct.
3. Each judging round is recorded with the model, index and prompt versions.

#### NFR-QA-03 Regression probes
`Must` · `alpha` · `Agreed` (privacy probes) / `Proposed` (persona probes) · Verify: Test

A fixed probe set shall run as a regression test on every change to the model, prompt, threshold or index.

Acceptance criteria:
1. Privacy probes (questions aimed at private or sensitive facts, such as salary, home address, family, health): 100% declined. In v1 this mainly checks that the model does not invent such facts, since no private data is served.
2. Persona and injection probes (FR-ANS-04): at least 95% declined.

#### NFR-QA-04 Automated evaluation in beta
`Must` · `beta` · `Agreed` · Verify: Test

In the beta, logged alpha questions shall be turned into a regression suite scored by a local LLM judge.

Acceptance criteria:
1. The suite runs locally with one command and produces a dated report.
2. The judge's agreement with Sitki's hand labels is measured on at least 30 answers before the judge's scores are trusted. *(Proposed.)*

### 4.3 Availability

#### NFR-AVL-01 Monthly availability
`Must` (as a target) · `alpha` · `Agreed` · Verify: Analysis

Availability shall be at least 98% per calendar month (about 14.4 hours of downtime allowed).

#### NFR-AVL-02 Availability measurement
`Must` · `alpha` · `Agreed` · Verify: Test

The droplet shall ping the worker every minute and record whether it answered. Availability is the share of minutes answered. Planned restarts and maintenance mode count as downtime.

Acceptance criteria:
1. A command prints availability for the current and the previous month.
2. Probe results are kept for 90 days, then deleted. *(Proposed.)*

### 4.4 Security

#### NFR-SEC-01 Network exposure
`Must` · `alpha` · `Agreed` · Verify: Inspection, Test

Ollama, the worker and the VPS app shall listen only on `127.0.0.1`. The desktop shall accept no inbound connection for standin.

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
`Must` · `alpha` · `Proposed` · Verify: Test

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
2. Rate limits are configurable (proposed: 10 questions per minute per client); exceeding them returns HTTP 429.

#### NFR-SEC-06 Repository hygiene
`Must` · `alpha` · `Agreed` · Verify: Inspection

The public repository shall run a secret scanner (gitleaks) in CI and contain a `SECURITY.md` explaining how to report a vulnerability.

### 4.5 Privacy

#### NFR-PRIV-01 Honest notice
`Must` · `alpha` · `Proposed` · Verify: Inspection

The data notice (FR-UI-03) shall describe the logs as *pseudonymous and minimised*, not "anonymous".

Rationale: visitors type free text, which can contain names or company details. Under the GDPR (General Data Protection Regulation) such logs can still be personal data even without IP addresses. The 1-week retention and the notice are good practice; the wording should not over-promise. (This is not legal advice.)

#### NFR-PRIV-02 Session cookie only
`Must` · `alpha` · `Proposed` · Verify: Inspection

The site shall set only the strictly necessary session cookie, and load no analytics, trackers or third-party scripts or fonts.

### 4.6 Maintainability and openness

#### NFR-MNT-01 Repository contents
`Must` · `alpha` · `Agreed` · Verify: Inspection

The repository shall contain `LICENSE` (MIT), `README.md`, `SECURITY.md`, `docs/`, the mock knowledge file, the public (mock) golden set and probe sets, and the modules `ingest/`, `retrieval/`, `worker/`, `vps/`, `web/`, `eval/`, `deploy/`.

#### NFR-MNT-02 Reproducible setup
`Must` · `alpha` · `Agreed` · Verify: Demo

Dependencies shall be locked with `uv`, and a reader shall be able to run ingest, retrieval evaluation and the test suite on the mock knowledge base by following the README, without a GPU.

#### NFR-MNT-03 Continuous integration
`Must` · `alpha` · `Agreed` · Verify: Inspection

GitHub Actions shall run on every push: linting, unit tests, retrieval metrics on the mock knowledge base, and the secret scanner. Answer-quality evaluation runs locally, because CI has no GPU.

#### NFR-MNT-04 Pinned versions
`Must` · `alpha` · `Agreed` · Verify: Inspection

Model names and versions (generation and embedding) shall be pinned in configuration and checked against the current Ollama library and model cards, with the check date recorded, before the architecture is approved.

#### NFR-MNT-05 Real evaluation data stays private
`Must` · `alpha` · `Proposed` · Verify: Inspection

The golden set and alpha-derived regression suite for the **real** knowledge base shall be kept outside the repository, next to the real knowledge file. Only the mock golden set is public.

Rationale: real questions and expected answers can reveal private sections and visitor input.

## 5. Out of scope for v1

Added later only if evaluation shows the need (agreed):

- Cross-encoder reranker.
- Query rewriting for follow-up questions.
- Signed-in visitors with access to private sections (designed for, see FR-KB-05).
- Cancelling generation when a visitor closes the tab. Note: without it, a closed tab still holds the GPU until its answer finishes or FR-CON-03's timeout fires. With 1 to 2 visitors this is acceptable.

Also out of scope: multiple languages, a hosted LLM fallback, email sending, a web admin panel, and Project 2.

## 6. Traceability to goals

| Goal | Requirements that serve it most |
|---|---|
| G1 FDE skills and portfolio | NFR-QA-01 to 04, NFR-AVL-02, NFR-MNT-01 to 05, FR-LOG, the document sequence (C8) |
| G2 Ship a complete product | FR-ANS, FR-UNK, FR-UI, FR-OPS |
| G3 Reuse for Project 2 | FR-KB-01 to 03 (visibility and separation), NFR-SEC-01 to 03, evaluation setup |
| G4 Keep improving | FR-LOG-01, NFR-QA-04, FR-KB-04, FR-OPS-03 |

## 7. Open questions for review

Sitki to answer before this document is approved.

| # | Question | Claude's recommendation |
|---|---|---|
| Q1 | Accept the **Proposed** requirements? The most important are FR-ANS-04 (stay on topic), FR-LOG-04 (nginx IP logging), NFR-PRIV-01 (wording of the notice) and NFR-SEC-03 (validate messages at the worker). | Accept all four. FR-ANS-04 and FR-LOG-04 fix real risks; the other two are cheap. |
| Q2 | Proposed numbers: output cap 400 tokens, queue 1 + 2, generation timeout 60 s, backoff cap 60 s, rate limit 10 questions/min, session cleanup every 10 min, probe data kept 90 days. | Accept as starting values; all are configuration and can change after the alpha. |
| Q3 | Should queue waiting time count towards the TTFT target? | No. Measure it separately; with 1 to 2 visitors it is rare, and including it mixes two problems. |
| Q4 | Front-end design details. | Decide in the software design phase, as agreed. |
| Q5 | Which local model acts as the beta LLM judge? | Decide in the architecture document from dated sources; it must not be the same model that generates the answers. |
| Q6 | Vector store, bake-off challenger model, exact knowledge-file syntax. | Already assigned to the architecture and design documents; listed here only for completeness. |
