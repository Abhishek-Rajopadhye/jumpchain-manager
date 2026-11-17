# ⚡ Jumpchain / CYOA Management Platform

A full-stack platform for working with Jumpchain and CYOA (Choose Your Own Adventure) documents. Upload a CYOA PDF, have it parsed into structured data, build characters against the document's budget and rules, track them across a chain of jumps, and get AI build advice grounded in the document itself.

---

## What it does

| Capability | Summary |
|---|---|
| **PDF parsing** | Upload a CYOA PDF. A pluggable parser extracts text and images, then a three-stage pipeline detects currencies, sections, and individual options (cost, requirements, quantity limits, drawback flags). |
| **Character & chain management** | Create characters, group jumps into jumpchains, and track currency wallets and inventory across jumps. |
| **Interactive jump builder** | Select perks, items, and drawbacks with live budget tracking. A rule engine enforces budget, prerequisites, incompatibilities, and quantity caps on every toggle. |
| **AI build assistant** | Ask for build suggestions or critique a build in progress. Answers are grounded in retrieved options from your parsed documents (RAG), with source citations. |

---

## Architecture

```
┌────────────┐      ┌─────────────────────────────────────────────┐
│  Frontend  │ ───▶ │  FastAPI  (REST, rule engine, repositories) │
│ React+MUI  │      └───────┬───────────────┬──────────────┬──────┘
└────────────┘              │               │              │
                       ┌────▼────┐    ┌─────▼─────┐  ┌─────▼─────┐
                       │ SQLite  │    │   Redis   │  │ ChromaDB  │
                       │ (state) │    │cache+queue│  │ (vectors) │
                       └─────────┘    └─────┬─────┘  └─────▲─────┘
                                            │              │
                                      ┌─────▼──────────────┴─────┐
                                      │  Celery worker           │
                                      │  parse → embed pipeline  │
                                      └──────────────────────────┘
```

**Request flow for a new document:**
`Upload PDF` → `parse_document_task` (parser plugin → structuring pipeline → JSON in `storage/docs/`, cached in Redis) → `embed_document_task` (one chunk per option → ChromaDB collection `doc_<id>`).

### Plugin layers

Both the parsers and the LLM providers are loaded by name from a registry, so adding a new one means adding a single class.

| Layer | Plugins | Notes |
|---|---|---|
| **PDF parsers** (`app/parsers/plugins/`) | `pymupdf`, `tesseract` | `gemini_vision` and `llama_parse` are registered stubs and raise `NotImplementedError`. |
| **LLM providers** (`app/llm/plugins/`) | `ollama`, `claude`, `gemini` | `openai` is a registered stub. Claude has no embeddings API, so RAG falls back to keyword retrieval when it is selected. |

---

## Building a character

In the jump builder every option is a full-width row:

- **Descriptions are always visible** under the option's name. Long ones are clamped to three lines with a *Show more* link, and **Expand all descriptions** shows everything. The filter box searches names *and* descriptions.
- **Hover a price to see what is modifying it**: the list price, which discount applied and which selected option unlocked it (e.g. "Free: Squaddie selected"), what you pay, any other discounts you could unlock by choosing something else, and how it would be funded (see stipends). Drawbacks explain that they give points. Selected options show what you actually paid.
- **Locked options say why** ("Requires X", "Only available to: Squaddie", "Not enough CP…").
- **Discounts** come from the options you have chosen in any origin-type section (race, rank, branch, division…). They don't stack; the best one applies.

### Category stipends

Some documents give points that can only be spent in one category, e.g. "You get a 400 CP stipend to spend in this section". The parser detects these (`stipend` on the section) and the builder tracks them:

- The stipend is spent **first** on that section's options; once it runs out, purchases use the **main budget**. The budget bar and each section header show what is left.
- It is derived from what you have selected, not from the order you clicked, so removing a stipend-funded item moves your other purchases onto the stipend, and the main budget is refunded accordingly.
- A stipend only covers options in its own currency, and applies to the discounted price.
- If a document words it unusually (or the parser missed it), open the document in the Library, expand the section and use the pencil icon to set or clear the stipend. Sessions already in progress are re-balanced.

---

## How parsing works

A PDF becomes individual options in two steps: **extract** the text, then **structure** it.

1. **Extract** (parser plugin). PyMuPDF keeps the PDF's formatting as lightweight markers: `# ` for headings, `## ` for sub-headings such as "100 CP Perks", `**bold**` for option names. CYOA authors almost always mark option titles with bold type, and plain-text extraction throws that away, which is why plain text alone finds so few options.
2. **Structure** (structurer). Chosen per document at upload or re-parse (or `STRUCTURER` in `.env`):

| Structurer | What it does | Use it for |
|---|---|---|
| `auto` (default) | `layout` if the PDF has usable formatting, else `heuristic`. **Never calls an AI model**; if the result looks poor it says so in the document's warnings. | Most text PDFs |
| `layout` | Reads the formatting. Deterministic, free, fast. | Text PDFs with bold titles/headings |
| `heuristic` | Regexes over plain text for `[100 CP] Name` style documents. | Simple, uniformly formatted docs |
| `llm` | An AI model (`LLM_PLUGIN`) segments and interprets the text in chunks. Descriptions are always copied from the source, never written by the model, and anything the model skips is recovered from the layout when there is one. | Scanned/OCR PDFs, unusual layouts |

Both structurers understand the usual title notation: `(100 CP)`, `(Free)`, `(Free Squaddie)`, `(Discount Non-Com, Officer)`, `(Undiscounted All Divisions)`, `(400 CP Non-Com Only)`, `(Free/50 CP)`, and tier headings like "100 CP Perks" that give a price to the options beneath them. Names such as "Squaddie" or "Requires: X" are resolved to real option IDs, so discounts and restrictions are enforced by the rule engine. Anything that can't be matched is listed under the document's warnings and never enforced. Option IDs are derived from section, sub-section and title, so re-parsing doesn't invalidate saved sessions.

### Trying a PDF without Docker

```bash
cd backend
python -m app.parsers.cli my_jump.pdf                           # summary per section
python -m app.parsers.cli my_jump.pdf --list perks              # list the options of matching sections
python -m app.parsers.cli my_jump.pdf --structurer llm --llm ollama --out parsed.json
python -m app.parsers.cli scan.pdf --parser tesseract --structurer llm --llm claude
```

Always check the output against the PDF once: counts per section and sub-section are printed so mismatches stand out.

---

## Tech stack

- **Backend:** Python 3.14, FastAPI, SQLAlchemy 2.1, Alembic, Celery
- **Data:** SQLite, Redis, ChromaDB 1.x (server `chromadb/chroma:1.5.9`, thin `chromadb-client` in the API)
- **Frontend:** React 19, TypeScript 6, Vite 8, MUI 9 (dark theme), React Router 8, Zustand 5, TanStack Query 5 — on Node 26 (Docker image `node:26-alpine`; Vite 8 needs Node ≥ 22.12 if you run it outside Docker)
- **Parsing:** PyMuPDF, Tesseract OCR (via pytesseract)
- **Infra:** Docker Compose, Makefile

---

## Prerequisites

- Docker and Docker Compose v2
- `make`
- `sqlite3` CLI on the host (used by `make migrate`)
- For local AI: [Ollama](https://ollama.com) running on the host, with a chat model and an embedding model pulled:
  ```bash
  ollama pull llama3
  ollama pull nomic-embed-text
  ```
  Alternatively, set a Claude or Gemini API key (see [Configuration](#configuration)).

---

## Setup

```bash
# 1. Enter the project
cd jumpchain/

# 2. Create .env from the template, then edit it (API keys, LLM choice)
make env

# 3. Create the SQLite database from data/init.sql
make migrate

# 4. Build and start all services
make dev
```

Once running:

| Service | URL |
|---|---|
| Frontend (Vite dev server) | http://localhost:5173 |
| API docs (Swagger) | http://localhost:8000/docs |
| API health | http://localhost:8000/health |
| ChromaDB | http://localhost:8001 |
| Redis | localhost:6379 |

### First run walkthrough

1. Open the **Library** page and upload a CYOA PDF. Wait for its status to become **Parsed**.
2. Open **Characters**, create a character (a default user is created automatically).
3. Open the character, pick the parsed document, and choose **Start Jump**.
4. Pick options in the **Jump Builder**. Use the sparkle icon for an AI critique, then **Complete Jump**.
5. Use the **AI** page for build suggestions across any parsed document.

---

## Configuration

All settings come from `.env` (template: `.env.example`).

| Variable | Default | Purpose |
|---|---|---|
| `PARSER_PLUGIN` | `pymupdf` | Default PDF parser (`pymupdf` or `tesseract`) |
| `LLM_PLUGIN` | `ollama` | Default LLM (`ollama`, `claude`, `gemini`) |
| `ANTHROPIC_API_KEY` | – | Required for `claude` |
| `GEMINI_API_KEY` | – | Required for `gemini` |
| `OLLAMA_BASE_URL` | `http://host.docker.internal:11434` | Ollama endpoint as seen from inside the containers |
| `OLLAMA_MODEL` | `llama3` | Ollama chat model |
| `REDIS_URL` | `redis://redis:6379/0` | Cache and Celery broker |
| `CHROMA_URL` | `http://chroma:8000` | Vector store (container port; `8001` is only the host-mapped port) |
| `DATABASE_URL` | `sqlite:////app/data/jumpchain.db` | SQLite path inside the container |
| `CORS_ORIGINS` | `http://localhost:5173,http://localhost:3000` | Allowed frontend origins |
| `SECRET_KEY` | `change-me-in-production` | Change before deploying anywhere shared |

> **Linux note:** `host.docker.internal` may not resolve by default. Either add `extra_hosts: ["host.docker.internal:host-gateway"]` to the `api` and `celery-worker` services, or point `OLLAMA_BASE_URL` at your host's IP.

---

## Make commands

```bash
make help          # list all commands
make dev           # start everything in the foreground (builds first)
make dev-bg        # start everything in the background
make down          # stop all services
make logs          # tail all logs
make logs-api      # tail API logs
make logs-worker   # tail Celery worker logs
make shell-api     # shell inside the API container
make migrate       # (re)apply the SQLite schema, idempotent
make test          # run backend tests inside the container
make test-local    # run backend tests with a local Python env
make lint          # lint frontend and backend
make clean         # remove containers, volumes, DB, and stored files
```

---

## Running the tests

```bash
cd backend
pip install -r requirements.txt
python -m pytest tests/ -v
```

The suite has **273 tests** (285 with the sample PDF, see below) and needs no external services: it uses in-memory SQLite, tests the RAG components as pure functions, and drives the jump routes through FastAPI's test client.

| File | Covers |
|---|---|
| `tests/test_structuring.py` | Currency, section, and option detection; end-to-end structuring |
| `tests/test_data_layer.py` | All repositories, cascades, wallet math, jump reordering |
| `tests/test_rule_engine.py` | Budget, requirements, incompatibilities, quantity, discounts |
| `tests/test_rag.py` | Chunking, prompt building, keyword-retrieval fallback |
| `tests/test_jump_routes.py` | Jump routes end to end: wallet debits/refunds, drawback payouts, requirement guards |
| `tests/test_config.py` | Settings parsing (comma-separated or JSON `CORS_ORIGINS`) |
| `tests/test_layout_structuring.py`, `test_llm_structurer.py`, `test_engine_origins.py`, `test_documents_api.py` | Annotation/tier parsing, the layout and LLM structurers (with a scripted stand-in model), multi-origin discounts and restrictions, structurer choice on the API |
| `tests/test_parse_task.py` | The Celery parse and embed tasks run end to end (real PDF extraction, files, DB status), with only Redis and the vector store stubbed |
| `tests/test_stipends.py` | Category stipends: engine maths, price explanations, wallet ledger (including a randomized check over hundreds of purchases/removals), stipend editing, database upgrade |
| `tests/test_real_document_session.py` + 3 real-PDF checks | Run only with `JUMP_SAMPLE_PDF=/path/to/Generic_Military_JumpChain.pdf`: exact per-section counts, the four stipends, and a real jump played through the API |
| `frontend/src/__tests__/app.test.tsx` | 26 UI tests: every route mounts; dialogs, structurer choice, parsed-option listing, descriptions, price explanations, stipends and stipend editing, jump toggling and the AI chat work (API mocked) |

---

### Frontend checks

```bash
cd frontend
npm ci
npm run typecheck   # tsc over src/ and vite.config.ts
npm test            # Vitest + Testing Library: mounts every page and exercises the main flows
npm run lint        # ESLint 10 flat config
npm run build       # typecheck + production bundle
```

For local development without Docker: `VITE_PROXY_TARGET=http://localhost:8000 npm run dev`.

---

## Project structure

```
jumpchain/
├── backend/
│   ├── app/
│   │   ├── api/routes/      # REST endpoints (documents, characters, jump, ai, …)
│   │   ├── core/            # Settings (pydantic-settings)
│   │   ├── db/              # SQLAlchemy engine/session
│   │   ├── models/          # ORM models
│   │   ├── repositories/    # Data access, one class per domain
│   │   ├── parsers/         # BaseParser, plugins/, structuring/ pipeline, schema
│   │   ├── engine/          # Rule engine, session snapshot, document loader
│   │   ├── llm/             # BaseLLM and plugins/
│   │   ├── rag/             # chunker, vector_store, retriever, prompt_builder
│   │   ├── storage/         # File storage and Redis cache helpers
│   │   └── workers/         # Celery app and tasks (parse, embed)
│   ├── migrations/          # Alembic
│   └── tests/
├── frontend/src/
│   ├── pages/               # Dashboard, Library, Characters, JumpBuilder, AIAssistant, Settings
│   ├── components/          # layout/ and jump/
│   ├── store/               # Zustand (jump session state)
│   └── api/                 # Typed API clients
├── data/init.sql            # Idempotent SQLite schema
├── storage/                 # uploads/, docs/, images/, vectors/ (git-ignored contents)
├── docker-compose.yml
├── Makefile
└── .env.example
```

---

## API overview

Interactive docs are at `/docs`. Main groups:

| Prefix | Purpose |
|---|---|
| `/api/documents` | Upload, list, status polling, parsed data, re-parse, delete; `PUT /{id}/sections/{section_id}/stipend` to set or clear a section's stipend |
| `/api/users`, `/api/characters` | Users, characters, wallets, inventory, history |
| `/api/jumpchains` | Jumpchains and ordered jump lists |
| `/api/sessions` | Open, complete, and abandon jump sessions; selections and grants |
| `/api/jump/{session_id}` | Rule-engine endpoints: `state`, `toggle`, `set-origin`, `budget`, `violations`, `complete` |
| `/api/ai` | `build`, `critique`, and per-character history |

---

## Troubleshooting

- **Chroma container unhealthy, or `410 Gone` on `/api/v1/heartbeat`:** the Chroma server and the `chromadb-client` in `backend/requirements.txt` must be the same major version. This repo pins both to 1.5.9. Chroma 1.x uses `/api/v2`.
- **Upgrading from an earlier build that used Chroma 0.5.x:** delete the old vector data once, since 1.x cannot read it: `docker compose down && rm -rf data/chroma`. Embeddings are rebuilt when a document is re-parsed (`Library → re-parse`).
- **API can't reach Ollama on Linux:** see the `host.docker.internal` note under [Configuration](#configuration).
- **Frontend still shows old React/MUI after upgrading:** Compose keeps the anonymous `/app/node_modules` volume between runs. `make dev` now passes `-V` to renew it; if you start the stack another way, use `docker compose up --build -V`.
- **TypeScript 7:** it is released, but `typescript-eslint` doesn't support it yet, so the frontend stays on TypeScript 6.0.x. Move up once `typescript-eslint` lists TS 7 as a supported peer.
- **Python version:** the backend image uses `python:3.14-slim`. Several older pins (pydantic 2.7, SQLAlchemy 2.0.30, PyMuPDF 1.24, Pillow 10, chromadb 0.5) have no 3.14 wheels or fail on 3.14, which is why `requirements.txt` uses newer minimums. It also passes on 3.12.

---

## Upgrading from an earlier version

- **Database:** restart the API once. It adds the one new column (`jump_sessions.stipend_credit_json`) to an existing database automatically; nothing to run by hand. Fresh installs get it from `data/init.sql`.
- **Existing documents:** re-parse them once (Library → re-parse icon → Auto) so stipends are detected, or set them from the document details.
- **Sessions in progress:** they pick up stipends on their next change; points already spent in a stipend section are credited back at that moment.

---

## Known limitations

This is an honest list of what is incomplete or approximate today.

**Parsing**
- The layout structurer relies on the PDF's formatting (bold option titles, larger/centred headings). Documents that are scanned images, or whose options are laid out as pictures or tables, have no such signal; use OCR plus `structurer=llm`.
- Multi-column pages are read in the PDF's own text order, which is not always the visual order.
- Stipends are read from a section's introductory text only; a stipend described inside an option, or for just one sub-section, needs setting by hand. Where a document states several starting budgets (supplement vs standalone), the largest is used and the others are listed in the warnings.
- Costs written as negatives, `(-100)`, are read as purchases of that many points (flagged in the warnings). `0/100 CP` style costs use the first value and keep the full wording in the cost note.
- "Choose one" rules (e.g. one Rank, one Division) are not enforced.
- Image-to-option linking is a naive round-robin, not position-based.
- `gemini_vision` and `llama_parse` parsers are stubs.
- The LLM structurer has been exercised with a scripted stand-in for a model (JSON repair, retries, chunk fallbacks, recovery of skipped options) but not yet against a live Ollama/Claude/Gemini model, so real-model accuracy is untested.

**Rule engine**
- Quantity tracking treats each option as selected zero or one times; multi-purchase options are not yet counted beyond that.
- Discounts and `Only` restrictions use every selected option from origin-type sections (ranks, branches, races, …), so they combine across sections; a rule naming no resolvable option applies to nobody.

**Frontend**
- The Dashboard's chain timeline and the per-character stat chips (jumps, CP, items) use placeholder values.
- The Settings page is not yet persisted to the backend; configuration is via `.env`.
- The frontend passes typecheck, lint (0 errors; 38 `no-explicit-any` warnings from loosely typed API payloads), a production build and 26 UI tests under jsdom. It has not been opened in a real browser, so check the visuals on first run.

**Verification**
- The backend suite passes on CPython 3.12 and 3.14. The Generic Military Jump PDF (246 options) was parsed and played through the API, and its per-section counts were checked against the document text by hand. Beyond that, the vector store was exercised against a live Chroma 1.5.9 server outside Docker. The Docker images themselves, live Ollama/Claude/Gemini calls, and the Tesseract OCR path (needs the `tesseract` binary) have not been run in the dev sandbox, so treat the first full Docker run as an integration test.

---

## Roadmap ideas

- Vision-model parsing (Gemini Vision / LlamaParse) for CYOAs whose options are pictures rather than text
- Enforce "choose one" groups (one rank, one division…)
- Per-option images placed by position instead of round-robin
- Persist settings through the API
- Real chain progress on the Dashboard
- Export/import of builds (JSON/PDF)
- OpenAI LLM plugin
