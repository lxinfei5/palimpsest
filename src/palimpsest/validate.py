"""Structural, YAML syntax, and canon-index checks for a book sandbox."""

from __future__ import annotations

from pathlib import Path
import re

from palimpsest.books import load_yaml_strict
from palimpsest.canon import LORE_CATEGORIES
from palimpsest.chapters import display_relpath, parse_front_matter_strict
from palimpsest.paths import BOOK_ID_RE
from palimpsest.volumes import discover_volumes

VALID_STATUSES = frozenset({"planned", "ingesting", "parsed", "outlining", "writing", "paused", "done"})
VALID_RATINGS = frozenset({"sfw", "nsfw", "unrated"})
VALID_TIERS = frozenset({"S", "A", "B", "C"})
VALID_THREAD_STATUSES = frozenset({"open", "paid-off", "abandoned"})
VALID_VOLUME_KINDS = frozenset({"original", "continue", "side", "rewrite"})
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


def _check_evidence_shape(raw: object, rel: str, errors: list[str]) -> None:
    if raw is None:
        return
    if not isinstance(raw, list):
        errors.append(f"{rel}: evidence must be a list")
        return
    for idx, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            errors.append(f"{rel}: evidence[{idx}] must be a mapping")
            continue
        if not str(item.get("ref") or "").strip():
            errors.append(f"{rel}: evidence[{idx}] missing ref")
        if not str(item.get("quote") or "").strip():
            errors.append(f"{rel}: evidence[{idx}] missing quote")


def validate_book(book_path: Path) -> list[str]:
    errors: list[str] = []
    meta_path = book_path / "00_meta" / "book.yaml"
    if not meta_path.is_file():
        return [f"missing {meta_path}"]

    meta, meta_err = load_yaml_strict(meta_path)
    if meta_err:
        return [f"00_meta/book.yaml: {meta_err}"]

    book_id = str(meta.get("id") or "")
    if book_id != book_path.name:
        errors.append(f"book.yaml id {book_id!r} != directory {book_path.name!r}")
    if book_id and not BOOK_ID_RE.match(book_id):
        errors.append(f"invalid book id: {book_id}")
    if not meta.get("title"):
        errors.append("book.yaml missing title")

    status = str(meta.get("status") or "").strip()
    if status and status not in VALID_STATUSES:
        errors.append(f"book.yaml invalid status: {status!r}")
    rating = str(meta.get("content_rating") or "").strip()
    if rating and rating not in VALID_RATINGS:
        errors.append(f"book.yaml invalid content_rating: {rating!r}")

    for required in (
        "01_sources",
        "02_canon/characters",
        "03_continuity",
        "04_outline",
        "05_manuscript",
        "06_prompts",
        "_agent",
    ):
        if not (book_path / required).exists():
            errors.append(f"missing path: {required}")

    # Research notes under 01_sources/research/ (L0 inert external data)
    _validate_research_notes(book_path, errors)

    # Characters: <slug>.yaml is the sole source of truth; _index.yaml must stay in sync.
    chars_dir = book_path / "02_canon" / "characters"
    cards_by_file: dict[str, dict] = {}
    seen_char_ids: set[str] = set()
    if chars_dir.is_dir():
        for path in sorted(chars_dir.glob("*.y*ml")):
            if path.suffix.lower() not in {".yaml", ".yml"} or path.name.startswith("_"):
                continue
            rel = display_relpath(path, book_path)
            card, err = load_yaml_strict(path)
            if err:
                errors.append(f"{rel}: {err}")
                continue
            cards_by_file[path.name] = card
            for field in ("id", "name", "tier", "summary"):
                if not str(card.get(field) or "").strip():
                    errors.append(f"{rel} missing {field}")
            cid = str(card.get("id") or "").strip()
            if cid:
                if cid in seen_char_ids:
                    errors.append(f"{rel} duplicate character id: {cid}")
                seen_char_ids.add(cid)
            tier = str(card.get("tier") or "").strip().upper()
            if tier and tier not in VALID_TIERS:
                errors.append(f"{rel} invalid tier: {tier!r}")
            _check_evidence_shape(card.get("evidence"), rel, errors)

    index_path = chars_dir / "_index.yaml"
    if index_path.is_file():
        index, err = load_yaml_strict(index_path)
        if err:
            errors.append(f"02_canon/characters/_index.yaml: {err}")
        else:
            indexed_files: set[str] = set()
            for row in index.get("characters") or []:
                if not isinstance(row, dict):
                    errors.append("02_canon/characters/_index.yaml: character row must be a mapping")
                    continue
                fname = str(row.get("file") or f"{row.get('id')}.yaml")
                indexed_files.add(fname)
                fpath = chars_dir / fname
                if not fpath.is_file():
                    errors.append(f"character listed in _index.yaml but missing file: {fname}")
                    continue
                card = cards_by_file.get(fname)
                if card is None:
                    continue
                for field in ("id", "name"):
                    idx_val = str(row.get(field) or "").strip()
                    card_val = str(card.get(field) or "").strip()
                    if idx_val and card_val and idx_val != card_val:
                        errors.append(
                            f"_index.yaml {fname} {field}={idx_val!r} != card {card_val!r} "
                            "(run `palimpsest validate --sync-index`)"
                        )
                idx_tier = str(row.get("tier") or "").strip().upper()
                card_tier = str(card.get("tier") or "").strip().upper()
                if idx_tier and card_tier and idx_tier != card_tier:
                    errors.append(
                        f"_index.yaml {fname} tier={idx_tier!r} != card {card_tier!r} "
                        "(run `palimpsest validate --sync-index`)"
                    )
            for fname in sorted(cards_by_file):
                if fname not in indexed_files:
                    errors.append(
                        f"character card {fname} is missing from _index.yaml "
                        "(run `palimpsest validate --sync-index`)"
                    )

    extras_path = chars_dir / "_extras.yaml"
    if extras_path.is_file():
        _extras_data, err = load_yaml_strict(extras_path)
        if err:
            errors.append(f"02_canon/characters/_extras.yaml: {err}")

    # Lore categories
    for category in LORE_CATEGORIES:
        cat_dir = book_path / "02_canon" / category
        if not cat_dir.is_dir():
            continue
        for path in sorted(cat_dir.glob("*.y*ml")):
            if path.suffix.lower() not in {".yaml", ".yml"} or path.name.startswith("_"):
                continue
            rel = display_relpath(path, book_path)
            card, err = load_yaml_strict(path)
            if err:
                errors.append(f"{rel}: {err}")
                continue
            for field in ("id", "name", "summary"):
                if not str(card.get(field) or "").strip():
                    errors.append(f"{rel} missing {field}")
            _check_evidence_shape(card.get("evidence"), rel, errors)

    # Timeline
    timeline_path = book_path / "02_canon" / "timeline" / "events.yaml"
    if timeline_path.is_file():
        tl, err = load_yaml_strict(timeline_path)
        if err:
            errors.append(f"02_canon/timeline/events.yaml: {err}")
        elif tl.get("events") is not None and not isinstance(tl.get("events"), list):
            errors.append("02_canon/timeline/events.yaml: events must be a list")

    # Continuity files (root + any volume-scoped overrides)
    cont_dir = book_path / "03_continuity"
    if cont_dir.is_dir():
        for tpath in sorted(cont_dir.rglob("open_threads.yaml")):
            rel = display_relpath(tpath, book_path)
            tdata, err = load_yaml_strict(tpath)
            if err:
                errors.append(f"{rel}: {err}")
                continue
            for row in tdata.get("threads") or []:
                if not isinstance(row, dict):
                    errors.append(f"{rel}: thread item must be a mapping")
                    continue
                if not str(row.get("id") or "").strip():
                    errors.append(f"{rel}: thread missing id")
                if not str(row.get("title") or "").strip():
                    errors.append(f"{rel}: thread {row.get('id') or '?'} missing title")
                tstat = str(row.get("status") or "").strip()
                if tstat and tstat not in VALID_THREAD_STATUSES:
                    errors.append(f"{rel}: thread {row.get('id') or '?'} invalid status {tstat!r}")

        for spath in sorted(cont_dir.rglob("character_states.yaml")):
            rel = display_relpath(spath, book_path)
            sdata, err = load_yaml_strict(spath)
            if err:
                errors.append(f"{rel}: {err}")
                continue
            for row in sdata.get("states") or []:
                if not isinstance(row, dict):
                    errors.append(f"{rel}: state item must be a mapping")
                    continue
                if not str(row.get("id") or "").strip():
                    errors.append(f"{rel}: character state missing id")

    # Volumes & volume.yaml validation
    ms_dir = book_path / "05_manuscript"
    if ms_dir.is_dir():
        for vpath in sorted(ms_dir.rglob("volume.yaml")):
            rel = display_relpath(vpath, book_path)
            vdata, err = load_yaml_strict(vpath)
            if err:
                errors.append(f"{rel}: {err}")
                continue
            vkind = str(vdata.get("kind") or "").strip()
            if vkind and vkind not in VALID_VOLUME_KINDS:
                errors.append(f"{rel}: invalid volume kind {vkind!r}")

    volumes = discover_volumes(book_path, book_id or book_path.name)
    ids = [v.get("id") for v in volumes]
    if len(ids) != len(set(ids)):
        errors.append(f"duplicate volume ids: {ids}")
    return errors


def _validate_research_notes(book_path: Path, errors: list[str]) -> None:
    research_dir = book_path / "01_sources" / "research"
    if not research_dir.is_dir():
        return
    for path in sorted(research_dir.glob("*.md")):
        if path.name.lower().startswith("readme"):
            continue
        rel = display_relpath(path, book_path)
        text = path.read_text(encoding="utf-8", errors="replace")
        fm, err = parse_front_matter_strict(text)
        if err:
            errors.append(f"{rel}: {err}")
            continue
        if not fm:
            errors.append(f"{rel}: missing YAML front matter")
            continue
        if str(fm.get("kind") or "").strip() != "research":
            errors.append(f"{rel}: research note kind must be 'research'")
        if str(fm.get("trust_level") or "").strip() != "L0":
            errors.append(f"{rel}: research note trust_level must be 'L0'")
        if fm.get("inert_data") is not True:
            errors.append(f"{rel}: research note must set inert_data: true")
        for field in ("provider", "query", "retrieved_at"):
            if not str(fm.get(field) or "").strip():
                errors.append(f"{rel}: missing {field}")
        sha = str(fm.get("sha256") or "").strip()
        if not SHA256_HEX_RE.match(sha):
            errors.append(f"{rel}: invalid or missing sha256 digest")
        sources = fm.get("sources")
        if sources is not None:
            if not isinstance(sources, list):
                errors.append(f"{rel}: sources must be a list")
            else:
                for idx, row in enumerate(sources, start=1):
                    if not isinstance(row, dict):
                        errors.append(f"{rel}: sources[{idx}] must be a mapping")
                        continue
                    row_sha = str(row.get("sha256") or "").strip()
                    if not SHA256_HEX_RE.match(row_sha):
                        errors.append(f"{rel}: sources[{idx}] invalid or missing sha256")
