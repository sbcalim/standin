# standin: Software Design 05, Web

2026-12-26 · Sitki

## 1. Introduction

The page is one dark column that looks like `www.sbcalim.com`: the name, the AI label, the conversation and a question box. It is plain HTML, CSS and JavaScript without a framework or a build step, and it is arranged so that an AI tool can change the look without breaking the behaviour.

| Field | Value |
| --- | --- |
| Document | `docs/design/05-web.md` |
| Version | 1.0 |
| Date | 2026-12-26 |
| Author | Claude (drafted), Sitki (owner, reviewer) |
| Status | Approved by Sitki on 2026-12-26 |
| Inputs | `docs/requirements.md` v1.2, `docs/architecture.md` v1.3, design documents 00 v1.1, 02 v1.2, 03 v1.0 and 04 v1.0 |
| Next document | `docs/design/06-eval-and-ci.md` |

**Decided** means that Sitki has agreed. On 2026-12-25 he accepted Claude’s recommendation on every front-end question in advance, and on 2026-12-26 he approved this version, the look of the page and the changes to other documents. Section 10 lists them.

**Tested** means that Claude ran it on 2026-12-25 with a working prototype of the page and a scripted gateway, in Chrome 159. Other browsers and real phones are open checks (section 10).

**Not here:** nginx, security headers, caching and rate limits (`07-deploy.md`), although section 8 says what the page needs from them; the texts of declines and gateway errors, which are in `config/standin.toml` (documents 03 and 04).

## 2. One visit

The page wakes the model while the visitor reads the notice, and a question stays in the box until the gateway accepts it. No question is lost that way.

```mermaid
sequenceDiagram
  autonumber
  participant V as Visitor
  participant P as Page
  participant G as Gateway
  V->>P: Opens the page
  P->>G: POST /warmup
  P->>G: GET /status, then every 5 s
  G-->>P: online or warming
  V->>P: OK, I understand
  Note over P: The box and the example questions become usable
  V->>P: Sends a question
  P->>G: POST /ask
  G-->>P: accepted
  Note over P: The question moves from the box into the conversation
  G-->>P: token, several times
  G-->>P: end (type)
  Note over P: Type 4 adds the email link
```

- **A refused question** never leaves the box. The reason appears above it, and the visitor can send it again.
- **A question that fails after `accepted`** stays in the conversation with the error below it. The page also puts it back in the box, unless the visitor has already typed something else.
- **A reload empties the page**, and the notice returns. The bot still remembers the last six turns, because the cookie survives. If so, the page says before the next question: “I still remember your earlier questions from this visit.”

## 3. Look and layout

The page opens like `www.sbcalim.com`: the name in the middle of a dark navy page. When the first question is accepted, the name shrinks into a slim bar at the top and the conversation takes the space. Sitki approved the look from a clickable draft with sample answers on 2026-12-26.

| Part, top to bottom | Content | Behaviour |
| --- | --- | --- |
| Name and AI label | “Sitki Burak Calim” and “You are talking to an AI assistant that answers for me. It can make mistakes.” | Stays visible at the top during a conversation (FR-UI-02) |
| Example questions | Three buttons | Send their question at once. Hidden before the notice is accepted and once a conversation starts |
| Conversation | Questions on the right in a blue block, answers on the left as plain text | Scrolls with the page |
| Data notice | The text of document 00, section 7.3, and the button “OK, I understand” | Alpha and beta only |
| Line above the box | One message at a time, and the character counter | Section 4 |
| Question box | Text field and a round send button | Stays at the bottom, grows to five lines |
| Footer, small type | `ask@sbcalim.com`, `www.sbcalim.com`, GitHub | Always visible |

**Example questions:** “What do you work on now?”, “Which programming languages do you use?” and “What kind of projects have you built?”. They are general on purpose and say nothing about the real knowledge file. Before launch, check that the bot answers all three well, because they will be the most common questions.

### Colours and type

| Name in `style.css` | Value | Used for | Contrast |
| --- | --- | --- | --- |
| `--night` | `#1a1a2e` | Background, from www |  |
| `--navy` | `#16213e` | Box, notice, buttons, from www |  |
| `--navy-raised` | `#263760` | The visitor’s questions |  |
| `--light` | `#e4e4ec` | Text | 13.5 on the background, 9.2 on questions |
| `--quiet` | `#a9a9bd` | AI label, footer, hints | 7.4 on the background, 6.9 on navy |
| `--edge` | `#6f7aa3` | Border of the box | 4.1 |
| `--focus` | `#9dbcff` | Keyboard focus | 9.0 |
| `--problem` | `#ffc58a` | Errors, always with text | 11.1 |

WCAG 2.2 AA (Web Content Accessibility Guidelines) asks for 4.5 for text and 3 for borders and focus.

- **Dark only.** www is dark only as well, and a second theme doubles what must be checked after every change. All colours are variables, so a light theme can be added later in one block.
- **Font:** Inter, which looks the same as the type on www. The file (47 KB, Latin letters) is served from `web/site/fonts/`, because fonts from other sites are not allowed (NFR-PRIV-02).
- **Phones** use the same single column. **Tested** at 320, 360, 390 and 1040 pixels wide: nothing scrolls sideways, and the AI label and the notice’s button are visible without scrolling.

## 4. Page states

Every state has its own message, and the visitor can keep typing in all of them except before the notice is accepted. Only sending is blocked.

### Above the question box

If several apply, the first row wins.

| State | Message | Sending |
| --- | --- | --- |
| Notice not accepted | The notice itself | Blocked, and the box is disabled (FR-UI-03) |
| Server not reachable | “The page can’t reach the server. Please check your connection.” | Blocked |
| Offline or maintenance | “I’m offline at the moment. Please try again later.” | Blocked |
| Over 500 characters | “Please use at most 500 characters.” | Blocked |
| Question refused by the gateway, for example `busy` | The gateway’s `message` | Allowed |
| Refused by nginx (429) | “That was a lot of questions in a short time. Please wait a minute.” | Allowed |
| Refused without a readable message | “Something went wrong. Please try again.” | Allowed |
| Model loading | “I’m waking up. This can take a minute or two.” | Allowed, the question waits (FR-CON-04) |
| Online | Nothing | Allowed |

A refusal message disappears when the visitor types. While a question is being answered, sending is blocked, but the next question can already be typed.

### Inside the conversation

| State | Message below the question |
| --- | --- |
| Accepted, no text yet | “One moment…” |
| `queued`, position 1 or 2 | “One question is ahead of yours.” or “Two questions are ahead of yours.” |
| `warming` | The same text as above the box |
| `token` | The answer, as it arrives |
| `error` | The text so far, then the gateway’s `message` in the problem colour |
| Stream ends without `end` or `error`, or 45 s of silence | “The connection was lost before the answer was complete. Please ask again.” |

### New or continued session

| `new_session` | Earlier questions on the page | Line before the question |
| --- | --- | --- |
| true | No | None |
| true | Yes | “New conversation. I no longer remember what is above.” |
| false | No, after a reload | “I still remember your earlier questions from this visit.” |
| false | Yes | None |

**Tested:** every row of the three tables, with the scripted gateway.

## 5. Question box, answers and notice

### Question box

- **Keys:** Enter sends, Shift+Enter starts a new line. On touch screens Enter starts a new line and only the button sends.
- **Counter:** always visible, for example “25 / 500”. It uses `[...text].length`, which counts like Python’s `len`. **Tested:** 500 emoji can be sent, 501 cannot.
- **Spaces count,** as in document 04, and the question is sent exactly as typed. A box with only spaces cannot be sent.

### Answers

All five response types look like plain text. A decline is a normal answer and not an error, so it gets no warning colour.

| Type | What the page adds |
| --- | --- |
| 1, 2, 3 and 5 | Nothing |
| 4, not known | The link “Send me this question by email” |

The link opens the visitor’s email program with `ask@sbcalim.com`, the subject “Question from ask.sbcalim.com” and the question as the text (FR-UNK-02). **Tested** with a line break, `C++ & more?`, an accent and an emoji: the decoded text was the original question. Some visitors have no email program, and nothing happens for them. The address in the footer covers that case, because it can be copied.

### Data notice

- The visitor accepts it once per page load. Remembering it would need storage in the browser, which NFR-PRIV-02 rules out.
- `showDataNotice` in `config.js` switches it off for 1.0. **Tested:** without it, the box is usable at once.
- **A test compares it with `turn_logging`.** If questions are logged while the notice is off, the build fails. The two settings live in different files, and forgetting one of them would make the page dishonest.

## 6. Stream reader, status and warm-up

One file, `api.js`, talks to the gateway. Whatever happens to the network, it reports exactly one ending for each question: refused, `end` or `error`.

### Stream reader

1. Send the question with `fetch`. An HTTP error ends here as refused.
2. Collect the text and split it at each empty line, because the network can cut an event in the middle.
3. Ignore comments (lines that start with a colon) and events with an unknown name. The gateway can then add an event without breaking an older page.
4. Stop at the first `end` or `error`.
5. If the stream stops earlier, report the connection as lost.

**Silence limit:** if nothing arrives for 45 s, the page gives up and closes the connection. The gateway sends something at least every 15 s, so three have been missed by then. **Tested** with the limit set to 1 s.

**Phones:** when a visitor switches apps, the phone may cut the connection. The page then shows the “connection was lost” message and puts the question back in the box. It does not ask again by itself, because that could send a question the visitor has given up on.

**Tested:** closing the tab and reloading the page both closed the stream on the server side.

### Status and warm-up

| Call | When |
| --- | --- |
| `POST /warmup` | Once, when the page opens |
| `GET /status` | Right after the warm-up call, then every 5 s while the tab is visible, and at once when the visitor returns to the tab |

- **Offline shows within 15 s.** The gateway needs up to 9 s to notice a lost worker (document 02), and the page asks at most 5 s later. Showing it within 10 s would need a call every second. FR-AVL-01 now allows 15 s for the page (section 10).
- **A single failed status call changes nothing.** After two in a row the page shows that the server is not reachable. **Tested:** this took 9.7 s after the server was stopped.
- **A hidden tab asks nothing,** so a forgotten tab causes no traffic.

## 7. Files, and changing the page with an AI tool

The page will be changed by describing the wish to an AI tool, not by hand. The layout below therefore gives each kind of change one place, and the tests of section 9 catch what the tool breaks.

```text
web/
  CLAUDE.md         rules for the AI tool
  dev_server.py     the page with a scripted gateway, no GPU needed
  site/             the only folder that nginx serves
    index.html      structure
    style.css       design tokens first, then the parts
    config.js       texts, example questions, limits, notice on or off
    rules.js        which state shows what (no page, no network)
    api.js          the gateway
    page.js         the only file that changes the page
    icon.svg, fonts/
tests/web/          browser tests
```

| Wish | File |
| --- | --- |
| “Make it warmer”, “bigger text”, a light theme | `style.css`, usually only the tokens |
| Another text or example question | `config.js` |
| Another order of messages | `rules.js` |
| A new part on the page | `index.html`, `page.js`, `style.css` |
| Something the gateway must know or answer | Document 04 first, then `api.js` |

- **No framework.** The prototype has about 550 lines. A framework would add a build step, monthly updates and a second package manager, and would solve no problem that this page has. Reconsider when the page gets several views or a sign-in (FUT-02).
- **`CLAUDE.md`** holds the rules that must survive every change: text only, nothing from other sites, nothing stored in the browser, the AI label always visible, colours only from the tokens, and no new routes. It also says how to check a change. A tool other than Claude needs to be pointed to it.
- **`dev_server.py`** uses only Python’s standard library. It shows every state on request: a question that starts with “queue”, “wake”, “unknown” or “interrupted” plays that case.
- **A failing test is fixed in the page, not in the test,** unless this document changed first. AI tools like to do the opposite, so the rule is also in `CLAUDE.md`.
- **Page texts** are in `config.js` and not in `config/standin.toml`. nginx serves the page as it is, and the page needs its texts most when the gateway is down.

## 8. Security, privacy and accessibility

The browser itself enforces the two most important rules, so that a careless change fails visibly instead of opening a hole.

### Needed from nginx (`07-deploy.md`)

```text
Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; require-trusted-types-for 'script'
Cache-Control: no-cache
```

- **Text only (FR-UI-05):** `page.js` inserts every text as text. The last part of the first header also makes the browser refuse `innerHTML`. **Tested:** an answer with `<script>alert(1)</script>` showed those characters, and an attempt to set `innerHTML` failed with an error. Browsers that do not know this part ignore it, and the code rule still holds.
- **Nothing from other sites (NFR-PRIV-02):** the same header blocks it. **Tested:** the page made requests only to its own address.
- **`no-cache`** means that the browser asks whether a file has changed before using its copy. Without it, a visitor could get a new `page.js` with an old `rules.js` after an update.
- **Status calls** would write 720 lines per hour into the access log for each open tab, so `/status` should not be logged.

### Stored in the browser

The page stores nothing. The only cookie is the session cookie of document 04, which JavaScript cannot read. **Tested:** `localStorage`, `sessionStorage` and the readable cookies stayed empty.

### Accessibility (FR-UI-07)

- Everything works with the keyboard, in the order in which it stands on the page, with a visible focus ring.
- **Screen readers** hear “One moment…” and then the whole answer once. Reading each token as it arrives would be unusable.
- Messages above the box are announced when they change. No state is shown by colour alone.
- The page has no animation, so there is nothing to switch off for visitors who avoid motion.
- Without JavaScript, the page says so and gives the email address.

**Tested** with axe-core, an automatic checker, against WCAG 2.2 AA: no violations at the start, in a conversation, after an error and on three phone sizes. It found one real mistake in the prototype, which is fixed. An automatic checker finds only part of all problems, so a try with a real screen reader stays open.

## 9. Tests

The tests are written in Python and drive a real browser with Playwright, so JavaScript needs no tools of its own. They check behaviour and never the look: a new design passes as long as the page still works.

| Test | Checks |
| --- | --- |
| One per row of section 4 | Message, and whether sending is possible |
| Counter | 500 and 501 characters, also with emoji |
| Text only | An answer with HTML shows as characters |
| Email link | Address, subject, encoding |
| Lost streams | Cut stream, silence, closed tab, reload |
| Requests and storage | Only the site’s own address, nothing stored |
| Accessibility | axe-core on the start page, a conversation and an error |
| Shared values | `maxChars` equals the constant in `protocol/`; the offline text equals the one in `standin.toml`; the notice is on if `turn_logging` is on |

- **Two runs in CI:** Chromium, and WebKit, the engine behind Safari. All browsers on iPhones have long been based on it.
- **Two servers:** most tests use `dev_server.py`. One visit runs against the real gateway with the fake engine, so that the script and the gateway cannot drift apart.
- **New development packages:** `pytest-playwright` and `axe-playwright-python`, in the `dev` group only. **Tested:** version 0.10.0 and 0.1.10 install on Python 3.14.6 from ready-made wheels, with Playwright 1.66.1.

The prototype passed 46 checks of this kind.

## 10. Decisions, changes and open checks

### Decided on 2026-12-25

Sitki asked for a simple page, for `ask@sbcalim.com` in small type, and for a page that is ready to be changed with AI tools. The other rows are Claude’s recommendations, which he accepted in advance.

| # | Question | Answer | Section |
| --- | --- | --- | --- |
| 1 | How soon must the page show that the bot is offline? | Within 15 s, with a status call every 5 s | 6 |
| 2 | What does a visitor see after a reload? | An empty page, and a line if the bot still remembers | 2, 4 |
| 3 | How often is the notice accepted? | Once per page load | 5 |
| 4 | What should the page look like? | Like `www.sbcalim.com`, dark only | 3 |
| 5 | Are there example questions? | Yes, three general ones | 3 |
| 6 | Is there a stop button? | No. Answers are short, and closing the tab ends them | 2 |
| 7 | May browser tests run in CI? | Yes, as development tools only | 9 |
| 8 | Framework or plain files? | Plain files without a build step | 7 |
| 9 | Where does `ask@sbcalim.com` stand? | In the footer, in small type, always visible | 3 |

### Changes to approved documents

These follow from this document and were made with its approval on 2026-12-26: requirements v1.3 and document 00 v1.2.

| Document | Before | Change |
| --- | --- | --- |
| Requirements, FR-AVL-01 criterion 1 | `/status` and the page show offline within 10 s | `/status` within 10 s, the page within 15 s |
| Requirements, O2 | Front-end design is open | Decided in this document |
| Document 00, section 3 | `web/` is the static page | `web/site/` is served; `web/CLAUDE.md`, `web/dev_server.py` and `tests/web/` are added |
| Document 00, section 5 | `dev` group | Adds `pytest-playwright` and `axe-playwright-python` |
| Document 00, section 10 | Visitor-facing texts are in `config/standin.toml` | The page’s own texts are in `web/site/config.js` |

### Open checks

- [ ] Diagram in section 2 on GitHub.
- [ ] A real phone, when code runs on edge: switch apps during an answer, and look at the box with the keyboard open.
- [ ] Safari and Firefox. Claude’s workspace could run only Chrome.
- [ ] One visit with a real screen reader.
- [ ] **For `07-deploy.md`:** the two headers of section 8, no access log for `/status`, and `web/site/` as the only served folder.

## 11. Traceability and sources

| Requirement | Met by | Test level | Section |
| --- | --- | --- | --- |
| FR-UI-01 | One page in `web/site/` | Browser | 3, 7 |
| FR-UI-02 | AI label, fixed at the top during a conversation | Browser | 3 |
| FR-UI-03, NFR-PRIV-01 | Notice before the first question | Browser | 5 |
| FR-UI-04 | Counter, sending blocked above 500 | Browser | 5 |
| FR-UI-05 | Text only, security header | Browser | 8 |
| FR-UI-06, FR-CON-01, FR-CON-02, FR-SES-05 | State tables | Browser | 4 |
| FR-UI-07 | Keyboard, contrast, phone layout | Browser, by hand | 3, 8 |
| FR-RSP-01, FR-UNK-02 | Answer types, email link | Browser | 5 |
| FR-STR-01 | Stream reader | Browser | 6 |
| FR-CON-05 | Closed tab and reload close the stream | Browser | 6 |
| FR-AVL-01, FR-MOD-02, FR-MNT-01 | Status every 5 s, warm-up on opening | Browser | 6 |
| NFR-PRIV-02 | Nothing stored, nothing from other sites | Browser | 8 |

**Sources**

- Everything marked Tested: Claude’s workspace, 2026-12-25, with Chrome 159, Playwright 1.66.1 for Python and axe-core. The contrast values were calculated with the WCAG formula.
- Colours and type of `www.sbcalim.com`: read from a screenshot of the site, 2026-12-25.
- Font: Inter, from the npm package `@fontsource-variable/inter`, 2026-12-25. Its licence file is stored next to the font.

## Appendix A. Change history

| Version | Date | Changes |
| --- | --- | --- |
| 0.1 | 2026-12-25 | First draft, with a working prototype. |
| 1.0 | 2026-12-26 | Approved by Sitki. The requirements and document 00 now contain the changes of section 10. |
