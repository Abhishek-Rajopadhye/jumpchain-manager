# Jumpchain Manager

Build characters for Jumpchain and CYOA documents without a spreadsheet.

Upload a jump document (a PDF or a set of page images). The app reads it into structured options, tracks your points as you pick perks, items and drawbacks, enforces the document's own rules, keeps a history of every jump a character has taken, draws the document's rules as a graph, and can answer build questions with an AI assistant that reads the same rules you do.

It runs on your machine. Documents, characters and history stay in a local SQLite file and a local folder. The AI can be a local model through Ollama or a hosted one (Gemini, Claude) if you add a key.

## Contents

- [What you can do](#what-you-can-do)
- [Quick start](#quick-start)
- [A tour of the app](#a-tour-of-the-app)
- [How documents are read](#how-documents-are-read)
- [Knowledge graph and retrieval](#knowledge-graph-and-retrieval)
- [Configuration](#configuration)
- [Architecture](#architecture)
- [Development](#development)
- [API overview](#api-overview)
- [Troubleshooting](#troubleshooting)
- [Known limitations](#known-limitations)
- [Roadmap](#roadmap)

## What you can do

| | |
| --- | --- |
| **Read a document** | Upload a text PDF, a scanned PDF, an image-only PDF, or several page images. A pluggable parser extracts the text, a structurer finds the options, and you get costs, discounts, requirements, restrictions and stipends as data. |
| **Build a character** | Pick options with live budgets. Every pick is checked against the rules: budget, prerequisites, conflicts, "only for X" restrictions, quantity limits. Hover a price to see exactly what changed it. |
| **Keep a history** | Complete a jump and its picks, spending and items are filed on the character. Each character has a page with their jump history, all perks, inventory and wallets. |
| **See the rules as a graph** | Prerequisite chains, conflicts, who gets what for free. Find loops that can never be bought and rules the parser could not link. |
| **Ask for advice** | An assistant that retrieves the relevant options (and the rules that connect them) before answering. Four retrieval modes you can compare side by side. |

## Quick start

### With Docker (recommended)

You need Docker with Compose v2, `make`, and the `sqlite3` command line tool. For a local AI, install [Ollama](https://ollama.com) on the host.

```bash
cd jumpchain/
make env            # creates .env from .env.example
# edit .env: set LLM_PLUGIN, and ANTHROPIC_API_KEY or GEMINI_API_KEY if you use a hosted model
make pull-models    # Ollama only: pulls the chat, embedding and vision models
make dev            # creates the database, builds and starts everything
```

| Service | URL |
| --- | --- |
| App | <http://localhost:5173> |
| API docs (Swagger) | <http://localhost:8000/docs> |
| API health | <http://localhost:8000/health> |

On Linux, `host.docker.internal` may not resolve. Add `extra_hosts: ["host.docker.internal:host-gateway"]` to the `api` and `celery-worker` services, or point `OLLAMA_BASE_URL` at your host's IP.

After the first start, open **Settings**. It shows which services are up and which Ollama models are still missing.

### Without Docker

You need Python 3.12 or newer, Node 22.12 or newer, and Redis. ChromaDB is optional: without it the assistant uses keyword search.

```bash
# one-time setup
python -m venv backend/.venv && source backend/.venv/bin/activate
pip install -r backend/requirements.txt
cp .env.example backend/.env           # the backend reads .env from its own folder; edit it, see below
sqlite3 data/jumpchain.db < data/init.sql
(cd frontend && npm ci)

# run (three terminals)
cd backend && uvicorn app.main:app --reload --port 8000                      # API
cd backend && celery -A app.workers.celery_app worker --loglevel=info        # parsing and embedding run here
cd frontend && VITE_PROXY_TARGET=http://localhost:8000 npm run dev           # http://localhost:5173
```

Start Redis first (`redis-server`). In `backend/.env`, replace the container paths with ones relative to `backend/`:

``` plaintext
DATABASE_URL=sqlite:///../data/jumpchain.db
STORAGE_PATH=../storage
UPLOADS_PATH=../storage/uploads
DOCS_PATH=../storage/docs
IMAGES_PATH=../storage/images
REDIS_URL=redis://localhost:6379/0
CHROMA_URL=http://localhost:8001
OLLAMA_BASE_URL=http://localhost:11434
```

(A single `make local-dev` for this is on the [roadmap](#roadmap).)

### First run

1. **Library**: upload a PDF. Wait for the status to become **Parsed**, then open it and read the warnings (see [Reading the parse warnings](#reading-the-parse-warnings)).
2. **Characters**: create a character. A default user is created for you.
3. Open the character, choose the parsed document, **Start Jump**.
4. Pick options in the builder. The sparkle icon asks the AI to critique your build. **Complete Jump** files it on the character.
5. **Graph** and **AI** work on any parsed document.

## A tour of the app

**Library.** Upload, re-parse, delete. The upload dialog takes one PDF or several images (merged in the order you choose, so a pile of screenshots becomes one document). Choose how options are found (the *structurer*) and, for AI structurers, which provider. Open a document to see every parsed option, the budget and stipends, and the warnings. The pencil next to the budget fixes a budget the parser could not find; the pencil on a section sets a stipend. A document that characters have played cannot be deleted until those jumps are gone.

**Jump builder.** Every option is a full-width row with its description. A long description is clamped with *Show more*. Hover a price to see the list price, which discount applied and which option unlocked it, what you actually pay, and where a stipend covers part of it. Locked options say why ("Requires X", "Only available to: Y", "Not enough CP"). Discounts come from the origin-type options you have chosen (race, rank, branch, and so on) and do not stack: the best one applies.

*Category stipends* are points that can only be spent in one section ("400 CP to spend in this section"). They are used before the main budget. The budget is derived from your selections rather than the order you clicked, so removing a stipend-funded item moves your other purchases onto the stipend and refunds the main budget.

**Characters.** Cards show completed jumps, available CP and inventory size. The character page has an overview with wallets and the latest jump, a history of every jump (dates, spent and gained points, every pick grouped by section with its description, and a *Continue* button for jumps in progress), a filterable list of all perks across jumps, and the inventory. Completing a jump moves selections from items, companions, warehouse and transport sections into the inventory.

**Graph.** One document's options as nodes, rules as edges. See [Knowledge graph and retrieval](#knowledge-graph-and-retrieval).

**AI.** Ask for a build, a critique, or an explanation. Under each answer, *How this was grounded* lists the rules the model was given and any fallback that happened. The **Retrieval lab** runs one question through several retrieval modes without calling a model, and can score the modes.

**Settings.** Read-only. Service health, the effective configuration, whether each API key is set, and which Ollama models are pulled. Change values in `.env` and run `make restart-backend`.

## How documents are read

A PDF becomes options in two steps: **extract** the text, then **structure** it.

1. **Extract** (parser plugin). PyMuPDF keeps the PDF's formatting as light markers: `#` for headings, `##` for sub-headings such as "100 CP Perks", `**bold**` for option names. CYOA authors nearly always put option names in bold, and plain text extraction throws that away. Tesseract does OCR for scans.
2. **Structure** (structurer), chosen per upload or per re-parse:

| Structurer | What it does | Use it for |
| --- | --- | --- |
| `auto` (default) | `layout` if the PDF has usable formatting, else `heuristic`. Never calls an AI model. If the result looks poor it says so in the warnings. | Most text PDFs |
| `layout` | Reads the formatting. Deterministic, free, fast. | Text PDFs with bold titles and headings |
| `heuristic` | Regular expressions over plain text. | Simple `[100 CP] Name` documents |
| `llm` | A language model reads the text in chunks and returns the options as JSON. Descriptions are always copied from the source, never written by the model. | Scans (after OCR) and unusual layouts |
| `vision` | A vision model looks at each page image and returns the options. | Image-only PDFs and image files |

Titles can carry their rules in parentheses: `(100 CP)`, `(Free)`, `(Free Alpha)`, `(Discount Beta, Gamma)`, `(Undiscounted All Divisions)`, `(400 CP Delta Only)`, `(Free/50 CP)`. A heading like "100 CP Perks" gives a price to the options below it. Names such as `Alpha` or `Requires: X` are resolved to option ids, so the rule engine enforces discounts, restrictions and prerequisites. Anything that cannot be matched is listed in the warnings and not enforced. Option ids come from section, sub-section and title, so re-parsing does not invalidate saved jumps.

### Image documents

Many CYOAs are pictures: each page is one image with no text layer. OCR cannot read stylised display type (on one real sample Tesseract found 2 of 13 titles and none of the prices), so these go through a vision model.

Upload the images or the PDF. When you choose only images, the dialog selects **AI vision** for you. A PDF with no text fails with a message and a **Parse with AI vision** button. Pick the provider per upload: Gemini (`GEMINI_MODEL`, default `gemini-3.8-flash`, through the `google-genai` package), Claude, or an Ollama vision model (`OLLAMA_VISION_MODEL`). Each page is sent separately; anything unusable after three attempts is skipped with a warning. This is a model's reading of artwork, so spot-check the prices.

### Making AI structuring dependable

Small local models are the weak point of the `llm` structurer, so it defends itself:

- It asks for JSON mode where the provider has one (Ollama, Gemini).
- If a chunk comes back unusable after three attempts it is split in half and each half asked again, down to single paragraphs. Only a piece that still fails falls back to the layout structurer.
- Every name the model attaches to an option (free for, discounted for, restricted to, requires) must appear in the document text. Names that do not are dropped and reported. This exists because a model once copied example names from the prompt into an unrelated document.
- Leading list markers or dashes are stripped from titles.

### Reading the parse warnings

| Warning | Meaning | What to do |
| --- | --- | --- |
| `Parsed with ollama: 14 chunk(s), 93 option(s), 2 piece(s) needed a fallback` | The model failed on part of the text twice over (whole chunk, then smaller pieces) and the layout structurer covered it. | Usually nothing. If options look wrong, re-parse with `layout`, or try a stronger model. |
| `Chunk 6/14: the model's first answer was unusable; it was asked again in 2 smaller pieces and those worked` | A broken reply was recovered by splitting. | Nothing. |
| `N option(s) the model skipped were recovered from the document's formatting` | The model missed bold-titled options; the layout reader found them. | Nothing. |
| `N name(s) the model attached to options appear nowhere in the document and were ignored` | The model invented rule names. They were not used. | Nothing; a larger model invents less. |
| `No clear starting-budget statement found; assumed 1000 CP` | The parser found no sentence like "you begin with 1000 CP". | Click the pencil next to the budget chip and enter the real amount. |
| `Several starting budgets are mentioned (1000, 2000); using the largest` | Supplement and standalone amounts both appear. | Change it with the pencil if you want the other. |
| `N discount / restriction / requirement reference(s) could not be matched to an option and are not enforced` | The document names something (an origin, another option) the parser could not find. The names are listed. | If the rule matters, the document probably uses different wording; the option still works, just without that rule. |
| `Section 'X' mentions a stipend but its amount could not be read` | | Set the stipend with the pencil on the section. |
| `N cost(s) are written as negatives` | `(-100)` was read as a purchase costing 100. | Check those options. |
| `Low-confidence structure ... try structurer=llm` | Few options, few descriptions. | Re-parse with the LLM or vision structurer. |

### Trying a PDF without the UI

```bash
cd backend
python -m app.parsers.cli my_jump.pdf                       # one line per section
python -m app.parsers.cli my_jump.pdf --list perks          # list matching sections' options
python -m app.parsers.cli my_jump.pdf --structurer llm --llm ollama --out parsed.json
python -m app.parsers.cli pictures.pdf --structurer vision --llm gemini --out parsed.json
```

Check the printed counts per section against the PDF once.

## Knowledge graph and retrieval

Each parsed document gets a **knowledge graph**, built from the rules the parser already extracted. No model is involved, so it is free, instant and reproducible.

| Edge | Meaning |
| --- | --- |
| `requires` | option needs another option first |
| `incompatible_with` | cannot be combined |
| `restricted_to` | only available with an origin (rank, race, branch) |
| `free_for`, `discounted_for` | costs less for an origin |
| `mentions` | the description names another option (soft link, found by text matching, hidden by default) |

Open **Graph**, pick a document, and you get an interactive map: scroll to zoom, drag to pan or move a node, click a node (or focus it and press Enter) for its details and its rules in plain sentences. Filter by section and relation type, search by name, show only the neighbourhood of one option, or show options that have no relations. The **Findings** panel lists the most connected options, prerequisite loops (options that can never be bought), and rules the parser could not link. The Library's document details have a **View graph** button.

### What the assistant reads

Before the model answers, a retrieval step picks the options it will see. There are four modes:

| Mode | How it finds options |
| --- | --- |
| `keyword` | BM25 over titles (weighted triple) and descriptions |
| `vector` | embedding similarity; needs embeddings built with the same provider |
| `hybrid` | keyword and vector rankings merged with reciprocal rank fusion |
| `graph` (default) | `hybrid`, plus what the graph adds, below |

Graph mode adds four things:

1. **Names in the question are linked to options.** "What do I need before taking Command Voice?" retrieves Command Voice itself, however the similarity search ranks it.
2. **Structure answers structural questions.** "Which origins are available?" returns the origins section. "What is the cheapest perk?" sorts by cost. Similarity search is bad at both.
3. **Neighbours are pulled in.** Prerequisites (two levels), what an option unlocks, what it conflicts with, the origins it is tied to, and for an origin, the options it affects. Each result records why it is there ("prerequisite of Command Voice").
4. **Rules travel with the options.** The prompt gets a `RELATIONS` block of sentences taken from the rules ("Command Voice requires Quick Study.", "Free Ride is free for Squaddie."). For a critique, it also gets the state of the build: prerequisites that are missing, picks that conflict, options that just became available.

If vector search is not possible (no embeddings, a provider without them, a different embedding provider than the one that built the collection) the mode falls back to keyword search and says so in the answer's grounding details. A question is never refused for that reason.

```mermaid
flowchart LR
    Q[Question] --> I[Intent: named options, section words, superlatives]
    Q --> K[BM25 keyword]
    Q --> V[Vector search]
    K --> F[Rank fusion]
    V --> F
    I --> G[Graph: structure + neighbours + rules]
    F --> G
    G --> P[Prompt: CONTEXT + RELATIONS + build state]
    P --> L[LLM]
```

### Documents never mix

Everything is per document: one vector collection (`doc_<id>`), one BM25 index, one graph. Results carry their document id, and a vector hit whose metadata names another document is discarded. Re-parsing a document empties its collection before re-embedding, and the collection records which provider built it, so stale options and mixed embedding models cannot end up in the same index. If you select several documents for one question, their options stay labelled and their rules are listed under the document's name.

### Does it help? Measure it

Open **AI → Retrieval lab**. Type a question and compare modes side by side (no model call), or run the scorer. From the command line:

```bash
cd backend
python -m app.parsers.cli my_jump.pdf --out parsed.json
python -m app.rag.eval parsed.json --modes keyword,hybrid,graph --k 8
python -m app.rag.eval parsed.json --questions my_questions.json     # your own questions
```

`my_questions.json` is `[{"question": "What gates Battle Tactics?", "expected": ["Command Voice"]}]` with option titles or ids.

The scorer reports recall at k (share of the expected options among the first k results), recall over the whole context (graph mode returns a few extra options), mean reciprocal rank, context size and latency per mode, and how many questions had to fall back. Generated questions come from the document's own rules ("what does X unlock", "which origins change the price of X", "list the drawbacks", "cheapest item"). Because those are the relations the graph stores, they favour graph mode by construction: use them as a regression check and write twenty questions of your own for a fair comparison. The scorer measures what the model is shown, not how well it answers; judging answers still takes a person or another model.

Every AI answer stores how it was grounded (mode, intent, sources with reasons and scores, rules sent, timings) in the database, so you can look back at why an answer went wrong.

## Configuration

All settings come from `.env` (template: `.env.example`). Changes need `make restart-backend`.

| Variable | Default | Purpose |
| --- | --- | --- |
| `PARSER_PLUGIN` | `pymupdf` | Default PDF parser (`pymupdf`, `tesseract`) |
| `STRUCTURER` | `auto` | Default structurer (`auto`, `layout`, `heuristic`, `llm`, `vision`) |
| `LLM_PLUGIN` | `ollama` | Default model provider (`ollama`, `claude`, `gemini`) |
| `ANTHROPIC_API_KEY` | | Needed for `claude` |
| `GEMINI_API_KEY` | | Needed for `gemini` |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Gemini chat and vision model |
| `GEMINI_EMBED_MODEL` | `gemini-embedding-001` | Gemini embeddings |
| `OLLAMA_BASE_URL` | `http://host.docker.internal:11434` | Ollama as seen from the containers |
| `OLLAMA_MODEL` | `llama3` | Ollama chat model |
| `OLLAMA_EMBED_MODEL` | `nomic-embed-text` | Ollama embeddings. Must be pulled, or the assistant uses keyword search |
| `OLLAMA_VISION_MODEL` | `llama3.2-vision` | Ollama model for `structurer=vision` |
| `REDIS_URL` | `redis://redis:6379/0` | Cache and Celery broker |
| `CHROMA_URL` | `http://chroma:8000` | Vector store (the container port; 8001 is only the host mapping) |
| `DATABASE_URL` | `sqlite:////app/data/jumpchain.db` | SQLite file |
| `DOC_CACHE_TTL` | `3600` | Seconds a parsed document stays in Redis |
| `CORS_ORIGINS` | `http://localhost:5173,http://localhost:3000` | Allowed frontend origins |
| `SECRET_KEY` | `change-me-in-production` | Change it before exposing the app to anyone else |

Claude has no embeddings API, so with `LLM_PLUGIN=claude` retrieval uses keyword search for the vector half.

## Architecture

```mermaid
flowchart TB
    UI["React + MUI frontend"] -->|REST| API["FastAPI routes (thin)"]
    API --> SVC["Services: JumpService"]
    API --> RAG["RAG pipeline + knowledge graph"]
    SVC --> ENG["Rule engine"]
    SVC --> REPO["Repositories"]
    REPO --> DB[("SQLite")]
    RAG --> KG["Graph (in memory, per document)"]
    RAG --> VS[("ChromaDB: one collection per document")]
    RAG --> LLM["LLM plugins: Ollama, Claude, Gemini"]
    API -->|upload| Q[("Redis / Celery")]
    Q --> W["Worker: parse, then embed"]
    W --> PAR["Parser plugins → structurers → ParsedDocument JSON"]
    PAR --> FS[("storage/docs, images")]
    W --> VS
```

**Request flow for a new document.** Upload → (images are merged into one PDF) → `parse_document_task`: parser plugin → structurer → JSON in `storage/docs/` and Redis → `embed_document_task`: one chunk per option, collection emptied first, then embedded into `doc_<id>`.

**Layers.** Routes validate input and call a service or repository; they hold no rules. `JumpService` owns the jump use cases and raises `DomainError` subclasses, which `app/main.py` maps to HTTP statuses. The rule engine is pure: it takes a parsed document and a snapshot of the session and answers questions; it never touches the database. Repositories are the only code that writes SQL. Parsers, LLM providers and structurers are plugins behind small abstract classes and a name registry, so adding one is one class.

**Why these choices.** The parsed document is a JSON file, not rows: it is read-only after parsing, versioned by re-parse, and the rule engine and graph both want the whole thing in memory. Characters, sessions, selections and wallets are rows because they change constantly and need transactions. The graph is rebuilt per request instead of stored: a few hundred options build in milliseconds and it can never be out of date. Retrieval degrades instead of failing because the assistant is more useful with keyword search than with an error.

``` plaintext
jumpchain/
├── backend/
│   ├── app/
│   │   ├── api/routes/      REST endpoints; api/deps.py shared helpers
│   │   ├── services/        JumpService, domain errors
│   │   ├── engine/          rule engine, session snapshot, stipend ledger, character overview
│   │   ├── kg/              knowledge graph: schema, builder, graph store, fact sentences
│   │   ├── rag/             chunker, BM25, vector store, intent, fusion, pipeline, prompts, eval
│   │   ├── parsers/         BaseParser, plugins/, structuring/ (layout, heuristic, llm, vision)
│   │   ├── llm/             BaseLLM and plugins/
│   │   ├── repositories/    data access, one class per domain
│   │   ├── models/          ORM models
│   │   ├── storage/         file storage, Redis cache helpers
│   │   ├── workers/         Celery app and tasks
│   │   └── core/            settings, service probes
│   ├── migrations/          Alembic
│   └── tests/
├── frontend/src/
│   ├── pages/               Dashboard, Library, Characters, CharacterDetail, KnowledgeGraph, JumpBuilder, AIAssistant, Settings
│   ├── components/          layout/, jump/, library/, graph/, RetrievalLab, ConfirmDialog
│   ├── api/                 client.ts (axios + errorMessage), jumpApi.ts (typed calls)
│   ├── store/               Zustand (jump session state)
│   ├── tokens.ts, theme.ts  every colour lives in tokens.ts; the MUI theme is built from it
│   └── a11y.ts              keyboard access for clickable cards
├── data/init.sql            idempotent SQLite schema
├── storage/                 uploads, parsed JSON, images (git-ignored contents)
├── docker-compose.yml
├── Makefile
└── .env.example
```

**Stack.** Python 3.14 (3.12 works), FastAPI, SQLAlchemy 2.1, Alembic, Celery, Redis, SQLite, ChromaDB 1.5. React 19, TypeScript 6, Vite 8, MUI 9, React Router 8, Zustand 5, TanStack Query 5, d3-force for the graph layout. PyMuPDF and Tesseract for parsing.

## Development

### Make commands

``` shell
make help              list every command
make env               create .env
make migrate           create/refresh the SQLite schema (idempotent)
make dev               start everything in the foreground (builds first)
make dev-bg            start in the background
make up / make down    start / stop built services
make restart s=api     restart one service
make restart-backend   restart API and Celery worker (after backend code or .env changes)
make pull-models       ollama pull the chat, embedding and vision models
make logs / logs-api / logs-worker
make shell-api / shell-worker
make test              backend tests in the container
make test-local        backend tests with a local Python
make lint              ESLint and ruff
make clean             remove containers, volumes, database and stored files
```

### Tests

```bash
# backend: 469 tests (484 with the real sample files), no external services needed
cd backend && pip install -r requirements.txt && python -m pytest tests/ -v

# frontend: 72 tests
cd frontend && npm ci
npm run typecheck && npm test && npm run lint && npm run build
```

The backend suite uses in-memory SQLite, scripted stand-ins for models, fake vector stores and fake HTTP transports, so it needs no Redis, Chroma or Ollama. The frontend suite mounts every page with the API mocked.

| Area | Files |
| --- | --- |
| Parsing | `test_structuring`, `test_layout_structuring`, `test_llm_structurer`, `test_vision_structurer`, `test_parse_task` |
| Rules and jumps | `test_rule_engine`, `test_engine_origins`, `test_stipends`, `test_jump_routes`, `test_jump_service`, `test_data_layer` |
| Characters | `test_character_overview` |
| Knowledge graph and RAG | `test_kg`, `test_rag`, `test_rag_pipeline`, `test_rag_eval`, `test_graph_and_ai_routes` |
| Providers | `test_gemini_plugin`, `test_vision_plugins` (Claude and Ollama requests, Ollama embeddings) |
| API and system | `test_documents_api`, `test_system_status`, `test_config` |

Real-document checks run only when you point them at files: `JUMP_SAMPLE_PDF=/path/Generic_Military_JumpChain.pdf` for the text-PDF checks, `JUMP_IMAGE_PDFS=/folder` for the image-document ones.

Lint: `ruff check app` runs bug-class rules only (`backend/ruff.toml`); ESLint is configured in `frontend/eslint.config.js`.

## API overview

Interactive documentation is at `/docs`.

| Prefix | Purpose |
| --- | --- |
| `/api/documents` | Upload (PDF or images), list, status, parsed data, re-parse, delete; `PUT /{id}/budget`; `PUT /{id}/sections/{section_id}/stipend` |
| `/api/users`, `/api/characters` | Users, characters, wallets, inventory, history; `GET /api/characters/{id}/overview` |
| `/api/jumpchains` | Jumpchains and ordered jump lists |
| `/api/sessions` | Open, complete and abandon jump sessions; selections and grants |
| `/api/jump/{session_id}` | `state`, `toggle`, `set-origin`, `budget`, `violations`, `complete` |
| `/api/graph/{doc_id}` | The graph (filters: `sections`, `edge_types`, `focus`, `depth`) and `/options/{option_id}` for one option's relations |
| `/api/ai` | `build`, `critique`, `retrieve` (modes side by side, no model), `eval`, per-character history with grounding |
| `/api/system/status` | Service health, effective configuration, Ollama model availability |

## Troubleshooting

- **`404 Not Found` for `/api/embeddings`, or "Vector search unavailable" in an answer's grounding details.** Ollama is running but the embedding model is not pulled. Run `make pull-models` (or `ollama pull nomic-embed-text`), then re-parse a document to build its embeddings. Settings shows which models are missing.
- **`ImportError: cannot import name 'ImagePart'` (or any `cannot import name` from `app.*`) in the Celery worker.** The worker loaded some files before you replaced them and does not hot-reload, so it ran a mix of old and new code. Replace every backend file, then `make restart-backend`.
- **Chroma unhealthy, or `410 Gone` on `/api/v1/heartbeat`.** The Chroma server and the `chromadb-client` in `requirements.txt` must be the same major version. Both are pinned to 1.5.9, and Chroma 1.x uses `/api/v2`.
- **Upgrading from a Chroma 0.5 install.** 1.x cannot read the old data: `docker compose down && rm -rf data/chroma`, then re-parse documents to rebuild embeddings.
- **The API cannot reach Ollama on Linux.** See the `host.docker.internal` note under [Quick start](#quick-start).
- **The frontend still shows old React or MUI after an upgrade.** Compose keeps the anonymous `/app/node_modules` volume between runs. `make dev` passes `-V` to renew it; if you start the stack another way, use `docker compose up --build -V`.
- **An AI structuring run produced wrong options.** Check the warnings first ([table above](#reading-the-parse-warnings)). Small local models are the usual cause: try a larger Ollama model, Gemini, or the `layout` structurer for a text PDF.
- **Python version.** The backend image uses `python:3.14-slim`; several older pins have no 3.14 wheels, which is why `requirements.txt` has newer minimums. It also passes on 3.12.
- **TypeScript 7.** `typescript-eslint` does not support it yet, so the frontend stays on 6.0.x.

### Upgrading from an earlier version

Restart the API once: it adds missing columns (`jump_sessions.stipend_credit_json`, `ai_sessions.run_json`) to an existing database. Re-parse older documents (Library → re-parse → Auto) to pick up stipends and the current rules. Run `make pull-models` if you use Ollama.

## Known limitations

### Parsing

- The layout structurer relies on the PDF's formatting. Scanned images and documents whose options are pictures or tables have no such signal; use OCR plus `llm`, or `vision`.
- Multi-column pages are read in the PDF's own text order, which is not always the visual order.
- Stipends are read from a section's introduction only. One stated inside an option, or for a single sub-section, has to be set by hand.
- `(-100)` costs are read as purchases of 100 and flagged. `0/100 CP` uses the first value and keeps the wording in a note.
- "Choose one" rules (one rank, one division) are not enforced.
- Option artwork is not cropped out of image pages, so an option has no picture.
- **AI vision has not been run against a live model.** It is tested with a scripted model and with golden readings of three real image documents. Accuracy on stylised artwork (prices, grid reading order, tiered tables) is unmeasured, and the prompt will probably need tuning on first use.
- The `llm` structurer's defences are tested with scripted failures; real small-model behaviour varies.

### Rules

- Each option counts as bought zero or one times; options with several purchases are not counted beyond one.
- Discounts and `Only` restrictions use every selected option from origin-type sections, so they combine across sections. A rule that names nothing resolvable applies to nobody.

### AI

- Retrieval quality is measured, answer quality is not. The generated evaluation questions favour the graph (see above).
- The graph's `mentions` edges come from text matching and can be wrong; they are hidden by default and ignored by the rule engine.

### General

- Single user, no login. Do not expose the app beyond your machine without adding authentication.
- Settings are read-only in the UI.
- The jumpchain (ordered list of jumps) model exists in the API but is not shown in the UI.
- The Docker images and live Ollama, Claude and Gemini calls have not been run in the development sandbox; treat the first full Docker run as an integration test.

## Roadmap

Ordered roughly by how much each unlocks. The first group is small and independent; the second is the story and image work, which shares one foundation (a richer character and richer write-in choices).

### 1. Run it without Docker with one command

Add a local path alongside the Docker one in the Makefile.

- `make local-dev`: create `.venv` if missing, install backend requirements, `npm ci` the frontend, create `.env` from the template with local paths filled in, create the database, then start the API, the Celery worker and the Vite server together (one terminal, prefixed logs, Ctrl+C stops all).
- `make local-up` and `make local-down`: start and stop those processes in the background (PID files under `.local/`), with `local-logs` to tail them.
- `make clean-local`: stop them and remove `.venv`, `frontend/node_modules`, the local database and stored files, asking for confirmation.
- Prefer separate target names to flags. `make dev --local` does not work as written: GNU Make treats `--local` as its own option, and passing `-l` means "load limit". Variables (`make dev LOCAL=1`) work, and the targets above can read that variable too, so `make up LOCAL=1` and `make local-up` would be the same thing.
- Redis is the one external dependency of the local path. Either document `brew install redis` / `apt install redis-server`, or let Celery run with a filesystem broker when `LOCAL=1` so nothing needs installing.

### 2. Character bio

A **Bio** on every character: age, appearance, background or origin, general bio, likes, dislikes, personality, plus free-form fields. It is the shared input for write-ins, the storyteller and the portrait generator, so it comes first.

- Store it as a structured `bio_json` on the character (a fixed set of fields plus a list of custom ones) rather than one text blob; the storyteller needs to address "personality" and "dislikes" separately, and write-ins need to map onto named fields.
- Edit it on the character page (new **Bio** tab); show a short version on the card.
- Keep a version history of the bio. People rewrite their characters between jumps and the storyteller should be able to say what changed.

### 3. Write-ins on jump documents

Some options are not choices but blanks: "Age & Gender: choose freely within what makes sense for the setting", name, race, place of birth, appearance.

- **Detection.** The structurer marks an option as a write-in when its text asks the reader to choose or write something freely (no cost, no list, phrases such as "choose freely", "write in", "your own"), and records a prompt and a hint (the document's own sentence). The LLM and vision structurers can return a `write_in` field; the layout structurer needs a few rules. Parsed options gain `write_in: {prompt, kind}` where `kind` is `text`, `number` or `choice`.
- **Storage.** Selections gain `write_in_text`. A write-in is a selection like any other, so history and the character page show what was written.
- **UI.** The option row shows an inline text field when selected, with the document's hint as the placeholder. A "needs text" marker keeps *Complete Jump* honest.
- **Bio prefill.** Where the bio has a matching field, the write-in is filled from it (Age & Gender from the bio's age, Appearance from the bio's appearance), marked as prefilled and editable. Changing the write-in can offer to update the bio. The mapping is a small table of field names to bio fields, so a document that says "Place of Birth" or "Homeland" can be matched without a model.
- **Flavour text.** Where an option has flavour text of its own, show it beside the field as inspiration, not as an answer.

### 4. A storyteller, separate from the build advisor

A second LLM role with its own provider and model, because the two jobs want different models: the advisor wants a careful, rules-following model; the storyteller wants a fluent, willing one.

- **Configuration.** `STORY_LLM_PLUGIN`, `STORY_MODEL`, temperature and length settings, independent of `LLM_PLUGIN`. The plugin interface already supports this; the work is a second configured instance and its own prompt.
- **Inputs.** Bio, the jump document's setting and rules text (the front matter the parser files under notes), the build (origin, perks, items, drawbacks, companions with their descriptions), and the character's story so far.
- **A prompt window.** The user says what they want to do ("infiltrate the rail yard, then lose a fight"). The storyteller writes it as story, in the voice and with the abilities the build actually has, and does what that character would most likely do rather than what a generic hero would. A drawback should bite; a perk should show up when it would matter.
- **Continuity between jumps.** After each story (and at jump completion) generate a short **chronicle entry**: major events, relationships, injuries, promises, anything unresolved. Store entries per jump. The next jump's context is the bio plus the chronicle, with older entries summarised more tightly so the context stays bounded. The user can edit any entry; the edited version is the one the model sees.
- **Build awareness uses the graph.** The same knowledge graph that supports the advisor can supply "what this character can do" (perks, their prerequisites, conflicts) without stuffing the whole build into the prompt.
- **Storage.** `story_sessions` and `story_entries` tables: jump session id, character id, prompt, text, model, timestamp, plus `chronicle` rows (jump, summary, kind). Stories are exportable as Markdown.
- **Model choice and content.** Jumps run in dark settings (Warhammer 40,000, Worm, Trench Crusade) and people play villains, grim catharsis and roleplay, so the story model must be willing to write violence, cruelty and moral grayness in fiction. That is a property of the model, not of this app, and it cannot be verified from here, so treat the following as criteria rather than a pick: a model fine-tuned for fiction and roleplay, with a long context window (the chronicle and build are long), good instruction-following for point of view and tense, and few refusals on dark themes. Locally this means browsing current Ollama or Hugging Face roleplay and storytelling fine-tunes in the 8B to 70B range (look at recent community rankings, since this changes monthly). Hosted models enforce provider usage policies: they handle grim fiction well but will refuse some content, so keep a local option for the cases they decline. The app should let each story pick its provider and warn when a provider returns a refusal, instead of silently producing a softened scene.

### 5. Jumper portraits

An image generator for the character, from the bio and the build.

- A new plugin type next to LLM and parser plugins (`ImageGenerator`, registry by name), with a local backend (a Stable Diffusion or ComfyUI server on the host, same pattern as Ollama) and one or two hosted ones.
- Prompt assembled from bio fields (age, appearance, personality as demeanour) plus the setting's visual tone, with an optional model-written "visual description" step so the image prompt is reviewable before spending a generation.
- A character keeps several portraits, one marked as the avatar (the field already exists on the character). Images live under `storage/images/characters/`, recorded with the prompt and seed so one can be regenerated or varied.
- Generated per jump too: a portrait in the build's gear and setting, tied to the chronicle entry for that jump.

### 6. More ideas

- **Chain overview.** Show the jumpchain on the character page: ordered jumps, a timeline, cumulative perks and items across jumps, and "perks that interact across jumps" using the graph.
- **Cross-jump rules.** Documents often reference other jumps or the chain's own rules (stipends that carry over, `warehouse` points). Model chain-level currencies and carry-over so the wallet is truthful across a chain.
- **Choose-one groups.** Enforce "one rank, one division": detect radio groups in the parser and block a second pick.
- **Multi-purchase options.** Real quantities for options bought several times.
- **Export and import.** A build as Markdown, JSON or a printable sheet; import a build from JSON to share or back up.
- **Parser feedback loop.** Let users correct a parsed option in the Library (title, cost, a rule) and keep the correction across re-parses, keyed by the deterministic option id. Corrections would also build a small labelled set for judging parsers.
- **Judged answer evaluation.** Extend the retrieval scorer so a model (or you) grades the final answers, to measure whether graph retrieval improves the answers and not only what is retrieved.
- **A live parse view.** Show chunk-by-chunk progress and warnings while a long LLM or vision parse runs instead of a spinner.
- **One schema mechanism.** `init.sql`, `schema_upgrade.py` and Alembic all describe the tables. Keep Alembic and generate the rest.
- **Authentication and multiple users.** The data model has users; the app does not log anyone in.
- **Image option art.** Crop each option's artwork from image pages and attach it to the option.

## License

GPL-3.0. See `LICENSE`.
