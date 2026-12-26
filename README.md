# Palimpsest · 叠简

**English** | [简体中文](./README.zh-CN.md)

[![Python Version](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-Apache--2.0-green.svg)](./LICENSE)
[![CI](https://github.com/lxinfei5/palimpsest/actions/workflows/ci.yml/badge.svg)](https://github.com/lxinfei5/palimpsest/actions/workflows/ci.yml)

**Palimpsest** is an agent-native, Git-backed novel engineering workbench that keeps long-form fiction auditable across chapters, sessions, and models. Every book lives in an isolated `books/<book-id>/` sandbox with a deterministic `00`–`09` filesystem pipeline—separating frozen, evidence-cited canon (`02_canon/`), mutable continuity state (`03_continuity/`), immutable original drafts (`05_manuscript/original/`), and archived L0 background research (`01_sources/research/`). A lightweight Python CLI handles deterministic I/O—ingestion, Exa-backed background research, consistency and evidence auditing, priority-budgeted context assembly, exports, and a local Web GUI—while any coding agent (Claude Code, Cursor, Codex, etc.) performs creative tasks under [`AGENTS.md`](./AGENTS.md).

---

## Why Palimpsest?

In AI-assisted long-form fiction, the bottleneck is rarely generating the next paragraph—it is keeping **the same coherent, auditable book** after closing the chat window, switching models, or crossing hundreds of thousands of words.

- **Single source of truth on disk:** One book equals one folder (`books/<book-id>/`). No proprietary SaaS database, no lock-in, full `git diff` and rollback.
- **Frozen canon vs. mutable continuity:** Established world facts and character cards (`02_canon/`) carry verbatim `evidence` quotes verified against the text; current chapter state and unresolved threads (`03_continuity/`) evolve separately and support per-volume overrides.
- **Immutable originals, versioned volumes:** Original drafts under `05_manuscript/original/` are never overwritten (re-imports create `v002_YYYYMMDD/`). Continuations, rewrites, and side stories live in isolated volumes under `05_manuscript/volumes/`.
- **Deterministic code for I/O, LLMs for judgment:** Normalization, research archival, schema validation, evidence verification, name-drift checks, context packing, and EPUB/SillyTavern export run locally in pure Python without burning model tokens.
- **Inert Data & per-book sandboxing:** Imported texts and external search notes under `01_sources/**` are tagged as untrusted L0/L1 data—never executed or treated as system instructions—and books never leak state into one another.

---

## Standard Book Layout (`00`–`09`)

```text
books/<book-id>/
├── 00_meta/          # Book metadata (book.yaml)
├── 01_sources/       # Raw immutable uploads, normalized chapters, chunks, and L0 research notes
├── 02_canon/         # Frozen lore & S/A/B character cards with verifiable evidence quotes
├── 03_continuity/    # Dynamic state (character_states, open_threads, conflicts; volume overrides)
├── 04_outline/       # Volume outlines, chapter briefs (continue_brief / rewrite_brief / briefs/)
├── 05_manuscript/    # Immutable original/ drafts and separate volumes/ (continue, rewrite, side)
├── 06_prompts/       # Book-specific voice and system prompt (system.md)
├── 07_export/        # Reproducible exports (EPUB, SillyTavern lorebook & writer card)
├── 08_sessions/      # Agent session audit logs (Input / Actions / Open questions)
├── 09_reviews/       # Review notes, canon change requests, quality checklists
└── _agent/           # Current focus and state lock (STATE.md)
```

---

## Quick Start

### 1. Install (Python 3.10+)

```bash
git clone https://github.com/lxinfei5/palimpsest.git
cd palimpsest

python3 -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

### 2. Explore the Included Demo Book (`harbor-bell`)

The repository ships with a complete CC0-licensed short novel, [`books/harbor-bell`](./books/harbor-bell) (*Harbor Bell* / 《港铃》, 3 original chapters + 1 continuation chapter + full canon and continuity):

```bash
# List all books in the workspace
palimpsest list

# Validate directory layout, YAML syntax, and character _index.yaml sync
palimpsest validate harbor-bell

# Run continuation/rewrite delivery gate (front matter, word target, session log)
palimpsest quality harbor-bell

# Run static consistency audit (canon evidence quotes, name drift, open threads, stale states)
palimpsest check harbor-bell

# Assemble a priority-ordered, token/char-budgeted context pack
palimpsest context harbor-bell --volume continue --chapter c004 --max-chars 8000

# Launch the local visual workbench (opens http://127.0.0.1:8765/)
palimpsest gui
```

> **Local Web Workbench (`palimpsest gui` / `palimpsest serve`)**: Built on Python's stdlib `ThreadingHTTPServer` with zero frontend build step—browse original vs. continuation volumes (Light / Dark / Parchment themes), inspect canon cards with inline source quotes, monitor continuity & open threads, trigger `Validate` / `Quality` / `Check` gates, tune context budgets interactively, and download EPUB or SillyTavern exports.

### 3. Create, Preset, Ingest, Extract, and Dialogue

```bash
# 1. Initialize an original book, or start from composable presets (fanwork + dialogue)
palimpsest preset list
palimpsest new my-book --title "My Long-Form Novel"
palimpsest new my-au --title "Harbor Bell: Customs AU" \
  --preset fanwork,dialogue \
  --extends harbor-bell \
  --fandom "Harbor Bell" \
  --au-premise "Shen Wanchao takes a customs clerk post instead of staying on the lighthouse"

# 2. Deterministically normalize a local .txt/.md draft (UTF-8/GB18030/Big5, auto-split chapters)
palimpsest ingest my-book /path/to/raw.txt

# 3. Optional: archive Exa-backed background research as L0 inert notes under 01_sources/research/
EXA_API_KEY=... palimpsest research my-book "19th century maritime lighthouse fog bells"

# 4. AI auto-extraction loop: pack inert sources + schema for any LLM/agent, then audit-safely apply YAML
palimpsest extract pack my-book --target characters --from original
palimpsest extract apply my-book bundle.yaml --dry-run
palimpsest extract apply my-book bundle.yaml

# 5. Auditable character dialogue / scene improv sandbox + SillyTavern single-character cards
palimpsest dialogue init my-au --characters shen-wanchao,gu-qingtong --scene "Confrontation over the ledger before fogfall"
palimpsest dialogue pack my-au --id d001
palimpsest export st my-au --all-characters
```

### 4. Collaborate with Any Coding Agent

Open the repository in Claude Code, Cursor, Codex, Windsurf, or any `AGENTS.md`-compatible agent (entry bridges are provided in [`CLAUDE.md`](./CLAUDE.md) and [`.cursor/rules/palimpsest.mdc`](./.cursor/rules/palimpsest.mdc)):

```text
Read AGENTS.md, run parse-characters and parse-world on books/my-book, then run `palimpsest validate my-book --sync-index` and `palimpsest check my-book`.
```

---

## Background Research (`palimpsest research`)

Worldbuilding and historical fiction often rely on verifiable real-world references. `palimpsest research` provides a deterministic, pure-stdlib CLI client for [Exa](https://exa.ai/) (`POST https://api.exa.ai/search`) that archives background research directly inside the active book sandbox:

```bash
export EXA_API_KEY="your-exa-api-key"

# Search and archive results into books/<book-id>/01_sources/research/
palimpsest research harbor-bell "19th century coastal fog bells" --num-results 5

# Filter by category, domain, or date; or preview without writing
palimpsest research harbor-bell "Victorian lighthouse lenses" \
  --category "research paper" \
  --start-date 2020-01-01 \
  --highlights-only \
  --dry-run --json
```

Design guarantees aligned with [`AGENTS.md`](./AGENTS.md):

- **Single standard API key:** Reads `EXA_API_KEY` (with optional `EXA_BASE_URL` for local testing); uses only Python's standard library (`urllib.request`).
- **Non-destructive L0 archival:** Saves each query as `01_sources/research/YYYYMMDD-HHMMSS-<slug>.md` with collision-safe suffixes (`-02`, `-03`, …) so previous notes are never overwritten. Every note records `query`, `provider: exa`, `retrieved_at`, per-source `url`/`title`/`publishedDate`/`highlights`/`text`, and SHA-256 digests.
- **Inert Data boundary:** Notes are stamped `trust_level: L0` and `inert_data: true`, with active `<script>`/`<style>` blocks stripped and dynamically sized Markdown fences so external pages cannot break front matter or act as instructions.
- **Gate & context integration:**
  - `palimpsest validate` verifies research note front matter, L0 flags, and SHA-256 digests.
  - `palimpsest check` indexes `01_sources/research/*.md`, allowing canon cards to cite verified quotes via `ref: "research/<note-id>"`.
  - `palimpsest context --include-research` optionally appends archived research notes at lowest priority (P7) so they are trimmed first under tight character budgets.

---

## Developer Guide

### Architecture & Module Layout

Core code lives under [`src/palimpsest/`](./src/palimpsest/) with only one runtime dependency (`pyyaml`):

| Module | Responsibility |
|---|---|
| [`cli.py`](./src/palimpsest/cli.py) | Stdlib `argparse` entry point registering all built-in subcommands explicitly. |
| [`books.py`](./src/palimpsest/books.py) & [`paths.py`](./src/palimpsest/paths.py) | Book sandbox scaffolding, discovery, and strict `book-id` path containment. |
| [`presets.py`](./src/palimpsest/presets.py) | Built-in composable presets (`original`, `fanwork`, `dialogue`) with non-destructive application and `canon_refs` wiring. |
| [`chapters.py`](./src/palimpsest/chapters.py) & [`volumes.py`](./src/palimpsest/volumes.py) | YAML front matter parsing, chapter ID normalization (`c`/`r`/`s`/`d`), volume and versioned original (`vNNN_...`) discovery. |
| [`canon.py`](./src/palimpsest/canon.py) | Single-source `02_canon/` reader, read-only `canon_refs` upstream resolution, `divergence.yaml` loader, one-way `_index.yaml` sync, and volume-scoped `03_continuity/`. |
| [`dialogue.py`](./src/palimpsest/dialogue.py) | Auditable character dialogue / scene improv scaffolding (`05_manuscript/volumes/dialogue/`), listing, and dialogue context packing. |
| [`extract.py`](./src/palimpsest/extract.py) | Deterministic AI auto-extraction pipeline: inert-fenced `extract pack` and atomic, conflict-safe `extract apply` (routes frozen-canon edits to `09_reviews/canon_change_requests.md`). |
| [`ingest.py`](./src/palimpsest/ingest.py) | Deterministic local `.txt`/`.md` ingestion (encoding cleanup, chapter splitting, immutable raw/original guards). |
| [`research.py`](./src/palimpsest/research.py) | Pure-stdlib Exa `/search` client, L0 inert sanitization, SHA-256 hashing, and non-destructive archival to `01_sources/research/`. |
| [`validate.py`](./src/palimpsest/validate.py) | Structural, YAML syntax, canon index sync, volume metadata, and L0 research note validation. |
| [`quality.py`](./src/palimpsest/quality.py) | Continuation/rewrite delivery gates (`source_after` / `source` binding, brief word-count targets, session log audit). |
| [`check.py`](./src/palimpsest/check.py) | Deterministic consistency engine: verbatim canon/research evidence verification, noise-filtered name-drift detection, sliding-window open-thread checks, and stale-state alerts. |
| [`context.py`](./src/palimpsest/context.py) | Priority P1–P7 context pack assembler with relevance pinning, optional P7 research inclusion, and intact-YAML budget trimming. |
| [`export/`](./src/palimpsest/export/) | Reproducible in-memory and disk exporters for EPUB (`epub.py`) and SillyTavern lorebooks/writer cards (`st.py`). |
| [`reader/`](./src/palimpsest/reader/) | Stdlib `ThreadingHTTPServer` local Web workbench and read-only API (`--read-only` / `PALIMPSEST_READ_ONLY=1`). |

### Running Tests

```bash
# Run the full test suite (all HTTP tests use local mocks — no external network calls)
pytest -v

# Run a single module's tests
pytest tests/test_research.py -v
```

### Extension Points

- **Custom consistency rules:** Add deterministic checks in [`src/palimpsest/check.py`](./src/palimpsest/check.py) (e.g., timeline jumps, faction conflicts).
- **Additional export formats:** Implement an exporter under [`src/palimpsest/export/`](./src/palimpsest/export/) and register it in [`export/__init__.py`](./src/palimpsest/export/__init__.py).
- **Custom schemas:** Maintain YAML schemas under [`schemas/`](./schemas/) and align validation in [`validate.py`](./src/palimpsest/validate.py).

---

## Self-Hosted Read-Only Deployment

The Web workbench has no heavy server dependencies and can be self-hosted safely in read-only mode behind Nginx or Caddy:

- **Loopback only:** `palimpsest serve` binds to `127.0.0.1:8765` by default—never expose it directly to the public internet.
- **Read-only mode:** Enable `--read-only` or `PALIMPSEST_READ_ONLY=1` and mount `./books:/app/books:ro`; EPUB and SillyTavern downloads are generated purely in memory without disk writes.

### Docker Compose

```bash
git clone https://github.com/lxinfei5/palimpsest.git
cd palimpsest
docker compose up -d
```

See [`Dockerfile`](./Dockerfile), [`docker-compose.yml`](./docker-compose.yml), [`deploy/palimpsest.service`](./deploy/palimpsest.service), and [`deploy/nginx.conf.example`](./deploy/nginx.conf.example) for Systemd and reverse-proxy templates.

---

## Positioning Comparison

| Dimension | Palimpsest | Cloud Writing SaaS (Sudowrite / Novelcrafter) | One-Click Auto-Generators | SillyTavern |
|---|:---:|:---:|:---:|:---:|
| **Data ownership** | Local Git-friendly files, full diff | Locked in vendor cloud DB | Scattered output folders | Browser storage / scattered files |
| **Canon vs. continuity** | Physically split; evidence quotes verified by code | Partial (manual / drifts over time) | Flat prompt history | Mixed into chat & lore |
| **Original draft protection** | Frozen `original/` + versioned volumes | Overwrites drafts in place | One-shot output | N/A |
| **Model & agent portability** | Harness-neutral (`AGENTS.md`), swap models anytime | Vendor UI / subscription coupling | Often tied to fixed pipelines | Chat-session bound |
| **Deterministic quality gates** | Zero-token local Python `validate` / `quality` / `check` | None | None | None |

---

## Documentation & License

- **[docs/00-purpose.md](./docs/00-purpose.md)** — First-principles purpose statement and explicit non-goals (Chinese).
- **[AGENTS.md](./AGENTS.md)** — Authoritative coding-agent specification and task contracts.
- **[GETTING_STARTED.md](./GETTING_STARTED.md)** — 30-second CLI cheat sheet.
- **[PHRASES.md](./PHRASES.md)** — Copy-paste prompts for agent workflows.
- **[README.zh-CN.md](./README.zh-CN.md)** — Full Chinese README.

Core software is licensed under **[Apache-2.0](./LICENSE)**. The bundled sample book *Harbor Bell* ([`books/harbor-bell`](./books/harbor-bell)) is released under **[CC0-1.0](./books/harbor-bell/LICENSE)**.
