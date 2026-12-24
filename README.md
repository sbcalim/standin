# standin

A personal Q&A assistant that answers visitors' questions about me, in the first person, from a curated knowledge base. Retrieval and the language model run locally on my own hardware; no hosted LLM APIs.

**Status:** software design phase. The requirements and architecture are approved. There is no application code yet, only two scripts used to check design decisions: a time-to-first-token benchmark (`eval/ttft_bench.py`) and a Qdrant access-token test (`deploy/checks/`).

## Documents

Written and approved in this order, each before the next:

1. [Requirements](docs/requirements.md): v1.0, approved
2. [Architecture](docs/architecture.md): v1.1, approved
3. Software design: in progress, 3 of 8 documents approved
   - [00 Overview](docs/design/00-overview.md): v1.0, approved
   - [01 Knowledge and ingest](docs/design/01-knowledge-and-ingest.md): v1.0, approved
   - [02 Bridge protocol](docs/design/02-bridge-protocol.md): v1.0, approved

## Licence

[MIT](LICENSE)
