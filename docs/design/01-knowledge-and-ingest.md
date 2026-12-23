# standin: Software Design 01, Knowledge and Ingest

2026-12-23 · Sitki

## 1. Introduction

One Markdown file becomes two Qdrant collections, public and private, and nothing is public unless the file says so. This document fixes the file syntax, the checks, the chunks, the collections and the `standin-ingest` command.

| Field | Value |
| --- | --- |
| Document | `docs/design/01-knowledge-and-ingest.md` |
| Version | 1.0 |
| Date | 2026-12-23 |
| Author | Claude (drafted), Sitki (owner, reviewer) |
| Status | Approved by Sitki on 2026-12-23 |
| Inputs | `docs/requirements.md` v1.0, `docs/architecture.md` v1.1, `docs/design/00-overview.md` v1.0 |
| Next document | `docs/design/02-bridge-protocol.md` |

**Decided** means Sitki has agreed. Everything else was **Proposed** by Claude; Sitki accepted it by approving this version on 2026-12-23. **Tested** means Claude ran it on 2026-12-22 or 2026-12-23 with a prototype on Python 3.14.6 and a real Qdrant 1.20.4 server. The prototype is not part of the repository.

**The real knowledge file is private (decided 2026-12-22).** The file and its text never appear in the repository, the documents, tests, logs or published results. The mock file stands in for it everywhere. Results measured with the real file may be published as numbers only. Visitors never get the file itself; they get answers that draw on its `public` sections.

**Not here:** score thresholds, the topic gate and the prompt (`03-worker.md`); the golden set and its metrics (`06-eval-and-ci.md`).

## 2. Knowledge-file syntax

Every rule hangs on the heading: one tag at the end of the line holds the mark, the ID and the `fixed` flag. The file stays normal Markdown and reads well in any preview.

```markdown
# Title of the file

## Work `[public]`

### Tallgrass Systems `[#work-tallgrass]`

I maintain GrowBus, written in C++20.

<!-- Editor note: never indexed. -->

### Q: Do you give talks? `[#qa-talks]`

[TO FILL: list the two meetup talks]

### Q: How much did GrowBus cost to build? `[fixed #qa-budget]`

I don't share project budgets here. Please email me if you have a question about GrowBus.

## Ideas for later

No mark, so this is private.
```

| Element | Syntax | Rule |
| --- | --- | --- |
| Title | One `#` line on top | Takes no mark; no text between it and the first `##` |
| Section | `##` to `######` | No level may be skipped |
| Mark | `public` or `private` in the tag | A section’s own mark always wins, whatever its parent has. A section without one takes its parent’s mark. With no marked parent it is private (FR-KB-01) |
| Section ID | `#work-tallgrass` in the tag | Written by hand (decided 2026-12-22). Lower-case letters, digits and hyphens, unique in the file. Required on every public section that has text |
| Q&A pair | Heading that starts with ` Q:  ` | The section text is the answer. No subsections |
| Editor note | `<!-- ... -->`, one or more lines | Removed before anything else is read |
| Placeholder | `[TO FILL]` or `[TO FILL: reminder]` | Alone on its line. The section may also hold real text |
| Fixed answer | `fixed` in the tag | Public section with exactly one paragraph |

- **Q&A pairs are sections**, so each question has its own mark and ID. A private question can stand next to a public one.
- **A placeholder can stand alone or next to real text (FR-UNK-03).** Alone, standin says that the part is not written yet. With text, it answers from the text and says that the rest is coming soon.
- **`fixed` is new.** The worker must send this text word for word, without the model, because a model can reword a careful sentence into a hint. `03-worker.md` decides how a question is matched to it.

## 3. Parser rules and errors

Any error stops the build before Qdrant is touched. The parser reports all errors at once, each with its line number and code, and never guesses what a wrong mark meant.

Order: remove notes, read headings, resolve marks from the top down, then check each section. A `#` inside a fenced code block is not a heading.

| Code | Raised when |
| --- | --- |
| `bad-tag` | The tag holds an unknown or repeated word, is not last on the line, or has no backticks |
| `mark-in-text` | A visibility mark such as `[PRIVATE]` stands in the text, where it would have no effect |
| `missing-id`, `duplicate-id` | A public section with text has no ID; an ID is used twice |
| `bad-placeholder` | The placeholder is misspelt, in a heading, or not alone on its line |
| `bad-fixed` | `fixed` on a private section, with a placeholder, or on more than one paragraph |
| `question-has-child` | A `Q:` section has a subsection |
| `empty-section` | A public section has neither text nor subsections |
| `note-unclosed` | `<!--` or `-->` without its partner |
| `level-skipped`, `second-title`, `mark-on-title`, `text-before-section` | The outline is broken |

- **A public section may sit under a private one (decided 2026-12-23).** `public` always means public. The private parent’s title is left out of the public heading path, so it does not leak.
- **`mark-in-text` prevents a leak:** someone who writes `[PRIVATE]` inside a paragraph believes that the text is protected.
- **Tested:** 25 wrong inputs, covering all 13 codes, each raised the expected code. A public section under a private one, its unmarked child and its private child each got the right mark and path.

**Report (FR-KB-01 criterion 4):** each build lists the sections that are private only because nobody marked them.

### Mock knowledge file

`kb/mock/mock-knowledge.md` describes Mira Vantongeren, a fictional greenhouse-software engineer. It contains every piece of syntax and the four cases that FR-KB-06 asks for. Its deny list is `kb/mock/mock-deny.txt`.

**Real file:** it lives outside the repository. `.gitignore` lists its name, and a pre-commit check refuses a staged file with that name (FR-KB-06). The mock file therefore must not be called `knowledge.md`.

## 4. Deny list

A public section that contains a deny-list term blocks the build until Sitki confirms it, and the confirmation lasts until that section’s text changes (decided 2026-12-22).

| Topic | Rule |
| --- | --- |
| File | Plain text, one term per line, `#` for comments, next to the real knowledge file |
| Matching | Whole words; upper and lower case are equal; line breaks count as spaces; Unicode variants are unified (NFKC) |
| Longer words | A trailing `*`: `budget*` also finds “budgets” |
| Checked text | Heading path and text of each public section, after notes are removed |
| Confirmation | One question per section and term, answered in the terminal |
| Stored in | `deny-confirmed.json`, next to the deny list: section ID, term, SHA-256 of path and text, time |
| No terminal | An unconfirmed warning ends the build with exit code 78. There is no `--yes` option |

**Tested:** case, line breaks, whole words, `*` and full-width letters match as described. An edit to the text cancels a confirmation; adding a note does not.

**Limit:** a deny list finds only the words that someone thought of. The list of changed public sections in section 9 covers the rest, if it is read.

## 5. Chunks and IDs

One section gives one chunk unless its text is longer than 350 tokens. Chunks never cross a section border and do not overlap.

1. The text is split into blocks: paragraphs, list items, table rows, code blocks.
2. Blocks are joined in order until the next one would pass 350 tokens.
3. A paragraph that is too long alone is split between sentences.
4. A table that is split repeats its header row in every chunk.
5. A single sentence, list item, row or code block above 350 tokens stops the build and names the line.

The text that is embedded is the heading path, a line break, then the chunk: `Work > Tallgrass Systems`, then the text. The path of a public chunk names only its public parents. The path is not part of the 350 tokens. Path and chunk together must stay under the 512-token input limit of `bge-base-en-v1.5`, and the build checks this.

**Special chunks:** a section with only a placeholder gives one chunk with the heading path, flagged `placeholder`. A section with text and a placeholder gives normal chunks, flagged `incomplete`. The placeholder line and its reminder are never stored. A fixed answer is never split.

**Token counter:** `retrieval` exposes `count_tokens`, which uses the embedding model’s own tokenizer. **Tested** with an approximate counter only, because Claude’s workspace cannot download the model; Sitki’s desktop must confirm the real counts.

| ID | Format | Example |
| --- | --- | --- |
| Section ID | By hand; a private section without one gets `auto-` and 8 hex digits of its heading path’s SHA-256 | `work-tallgrass` |
| Chunk ID | Section ID, `/`, number from 1 | `work-tallgrass/1` |
| Point ID in Qdrant | UUIDv5 of visibility and chunk ID, because Qdrant accepts only integers and UUIDs |  |
| Build ID | UTC time, then 8 hex digits of a SHA-256 | `20261222T210000Z-4e5f6a7b` |

The build hash covers the knowledge file and the settings that change the index: chunk size, embedding model and revision, stop words. Golden questions point to section IDs, so they survive a new chunk size. They break only when an ID is changed by hand.

## 6. Qdrant collections and configuration

Each build creates `standin_public_<build>` and `standin_private_<build>`. The aliases `standin_public` and `standin_private` name the current pair (ADR-03).

**Vector:** `dense`, 768 dimensions, cosine distance. Keyword search needs no second vector (section 7).

| Payload field | Content | Index |
| --- | --- | --- |
| `chunk_id`, `section_id` | IDs from section 5 | None |
| `heading_path` | For example `Work > Tallgrass Systems` | None |
| `text` | Chunk text, shown to the model | None |
| `search_text` | Path and text, normalised for keyword search | Full text with BM25 |
| `visibility` | `public` or `private` | Keyword |
| `placeholder`, `incomplete`, `fixed` | Flags | None |
| `build_id`, `embedding_model` | Origin of the point | None |

`deploy/qdrant/config.yaml`, **tested** on 1.20.4:

```yaml
storage:
  storage_path: ./storage
  snapshots_path: ./snapshots
service:
  host: 127.0.0.1
  http_port: 6333
  grpc_port: 6334
  jwt_rbac: true
telemetry_disabled: true
```

- `telemetry_disabled` stands at the top level, not under `service`. With it, the start log says “Telemetry reporting disabled”.
- The admin key is not in this file. Qdrant reads it from the environment variable `QDRANT__SERVICE__API_KEY`.
- `07-deploy.md` sets the final storage paths.

## 7. Keyword search: BM25

standin uses Qdrant’s full-text index with BM25 scoring, its own stop-word list and a small normalisation step. In the test, normalisation mattered more than the choice between full-text index and sparse vector.

**Test (2026-12-22):** the mock chunks plus seven distractors, 14 questions with names, versions and punctuation. A hit means that an expected section came first.

| Option | Hits of 14 | Missed |
| --- | --- | --- |
| Full text, `word`, English stemmer and stop words | 11 | “C++”, “Python 3.14”, “CAN bus” |
| Full text, `multilingual`, same processing | 9 | Also “C++20” and “version 3.2” |
| Full text, `code`, same processing | 10 | Also “C++20” |
| Full text, `whitespace`, same processing | 11 | “C++20?”, “Python 3.14”, “CAN bus” |
| Sparse vector, default processing | 12 | “C++”, “CAN bus” |
| Sparse vector, own stop words | 13 | “C++” |
| **Full text, `word`, own stop words, normalised (chosen)** | **13** | “CAN bus” came third |

The set is small and the distractors were written to be difficult, so this shows failure types, not quality. The golden set decides (R10).

**Why the full-text index:** it scored the same as the best sparse option, needs no stored vector and no average-length setting, and is what Qdrant recommends.

**What went wrong, and the fix**

| Problem | Fix |
| --- | --- |
| “can” is in Qdrant’s English stop-word list, so searching “CAN” found nothing | Own list in `config/standin.toml`, without “can” |
| “C++” becomes “c” and matches C | `C++` is stored as `cplusplus`, `C++20` as `cplusplus cplusplus20` |
| “3.14” becomes “3” and “14” | A point between digits becomes `p`: `3p14` |

`retrieval` has one `normalise` function, used for `search_text` and for every question. If the two ever differ, keyword search fails silently, so a unit test runs both sides through the same cases. The text shown to the model is never changed.

**Index settings:** tokenizer `word`, lower case, Snowball stemmer for English, `scoring: true`, k = 1.2 and b = 0.75 (Qdrant’s defaults). A hybrid query with RRF at k = 61 (ADR-05) **worked** with the worker’s read-only token.

## 8. Build, switch and rollback

Until step 7 nothing a visitor can reach has changed. A failure before it deletes the new collections; a failure after it moves the aliases back.

1. Take a lock file, so two builds cannot run together.
2. Parse, check the deny list, chunk. No Qdrant call yet.
3. Embed all chunks.
4. Create both collections and their indexes, then upload the points.
5. Check each new collection by its real name: expected number of points, one build ID, and no point with the wrong visibility.
6. Take a snapshot of both collections.
7. Check that each target name starts with `standin_public_` or `standin_private_` as its alias requires (guard 1). Move both aliases in one request, then read them back.
8. With the worker’s read token, count the points behind `standin_public` that are not `public` (guard 2). The count must be 0.
9. Delete builds older than the previous one, with their snapshots (Q13).

Guard 3, the `visibility = public` filter on every question, belongs to `retrieval` and covers the moment between steps 7 and 8.

| Failure in step | Result |
| --- | --- |
| 1 to 3 | Nothing was written |
| 4 to 6 | New collections and snapshots are deleted; aliases unchanged |
| 7 or 8 | Aliases go back to the previous build. On a first build they are deleted, so the worker finds no index and refuses to start |
| 9 | The new build stays live. A warning names what was not deleted |

**Tested on 1.20.4**

- One request can move both aliases, also when an alias does not exist yet.
- If one target in the request is missing, the request fails and the alias keeps its old target.
- With the public alias pointed at a private collection, guard 2 counted 3 wrong points, and guard 3 returned nothing.
- The read token cannot take a snapshot (HTTP 403).
- Deleting a collection leaves its snapshot file on disk. Old private text would stay there, so step 9 deletes snapshots explicitly.
- A deleted collection was restored from its snapshot with all points and both indexes, and answered a keyword query.

**Change to the architecture:** section 4.3 and ADR-03 took the snapshot after the switch. Taking it before (decided 2026-12-23) keeps the promise that any failed step leaves the previous build live.

**Rollback:** `standin-ingest rollback` moves both aliases to the previous build and repeats steps 7 and 8. If that collection is damaged, restore it first with `PUT /collections/<name>/snapshots/recover` and the snapshot’s `file://` path.

## 9. The `standin-ingest` command and settings

| Command | Does |
| --- | --- |
| `standin-ingest build` | All steps of section 8 |
| `standin-ingest build --dry-run` | Steps 1 and 2, then prints every public chunk. Needs no Qdrant and no secrets, writes nothing |
| `standin-ingest rollback` | Moves the aliases to the previous build, with the same guards |

Every build prints, in this order: public sections added, changed and removed since the current build; sections that are private by default; public sections under a private parent; placeholders; deny-list warnings; the build ID and chunk counts. The output goes to the terminal only. The process log gets IDs and counts, never section text or deny-list terms.

| Exit code | Meaning |
| --- | --- |
| 0 | Done; also when step 9 only gave a warning |
| 1 | Qdrant not reachable, a guard failed, or an unexpected error |
| 2 | Wrong command-line option |
| 78 | Problem in the settings, secrets, knowledge file or deny list, including an unconfirmed warning |

```toml
# config/standin.toml: keys added by this document
[ingest]
knowledge_file = "kb/mock/mock-knowledge.md"   # real path goes in config/local.toml
deny_list = "kb/mock/mock-deny.txt"            # real path goes in config/local.toml
chunk_max_tokens = 350
builds_to_keep = 2

[retrieval]
search_stopwords = ["a", "an", "the", "is", "are", "do", "you"]   # shortened here; never "can"
```

The committed settings point at the mock file, so a fresh clone works without private data. The secrets are those of document 00: the admin key, and the read token for guard 2.

## 10. Review questions and open checks

Sitki answered every question on 2026-12-23.

| # | Question | Answer | Section |
| --- | --- | --- | --- |
| Q1 | Add `fixed` answers that skip the model? | Yes. Otherwise the model can reword an answer that must stay exact | 2 |
| Q2 | May a section hold both text and a placeholder? | Yes, as FR-UNK-03 criterion 3 requires; the placeholder is alone on its line | 2 |
| Q3 | Forbid public sections under private ones? | No. `public` is always public; the private parent’s title is left out of the path | 3, 5 |
| Q4 | Own stop words and normalisation for keyword search? | Yes | 7 |
| Q5 | Take the snapshot before the switch, not after? | Yes | 8 |
| Q6 | Add a `rollback` command? | Yes. Moving aliases by hand would skip the guards | 9 |

- [ ] Desktop: real token counts for the mock and real files.
- [ ] Desktop: dense and hybrid search with the real embedding model.
- [ ] Rerun the section 7 comparison on the golden set when it exists (R10).

**For `03-worker.md`:** match questions to `fixed` answers; never send a `placeholder` chunk to the model; add the “rest is coming soon” sentence for `incomplete` chunks; decide how a running worker notices a new build.

## 11. Tests and traceability

| Requirement or decision | Met by | Test level | Section |
| --- | --- | --- | --- |
| FR-KB-01 | Marks, inheritance, private by default, report | Unit | 2, 3, 9 |
| FR-KB-02 | Two collections, checks by name and by token | Integration | 6, 8 |
| FR-KB-03 | Notes, placeholders, deny list | Unit | 2, 4 |
| FR-KB-04 | Build ID in names and payload | Integration | 5, 6 |
| FR-KB-05 | Private collection with the same format, out of reach of the worker’s token | Integration | 6, 8 |
| FR-KB-06 | Mock file, pre-commit check | Unit, inspection | 3 |
| FR-UNK-03 | Flags for placeholder-only and incomplete sections, without the reminder text | Unit | 5 |
| NFR-QA-01 | Section IDs as golden-set labels | Local | 5 |
| ADR-03, R9 | Alias switch and three guards | Integration | 8 |
| ADR-05, R10 | BM25 choice and its test | Integration | 7 |

## 12. Sources

All read on 2026-12-22.

- BM25 on a full-text index, its options and defaults: [Qdrant full-text search](https://qdrant.tech/documentation/search/text-search/full-text-search/index.md). Available since [Qdrant 1.20](https://qdrant.tech/blog/qdrant-1.20.x/), 2026-10-22 (search result).
- Sparse-vector BM25 and its options: [Qdrant sparse vector search](https://qdrant.tech/documentation/search/text-search/sparse-vector-search/index.md).
- `jwt_rbac`: [Qdrant security](https://qdrant.tech/documentation/security/index.md) (search result). `telemetry_disabled`: [Qdrant usage statistics](https://qdrant.tech/documentation/ops-configuration/usage-statistics/index.md) (search result). Both confirmed on a running 1.20.4 server.
- Everything marked Tested: Claude’s workspace, 2026-12-22.

## Appendix A. Change history

| Version | Date | Changes |
| --- | --- | --- |
| 1.0 | 2026-12-23 | Approved by Sitki. Q2 corrected: a section may hold both text and a placeholder, as FR-UNK-03 requires. |
| 0.2 | 2026-12-23 | Q1 to Q6 answered. A public section may sit under a private one; the error for it is gone, and public heading paths leave out private titles. |
| 0.1 | 2026-12-22 | First draft. Decided by Sitki: section IDs by hand, confirmations kept until the text changes, the real knowledge file stays private. |
