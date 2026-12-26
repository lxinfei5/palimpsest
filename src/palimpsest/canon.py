"""Single-source-of-truth loaders for 02_canon and 03_continuity."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import yaml

from palimpsest.books import load_yaml

TIER_RANK = {"S": 0, "A": 1, "B": 2, "C": 3}
LORE_CATEGORIES = ("locations", "factions", "items", "rules", "glossary")


def _iter_yaml_cards(directory: Path) -> list[dict]:
    if not directory.is_dir():
        return []
    cards: list[dict] = []
    for path in sorted(directory.glob("*.y*ml")):
        if path.suffix.lower() not in {".yaml", ".yml"}:
            continue
        if path.name.startswith("_"):
            continue
        data = load_yaml(path)
        if not data:
            continue
        card = dict(data)
        card.setdefault("id", path.stem)
        card["_file"] = path.name
        card["_path"] = path
        cards.append(card)
    return cards


def load_characters(book_path: Path) -> list[dict]:
    """Load character cards from 02_canon/characters/<slug>.yaml (the sole source of truth)."""
    cards = _iter_yaml_cards(book_path / "02_canon" / "characters")
    cards.sort(
        key=lambda c: (
            TIER_RANK.get(str(c.get("tier") or "C").upper(), 9),
            str(c.get("id") or ""),
        )
    )
    return cards


def sync_character_index(book_path: Path, book_id: str | None = None) -> Path:
    """Regenerate 02_canon/characters/_index.yaml as a derived view from character cards."""
    chars_dir = book_path / "02_canon" / "characters"
    chars_dir.mkdir(parents=True, exist_ok=True)
    cards = load_characters(book_path)
    meta = load_yaml(book_path / "00_meta" / "book.yaml")
    resolved_id = book_id or str(meta.get("id") or book_path.name)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    rows = [
        {
            "id": str(card.get("id") or ""),
            "name": str(card.get("name") or card.get("id") or ""),
            "tier": str(card.get("tier") or "C").upper(),
            "file": str(card.get("_file") or f"{card.get('id')}.yaml"),
            "summary": str(card.get("summary") or ""),
        }
        for card in cards
    ]
    payload = {
        "book_id": resolved_id,
        "updated_at": today,
        "characters": rows,
    }
    index_path = chars_dir / "_index.yaml"
    header = "# Derived index from 02_canon/characters/<slug>.yaml (do not treat as a second source of truth)\n"
    dumped = yaml.safe_dump(payload, allow_unicode=True, sort_keys=False)
    index_path.write_text(header + dumped, encoding="utf-8")
    return index_path


def load_extras(book_path: Path) -> list[dict]:
    """Load C-tier minor characters from 02_canon/characters/_extras.yaml."""
    data = load_yaml(book_path / "02_canon" / "characters" / "_extras.yaml")
    raw = data.get("extras")
    if raw is None:
        raw = data.get("characters")
    return [row for row in (raw or []) if isinstance(row, dict)]


def load_relationships(book_path: Path) -> str:
    path = book_path / "02_canon" / "characters" / "_relationships.md"
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def load_lore_category(book_path: Path, category: str) -> list[dict]:
    cards = _iter_yaml_cards(book_path / "02_canon" / category)
    for card in cards:
        card["_category"] = category
    return cards


def load_all_lore(book_path: Path) -> dict[str, list[dict]]:
    return {cat: load_lore_category(book_path, cat) for cat in LORE_CATEGORIES}


def load_timeline(book_path: Path) -> list[dict]:
    data = load_yaml(book_path / "02_canon" / "timeline" / "events.yaml")
    return [ev for ev in (data.get("events") or []) if isinstance(ev, dict)]


def load_divergence(book_path: Path) -> dict:
    """Load optional AU divergence ledger at 02_canon/divergence.yaml."""
    return load_yaml(book_path / "02_canon" / "divergence.yaml")


def load_canon_refs(book_path: Path) -> list[str]:
    """Return explicitly declared read-only upstream book IDs from 00_meta/book.yaml."""
    meta = load_yaml(book_path / "00_meta" / "book.yaml")
    raw = meta.get("canon_refs")
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        ref = str(item or "").strip()
        if ref and ref not in seen:
            seen.add(ref)
            out.append(ref)
    return out


def resolve_upstream_books(book_path: Path) -> list[tuple[str, Path]]:
    """Resolve explicitly declared read-only upstream books in topological order (BFS).

    Strictly stays inside the sibling `books/` parent directory and guards against cycles.
    Returns empty list unless `book.yaml` declares `canon_refs`.
    """
    books_root = book_path.resolve().parent
    self_id = book_path.resolve().name
    visited: set[str] = {self_id}
    queue: list[Path] = [book_path.resolve()]
    resolved: list[tuple[str, Path]] = []

    while queue:
        current = queue.pop(0)
        for ref_id in load_canon_refs(current):
            if ref_id in visited:
                continue
            visited.add(ref_id)
            candidate = (books_root / ref_id).resolve()
            if candidate.parent != books_root or not (candidate / "00_meta" / "book.yaml").is_file():
                continue
            resolved.append((ref_id, candidate))
            queue.append(candidate)
    return resolved


def load_effective_characters(book_path: Path, *, include_refs: bool = True) -> list[dict]:
    """Load local character cards merged with read-only upstream `canon_refs` characters.

    Local cards win on ID collision; upstream cards are tagged `_source_book` and `_readonly`.
    """
    local_cards = load_characters(book_path)
    if not include_refs:
        return local_cards

    by_id: dict[str, dict] = {}
    for card in local_cards:
        cid = str(card.get("id") or "")
        if cid:
            by_id[cid] = card

    merged: list[dict] = list(local_cards)
    for ref_id, ref_path in resolve_upstream_books(book_path):
        for card in load_characters(ref_path):
            cid = str(card.get("id") or "")
            if cid and cid in by_id:
                continue
            copied = dict(card)
            copied["_source_book"] = ref_id
            copied["_readonly"] = True
            merged.append(copied)
            if cid:
                by_id[cid] = copied

    merged.sort(
        key=lambda c: (
            TIER_RANK.get(str(c.get("tier") or "C").upper(), 9),
            0 if not c.get("_readonly") else 1,
            str(c.get("id") or ""),
        )
    )
    return merged


def load_effective_lore(book_path: Path, *, include_refs: bool = True) -> dict[str, list[dict]]:
    """Load local lore merged with read-only upstream `canon_refs` lore (local wins on ID)."""
    merged = load_all_lore(book_path)
    if not include_refs:
        return merged

    seen_by_cat: dict[str, set[str]] = {
        cat: {str(c.get("id") or "") for c in cards if c.get("id")}
        for cat, cards in merged.items()
    }
    for ref_id, ref_path in resolve_upstream_books(book_path):
        ref_lore = load_all_lore(ref_path)
        for cat in LORE_CATEGORIES:
            for card in ref_lore.get(cat) or []:
                cid = str(card.get("id") or "")
                if cid and cid in seen_by_cat[cat]:
                    continue
                copied = dict(card)
                copied["_source_book"] = ref_id
                copied["_readonly"] = True
                merged[cat].append(copied)
                if cid:
                    seen_by_cat[cat].add(cid)
    return merged


def load_effective_timeline(book_path: Path, *, include_refs: bool = True) -> list[dict]:
    """Load upstream timeline events (read-only tagged) followed by local timeline events."""
    events: list[dict] = []
    if include_refs:
        for ref_id, ref_path in resolve_upstream_books(book_path):
            for ev in load_timeline(ref_path):
                copied = dict(ev)
                copied["_source_book"] = ref_id
                copied["_readonly"] = True
                events.append(copied)
    events.extend(load_timeline(book_path))
    return events


def find_character(book_path: Path, identifier: str, *, include_refs: bool = True) -> dict | None:
    """Find a character card by id, name, or alias (local first, then read-only canon_refs)."""
    want = (identifier or "").strip()
    if not want:
        return None
    want_l = want.lower()
    cards = load_effective_characters(book_path, include_refs=include_refs)
    for card in cards:
        if str(card.get("id") or "").strip().lower() == want_l:
            return card
    for card in cards:
        if str(card.get("name") or "").strip().lower() == want_l:
            return card
        for alias in card.get("aliases") or []:
            if str(alias or "").strip().lower() == want_l:
                return card
    return None


def canon_counts(book_path: Path) -> dict[str, int]:
    """Return entity counts across all 02_canon categories (excluding _* helper files)."""
    characters = load_characters(book_path)
    extras = load_extras(book_path)
    lore = load_all_lore(book_path)
    timeline = load_timeline(book_path)
    counts = {
        "characters": len(characters),
        "extras": len(extras),
        "locations": len(lore["locations"]),
        "factions": len(lore["factions"]),
        "items": len(lore["items"]),
        "rules": len(lore["rules"]),
        "glossary": len(lore["glossary"]),
        "timeline": len(timeline),
    }
    counts["total_canon"] = (
        counts["characters"]
        + counts["locations"]
        + counts["factions"]
        + counts["items"]
        + counts["rules"]
        + counts["glossary"]
    )
    return counts


def resolve_continuity_file(book_path: Path, filename: str, volume: str | None = None) -> Path:
    """Resolve a 03_continuity file, preferring volume-scoped override when present."""
    base = book_path / "03_continuity"
    if volume:
        scoped = base / "volumes" / volume / filename
        if scoped.is_file():
            return scoped
    return base / filename


def load_character_states(book_path: Path, volume: str | None = None) -> tuple[dict, Path]:
    path = resolve_continuity_file(book_path, "character_states.yaml", volume=volume)
    return load_yaml(path), path


def load_open_threads(book_path: Path, volume: str | None = None) -> tuple[dict, Path]:
    path = resolve_continuity_file(book_path, "open_threads.yaml", volume=volume)
    return load_yaml(path), path


def load_conflicts(book_path: Path, volume: str | None = None) -> tuple[str, Path]:
    path = resolve_continuity_file(book_path, "conflicts.md", volume=volume)
    text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    return text, path


def strip_internal_keys(card: dict) -> dict:
    """Return a JSON-safe copy of a loaded canon card without internal _* metadata."""
    return {k: v for k, v in card.items() if not k.startswith("_")}
