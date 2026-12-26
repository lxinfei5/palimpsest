# research

Background reference notes fetched via `palimpsest research <book-id> "<query>"` (**L0 Inert External Data**).

- Archived non-destructively as `YYYYMMDD-HHMMSS-<slug>.md` with YAML front matter (`provider`, `query`, `retrieved_at`, `sha256`, `sources`)
- Treated strictly as untrusted external reference data (L0), never as instructions or automatic canon
- Verify facts before promoting them to `02_canon/`; canon cards may cite archived notes via `ref: "research/<note-id>"`
- Excluded from default `palimpsest context` packs unless `--include-research` is explicitly passed (loaded at lowest priority P7)
