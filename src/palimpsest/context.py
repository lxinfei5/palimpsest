"""Assemble a pasteable context pack (AGENTS.md §8 priorities 1–7)."""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from palimpsest.books import load_yaml, require_book
from palimpsest.canon import (
    load_character_states,
    load_effective_characters,
    load_effective_lore,
    load_open_threads,
    resolve_upstream_books,
)
from palimpsest.chapters import display_relpath, normalize_chapter_id, parse_front_matter
from palimpsest.paths import find_root
from palimpsest.quality import find_brief
from palimpsest.volumes import discover_volumes, list_md_chapters

PROTECTED_MAX_PRIORITY = 4
DEFAULT_MAX_CHARS = 8000
CHUNK_MIN = 800
CHUNK_MAX = 1200
CHUNK_OVERLAP = 80
SA_TIERS = {"S", "A"}
LORE_ORDER = ("locations", "rules", "items", "factions", "glossary")
MIN_PROSE_SLICE = 240


@dataclass(frozen=True)
class Section:
    priority: int
    label: str
    relpath: str
    text: str
    core: bool = True
    structured: bool = False


def register_cli(subparsers) -> None:
    parser = subparsers.add_parser(
        "context",
        help="assemble a pasteable context pack (AGENTS.md §8, priorities 1–7)",
    )
    parser.add_argument("book_id", help="book sandbox id, e.g. harbor-bell")
    parser.add_argument(
        "--volume",
        help="focus volume id (e.g. continue, rewrite, original)",
    )
    parser.add_argument(
        "--chapter",
        help="focus chapter id (includes previous or source chapter), e.g. c004",
    )
    parser.add_argument(
        "--kind",
        choices=("auto", "continue", "rewrite", "dialogue"),
        default="auto",
        help="task kind for brief & prompt selection (default: auto)",
    )
    parser.add_argument(
        "--characters",
        help="comma-separated character ids/names to pin as core P3 (useful in dialogue mode)",
    )
    parser.add_argument(
        "--scene",
        help="optional scene premise injected at P2 (useful in dialogue mode)",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=DEFAULT_MAX_CHARS,
        help="character budget; drops P7 -> P6 -> P5 without slicing YAML blocks",
    )
    parser.add_argument(
        "--write-chunks",
        action="store_true",
        help="write 01_sources/chunks slices from normalized chapters",
    )
    parser.add_argument(
        "--include-research",
        action="store_true",
        help="also include L0 archived notes from 01_sources/research/ at priority 7",
    )
    parser.set_defaults(func=cmd_context)


def cmd_context(args: argparse.Namespace) -> int:
    root = find_root(getattr(args, "root", None))
    book_id = args.book_id
    book_path = require_book(root, book_id)

    if getattr(args, "write_chunks", False):
        written = write_source_chunks(book_path)
        dest = book_path / "01_sources" / "chunks"
        print(f"wrote {len(written)} chunk file(s) under {dest}", file=sys.stderr)

    raw_chars = getattr(args, "characters", None) or ""
    pinned_chars = [c.strip() for c in raw_chars.split(",") if c.strip()] if raw_chars else None

    pack, warnings = assemble_context(
        book_path,
        book_id,
        chapter=getattr(args, "chapter", None),
        volume=getattr(args, "volume", None),
        kind=getattr(args, "kind", "auto"),
        max_chars=int(getattr(args, "max_chars", DEFAULT_MAX_CHARS)),
        include_research=bool(getattr(args, "include_research", False)),
        characters=pinned_chars,
        scene=getattr(args, "scene", None),
    )
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    sys.stdout.write(pack)
    if pack and not pack.endswith("\n"):
        sys.stdout.write("\n")
    return 0


def assemble_context(
    book_path: Path,
    book_id: str,
    *,
    chapter: str | None = None,
    volume: str | None = None,
    kind: str = "auto",
    max_chars: int = DEFAULT_MAX_CHARS,
    include_research: bool = False,
    characters: list[str] | None = None,
    scene: str | None = None,
) -> tuple[str, list[str]]:
    """Return (pack_text, warnings). Core priorities 1–4 are never dropped."""
    extra_warnings: list[str] = []
    sections = collect_sections(
        book_path,
        book_id,
        chapter=chapter,
        volume=volume,
        kind=kind,
        include_research=include_research,
        characters=characters,
        scene=scene,
        warnings=extra_warnings,
    )
    header = _pack_header(book_id, chapter, volume, max_chars, kind=kind, characters=characters)
    pack, cut_warnings = apply_budget_sections(header, sections, max_chars)
    return pack, extra_warnings + cut_warnings


def collect_sections(
    book_path: Path,
    book_id: str,
    *,
    chapter: str | None = None,
    volume: str | None = None,
    kind: str = "auto",
    include_research: bool = False,
    characters: list[str] | None = None,
    scene: str | None = None,
    warnings: list[str] | None = None,
) -> list[Section]:
    warnings = warnings if warnings is not None else []
    volumes = discover_volumes(book_path, book_id)
    if volume and not any(str(v.get("id")) == volume for v in volumes):
        raise ValueError(f"volume not found: {volume}")

    chapter_sections, focus_vol_kind = _section_chapters(
        book_path, volumes, chapter=chapter, volume=volume, warnings=warnings
    )
    resolved_kind = _resolve_task_kind(kind, focus_vol_kind, volumes)

    system_sections = _section_system(book_path, kind=resolved_kind)
    brief_sections = _section_briefs(book_path, chapter=chapter, kind=resolved_kind, scene=scene)
    divergence_sections = _section_divergence(book_path)

    focus_parts = [s.text for s in (*brief_sections, *divergence_sections, *chapter_sections)]
    if scene:
        focus_parts.append(scene)
    if characters:
        focus_parts.extend(characters)
    focus_blob = "\n".join(focus_parts)

    char_sections = _section_characters(
        book_path,
        volume=volume,
        focus_blob=focus_blob,
        pinned=characters,
    )
    lore_sections = _section_lore(book_path, focus_blob=focus_blob)
    thread_sections = _section_threads(book_path, volume=volume)
    chunk_sections = _section_chunks(book_path)
    research_sections = _section_research(book_path) if include_research else []

    return [
        *system_sections,
        *brief_sections,
        *divergence_sections,
        *char_sections,
        *lore_sections,
        *thread_sections,
        *chapter_sections,
        *chunk_sections,
        *research_sections,
    ]


def apply_budget(full: str, protected: str, max_chars: int) -> tuple[str, list[str]]:
    """Legacy text-based budget helper kept for compatibility."""
    if max_chars < 0:
        max_chars = 0
    if len(full) <= max_chars:
        return full, []
    if len(protected) > max_chars:
        return protected, [
            f"priorities 1–4 exceed --max-chars ({max_chars}); "
            f"included in full ({len(protected)} chars), later items dropped"
        ]
    cut = full[:max_chars]
    nl = cut.rfind("\n")
    if nl >= len(protected):
        cut = cut[: nl + 1]
    if not cut.endswith("\n"):
        cut += "\n"
    return cut, [f"truncated from the bottom (cut 7 then 6) to --max-chars {max_chars}"]


def apply_budget_sections(
    header: str,
    sections: list[Section],
    max_chars: int,
) -> tuple[str, list[str]]:
    """Assemble sections in canonical P1–P7 order, dropping lowest-value blocks when over budget.

    Drop order when over budget:
      1. P7 source chunks (bottom-up)
      2. Unmentioned background P4/P3 cards (core=False, bottom-up, e.g. timeline/unreferenced lore)
      3. P6 chapters (oldest first, preserving focus chapter as long as possible)
      4. P5 open threads
    Core P1–P4 (system, brief, S-tier + mentioned A-tier, states, relevant lore) are NEVER dropped,
    and structured YAML blocks are never sliced mid-object.
    """
    if max_chars < 0:
        max_chars = 0

    full = _render_pack(header, sections)
    if len(full) <= max_chars:
        return full, []

    indexed = list(enumerate(sections))
    core_indices = {
        idx for idx, sec in indexed if sec.priority <= PROTECTED_MAX_PRIORITY and sec.core
    }
    core_sections = [sections[i] for i in sorted(core_indices)]
    core_text = _render_pack(header, core_sections)

    if len(core_text) > max_chars:
        return core_text, [
            f"priorities 1–4 exceed --max-chars ({max_chars}); "
            f"core P1–P4 included in full ({len(core_text)} chars), later items dropped"
        ]

    # Build removal queue from lowest value to highest value (preserving core P1–P4).
    drop_queue: list[tuple[int, str]] = []
    # 1. P7 chunks (last first)
    for idx, sec in reversed(indexed):
        if sec.priority == 7:
            drop_queue.append((idx, "p7"))
    # 2. Non-core P4/P3 background (last first, so timeline drops before unmentioned locations)
    for idx, sec in reversed(indexed):
        if sec.priority <= PROTECTED_MAX_PRIORITY and not sec.core:
            drop_queue.append((idx, "bg"))
    # 3. P6 chapters (oldest first so the focus chapter stays longest)
    for idx, sec in indexed:
        if sec.priority == 6:
            drop_queue.append((idx, "p6"))
    # 4. P5 threads
    for idx, sec in reversed(indexed):
        if sec.priority == 5:
            drop_queue.append((idx, "p5"))

    kept: set[int] = set(range(len(sections)))
    dropped_bg = 0
    dropped_trailing = 0
    last_dropped_prose: int | None = None

    for idx, bucket in drop_queue:
        candidate = _render_pack(header, [sections[i] for i in sorted(kept)])
        if len(candidate) <= max_chars:
            break
        kept.remove(idx)
        if bucket == "bg":
            dropped_bg += 1
        else:
            dropped_trailing += 1
            if not sections[idx].structured:
                last_dropped_prose = idx

    kept_list = [sections[i] for i in sorted(kept)]
    rendered = _render_pack(header, kept_list)

    # If a dropped prose section (P6/P7) can be cleanly sliced into remaining budget, include its top lines.
    if last_dropped_prose is not None and len(rendered) < max_chars:
        sec = sections[last_dropped_prose]
        block = _render_section(sec).rstrip() + "\n"
        marker = "\n[...truncated]\n"
        avail = max_chars - len(rendered) - 2
        if avail >= MIN_PROSE_SLICE + len(marker):
            sliced = block[: avail - len(marker)]
            nl = sliced.rfind("\n")
            if nl > 0:
                sliced = sliced[:nl]
            # Insert in canonical order
            sliced_sec = Section(
                priority=sec.priority,
                label=sec.label,
                relpath=sec.relpath,
                text=sliced.split("\n\n", 1)[-1].rstrip("\n") + "\n[...truncated]",
                core=sec.core,
                structured=False,
            )
            merged: list[tuple[int, Section]] = [(i, sections[i]) for i in sorted(kept)]
            merged.append((last_dropped_prose, sliced_sec))
            merged.sort(key=lambda pair: pair[0])
            cand = _render_pack(header, [s for _, s in merged])
            if len(cand) <= max_chars:
                rendered = cand

    warnings: list[str] = []
    if dropped_bg:
        warnings.append(
            f"budget tight ({max_chars} chars): omitted {dropped_bg} unmentioned background P3/P4 item(s)"
        )
    if dropped_trailing or dropped_bg:
        warnings.append(
            f"truncated from the bottom (cut 7 then 6, preserving complete YAML blocks) to --max-chars {max_chars}"
        )
    return rendered, warnings


def write_source_chunks(book_path: Path) -> list[Path]:
    """Slice normalized chapters into 01_sources/chunks (no LLM)."""
    sources = _normalized_chapter_paths(book_path)
    dest = book_path / "01_sources" / "chunks"
    dest.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for src in sources:
        text = src.read_text(encoding="utf-8", errors="replace")
        parts = slice_source_text(text)
        if not parts:
            continue
        stem = _chunk_stem(src)
        for index, part in enumerate(parts):
            name = f"{stem}.md" if index == 0 else f"{stem}_{index + 1:02d}.md"
            path = dest / name
            payload = part if part.endswith("\n") else part + "\n"
            path.write_text(payload, encoding="utf-8")
            written.append(path)
    return written


def slice_source_text(
    text: str,
    *,
    min_size: int = CHUNK_MIN,
    max_size: int = CHUNK_MAX,
    overlap: int = CHUNK_OVERLAP,
) -> list[str]:
    """Deterministic windows of ~800–1200 chars with ~80-char overlap."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return []
    n = len(text)
    if n <= max_size or max_size <= 0:
        return [text]
    overlap = max(0, min(overlap, max_size - 1))
    slices: list[str] = []
    start = 0
    while start < n:
        end = min(start + max_size, n)
        if end < n:
            window = text[start:end]
            br = window.rfind("\n", min_size)
            if br >= min_size:
                end = start + br + 1
        chunk = text[start:end]
        if chunk:
            slices.append(chunk)
        if end >= n:
            break
        nxt = end - overlap
        if nxt <= start:
            nxt = end
        start = nxt
    return slices


def _pack_header(
    book_id: str,
    chapter: str | None,
    volume: str | None,
    max_chars: int,
    *,
    kind: str = "auto",
    characters: list[str] | None = None,
) -> str:
    lines = [
        f"# Context pack · {book_id}",
        "priorities: 1 system · 2 brief/divergence · 3 S/A + states · 4 lore · 5 threads · 6 chapters · 7 chunks",
    ]
    if kind and kind != "auto":
        lines.append(f"task-kind: {kind}")
    if volume:
        lines.append(f"focus-volume: {volume}")
    if chapter:
        lines.append(f"focus-chapter: {normalize_chapter_id(chapter)}")
    if characters:
        lines.append(f"pinned-characters: {', '.join(characters)}")
    lines.append(f"max-chars: {max_chars}")
    return "\n".join(lines)


def _render_pack(header: str, sections: list[Section]) -> str:
    parts = [header.rstrip(), ""]
    for section in sections:
        parts.append(_render_section(section).rstrip())
        parts.append("")
    return "\n".join(parts).rstrip() + "\n"


def _render_section(section: Section) -> str:
    lines = [f"## {section.priority} · {section.label}"]
    if section.relpath:
        lines.append(f"### {section.relpath}")
    lines.append("")
    lines.append(section.text.rstrip("\n"))
    return "\n".join(lines)


def _add_file(
    book_path: Path,
    path: Path,
    priority: int,
    label: str,
    *,
    core: bool = True,
) -> Section | None:
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        return None
    structured = path.suffix.lower() in {".yaml", ".yml", ".json"}
    return Section(
        priority=priority,
        label=label,
        relpath=display_relpath(path, book_path),
        text=text,
        core=core,
        structured=structured,
    )


def _resolve_task_kind(explicit: str, focus_vol_kind: str | None, volumes: list[dict]) -> str:
    if explicit in {"continue", "rewrite", "dialogue"}:
        return explicit
    if focus_vol_kind in {"continue", "rewrite", "dialogue"}:
        return focus_vol_kind
    for vol in reversed(volumes):
        vk = str(vol.get("kind") or "")
        if vk in {"continue", "rewrite", "dialogue"}:
            return vk
    return "continue"


def _section_system(book_path: Path, *, kind: str = "continue") -> list[Section]:
    out: list[Section] = []
    section = _add_file(book_path, book_path / "06_prompts" / "system.md", 1, "system")
    if section:
        out.append(section)
    meta = load_yaml(book_path / "00_meta" / "book.yaml")
    presets = [str(p).lower() for p in (meta.get("presets") or [])]
    source_type = (
        str((meta.get("source") or {}).get("type") or "").lower()
        if isinstance(meta.get("source"), dict)
        else ""
    )
    if "fanwork" in presets or source_type == "fanwork":
        fw = _add_file(book_path, book_path / "06_prompts" / "fanwork.md", 1, "fanwork rules")
        if fw:
            out.append(fw)
    if kind == "dialogue":
        dlg = _add_file(book_path, book_path / "06_prompts" / "dialogue.md", 1, "dialogue rules")
        if dlg:
            out.append(dlg)
    return out


def _section_divergence(book_path: Path) -> list[Section]:
    div = _add_file(book_path, book_path / "02_canon" / "divergence.yaml", 2, "AU divergence ledger", core=True)
    return [div] if div else []


def _section_briefs(
    book_path: Path,
    *,
    chapter: str | None,
    kind: str,
    scene: str | None = None,
) -> list[Section]:
    out: list[Section] = []
    if scene and scene.strip():
        out.append(
            Section(
                priority=2,
                label="dialogue scene premise",
                relpath="(cli --scene)",
                text=scene.strip(),
                core=True,
                structured=False,
            )
        )
    brief = find_brief(book_path, chapter, kind)
    if brief is not None:
        sec = _add_file(book_path, brief, 2, "outline brief")
        if sec:
            out.append(sec)
        return out
    outline = book_path / "04_outline"
    if not outline.is_dir():
        return out
    for path in sorted(
        p
        for p in outline.iterdir()
        if p.is_file() and "brief" in p.name.lower() and p.suffix.lower() in {".md", ".txt"}
    ):
        sec = _add_file(book_path, path, 2, "outline brief")
        if sec:
            out.append(sec)
    return out


def _card_mentioned(card: dict, focus_blob: str) -> bool:
    if not focus_blob:
        return True
    keys: list[str] = []
    for field in ("name", "id"):
        val = str(card.get(field) or "").strip()
        if len(val) >= 2:
            keys.append(val)
    for alias in card.get("aliases") or []:
        val = str(alias).strip()
        if len(val) >= 2:
            keys.append(val)
    return any(k in focus_blob for k in keys)


def _card_matches_pinned(card: dict, pinned_lower: set[str]) -> bool:
    if not pinned_lower:
        return False
    for field in ("id", "name"):
        val = str(card.get(field) or "").strip().lower()
        if val and val in pinned_lower:
            return True
    for alias in card.get("aliases") or []:
        val = str(alias or "").strip().lower()
        if val and val in pinned_lower:
            return True
    return False


def _section_characters(
    book_path: Path,
    *,
    volume: str | None,
    focus_blob: str,
    pinned: list[str] | None = None,
) -> list[Section]:
    pinned_lower = {p.strip().lower() for p in (pinned or []) if p.strip()}
    relevant: list[Section] = []
    deferred: list[Section] = []
    for card in load_effective_characters(book_path, include_refs=True):
        tier = str(card.get("tier") or "C").upper()
        is_pinned = _card_matches_pinned(card, pinned_lower)
        if tier not in SA_TIERS and not is_pinned:
            continue
        cpath = card.get("_path")
        if not isinstance(cpath, Path):
            continue
        source_book = card.get("_source_book")
        is_core = is_pinned or (tier == "S" and not source_book) or _card_mentioned(card, focus_blob)
        if source_book:
            text = cpath.read_text(encoding="utf-8", errors="replace")
            sec = (
                Section(
                    priority=3,
                    label=f"upstream character {tier} ({source_book}, read-only)",
                    relpath=f"canon_refs/{source_book}/02_canon/characters/{cpath.name}",
                    text=text,
                    core=is_core,
                    structured=True,
                )
                if text.strip()
                else None
            )
        else:
            sec = _add_file(book_path, cpath, 3, f"character {tier}", core=is_core)
        if sec:
            (relevant if is_core else deferred).append(sec)

    _states_data, states_path = load_character_states(book_path, volume=volume)
    states_sec = _add_file(book_path, states_path, 3, "character states", core=True)
    out = [*relevant, *deferred]
    if states_sec:
        out.append(states_sec)
    return out


def _section_lore(book_path: Path, *, focus_blob: str) -> list[Section]:
    lore_by_cat = load_effective_lore(book_path, include_refs=True)
    relevant: list[Section] = []
    other: list[Section] = []
    for category in LORE_ORDER:
        for card in lore_by_cat.get(category) or []:
            cpath = card.get("_path")
            if not isinstance(cpath, Path):
                continue
            is_rel = _card_mentioned(card, focus_blob)
            source_book = card.get("_source_book")
            if source_book:
                text = cpath.read_text(encoding="utf-8", errors="replace")
                sec = (
                    Section(
                        priority=4,
                        label=f"upstream lore {category} ({source_book}, read-only)",
                        relpath=f"canon_refs/{source_book}/02_canon/{category}/{cpath.name}",
                        text=text,
                        core=is_rel,
                        structured=True,
                    )
                    if text.strip()
                    else None
                )
            else:
                sec = _add_file(book_path, cpath, 4, f"lore {category}", core=is_rel)
            if sec:
                (relevant if is_rel else other).append(sec)

    timeline_path = book_path / "02_canon" / "timeline" / "events.yaml"
    tl_sec = _add_file(book_path, timeline_path, 4, "lore timeline", core=False)
    if tl_sec:
        other.append(tl_sec)
    for ref_id, ref_path in resolve_upstream_books(book_path):
        ref_tl = ref_path / "02_canon" / "timeline" / "events.yaml"
        if ref_tl.is_file():
            text = ref_tl.read_text(encoding="utf-8", errors="replace")
            if text.strip():
                other.append(
                    Section(
                        priority=4,
                        label=f"upstream timeline ({ref_id}, read-only)",
                        relpath=f"canon_refs/{ref_id}/02_canon/timeline/events.yaml",
                        text=text,
                        core=False,
                        structured=True,
                    )
                )
    return [*relevant, *other]


def _section_threads(book_path: Path, *, volume: str | None) -> list[Section]:
    _data, path = load_open_threads(book_path, volume=volume)
    section = _add_file(book_path, path, 5, "open threads", core=False)
    return [section] if section else []


def _select_nearby_chapters(
    volumes: list[dict],
    *,
    chapter: str | None,
    volume: str | None,
    warnings: list[str],
) -> tuple[list[Path], str | None]:
    all_entries: list[tuple[dict, Path]] = []
    for vol in volumes:
        for path in vol.get("chapters") or []:
            all_entries.append((vol, path))
    if not all_entries:
        return [], None

    scoped_entries = (
        [(v, p) for v, p in all_entries if str(v.get("id")) == volume]
        if volume
        else all_entries
    )
    if not scoped_entries:
        return [], None

    if not chapter:
        picked = scoped_entries[-3:]
        return [p for _v, p in picked], str(picked[-1][0].get("kind") or "")

    want = normalize_chapter_id(chapter)
    match_idx = next(
        (i for i, (_v, p) in enumerate(scoped_entries) if normalize_chapter_id(p.name) == want),
        None,
    )
    if match_idx is None:
        warnings.append(f"chapter {want} not found in manuscript; using nearest 1–3 chapters")
        picked = scoped_entries[-3:]
        return [p for _v, p in picked], str(picked[-1][0].get("kind") or "")

    target_vol, target_path = scoped_entries[match_idx]
    vol_kind = str(target_vol.get("kind") or "")

    # For a rewrite chapter, pair it with its original source chapter if available.
    if vol_kind == "rewrite":
        meta = parse_front_matter(target_path.read_text(encoding="utf-8", errors="replace"))
        src_ref = normalize_chapter_id(str(meta.get("source") or meta.get("source_chapter") or want))
        orig_match = next(
            (
                p
                for v, p in all_entries
                if v.get("kind") == "original" and normalize_chapter_id(p.name) == src_ref
            ),
            None,
        )
        if orig_match is not None and orig_match != target_path:
            return [orig_match, target_path], vol_kind

    # Otherwise include the immediately preceding chapter in global reading order.
    global_idx = next(i for i, (_v, p) in enumerate(all_entries) if p == target_path)
    start = max(0, global_idx - 1)
    return [p for _v, p in all_entries[start : global_idx + 1]], vol_kind


def _section_chapters(
    book_path: Path,
    volumes: list[dict],
    *,
    chapter: str | None,
    volume: str | None,
    warnings: list[str],
) -> tuple[list[Section], str | None]:
    selected, vol_kind = _select_nearby_chapters(
        volumes, chapter=chapter, volume=volume, warnings=warnings
    )
    out: list[Section] = []
    for path in selected:
        section = _add_file(book_path, path, 6, "manuscript chapter", core=False)
        if section:
            out.append(section)
    return out, vol_kind


def _section_chunks(book_path: Path) -> list[Section]:
    folder = book_path / "01_sources" / "chunks"
    out: list[Section] = []
    for path in list_md_chapters(folder):
        section = _add_file(book_path, path, 7, "source chunk", core=False)
        if section:
            out.append(section)
    return out


def _section_research(book_path: Path) -> list[Section]:
    folder = book_path / "01_sources" / "research"
    if not folder.is_dir():
        return []
    out: list[Section] = []
    for path in sorted(folder.glob("*.md")):
        if path.name.lower().startswith("readme"):
            continue
        section = _add_file(book_path, path, 7, "research note (L0 inert)", core=False)
        if section:
            out.append(section)
    return out


def _normalized_chapter_paths(book_path: Path) -> list[Path]:
    chapters = book_path / "01_sources" / "normalized" / "chapters"
    found = list_md_chapters(chapters)
    if found:
        return found
    full = book_path / "01_sources" / "normalized" / "full.md"
    return [full] if full.is_file() else []


def _chunk_stem(path: Path) -> str:
    low = path.name.lower()
    if low.startswith("full"):
        return "full"
    return normalize_chapter_id(path.name)
