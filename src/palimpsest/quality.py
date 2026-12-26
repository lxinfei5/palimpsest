"""Continue/rewrite quality gates."""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass, field
from pathlib import Path

from palimpsest.books import load_yaml, require_book
from palimpsest.chapters import (
    chapter_sort_key,
    count_chars_words,
    display_relpath,
    normalize_chapter_id,
    parse_front_matter,
    parse_front_matter_strict,
)
from palimpsest.paths import find_root
from palimpsest.volumes import discover_volumes

ALLOWED_KINDS = frozenset({"continue", "rewrite", "dialogue"})
DEFAULT_LATEST_KINDS = frozenset({"continue", "rewrite"})
VALID_DIALOGUE_CANON_STATUSES = frozenset({"draft", "reviewed", "promoted"})
REWRITE_SOURCE_FIELDS = ("source", "source_chapter")
SOURCE_FIELDS = ("source_after", "source", "source_chapter")
SESSION_HEADINGS = ("Input", "Actions", "Open questions")

LENGTH_RANGE_RE = re.compile(
    r"(?:目标字数|字数)\s*[：:]\s*(\d+)\s*[-–—~～至到]\s*(\d+)",
)
LENGTH_SINGLE_RE = re.compile(r"(?:目标字数|字数)\s*[：:]\s*(\d+)")
HEADING_RES = {
    name: re.compile(rf"^#{{1,6}}\s+{re.escape(name)}\s*$", re.I | re.M)
    for name in SESSION_HEADINGS
}
TASK_LINE_RE = re.compile(r"^[-*]\s*task:\s*(\S+)", re.I | re.M)
CHAPTER_LINE_RE = re.compile(r"^[-*]\s*chapter:\s*([crsd]\d+)", re.I | re.M)
ACTIONS_SECTION_RE = re.compile(r"(?ims)^#{1,6}\s+Actions\b(.*?)(?=^#{1,6}\s+|\Z)")
ANY_CHAPTER_REF_RE = re.compile(r"(?<![a-z0-9])([crsd]\d{2,4})(?![a-z0-9])", re.I)
NEXT_SECTION_RE = re.compile(r"(?ims)^#{1,6}\s+Next\b.*?(?=^#{1,6}\s+|\Z)")

__all__ = [
    "QualityReport",
    "check_quality",
    "count_chars_words",
    "find_brief",
    "find_session_log",
    "format_report",
    "normalize_chapter_id",
    "parse_front_matter",
    "parse_length_target",
    "register_cli",
]


@dataclass
class QualityReport:
    book_id: str
    volume: str | None = None
    chapter_id: str | None = None
    path: Path | None = None
    kind: str | None = None
    source_field: str | None = None
    source: str | None = None
    chars: int | None = None
    words: int | None = None
    target_min: int | None = None
    target_max: int | None = None
    brief_path: Path | None = None
    session_path: Path | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def register_cli(subparsers) -> None:
    p = subparsers.add_parser("quality", help="continue/rewrite quality gates")
    p.add_argument("book_id")
    p.add_argument("--volume", help="limit chapter lookup to a specific volume id (e.g. continue, rewrite)")
    p.add_argument("--chapter", help="target chapter id, e.g. c004")
    p.set_defaults(func=cmd_quality)


def cmd_quality(args: argparse.Namespace) -> int:
    root = find_root(getattr(args, "root", None))
    book_id = args.book_id
    book = require_book(root, book_id)
    report = check_quality(
        book,
        book_id,
        chapter=getattr(args, "chapter", None),
        volume=getattr(args, "volume", None),
    )
    print(format_report(report))
    return 0 if report.ok else 1


def check_quality(
    book: Path,
    book_id: str,
    chapter: str | None = None,
    volume: str | None = None,
) -> QualityReport:
    report = QualityReport(book_id=book_id, volume=volume)
    load_yaml(book / "00_meta" / "book.yaml")
    entries = _iter_chapters(book, book_id, volume=volume)

    if chapter:
        want = normalize_chapter_id(chapter)
        report.chapter_id = want
        matches = [e for e in entries if e["id"] == want]
        if not matches:
            scope_note = f" in volume {volume}" if volume else ""
            report.errors.append(f"missing chapter: {want}{scope_note}")
            return report
        matches.sort(
            key=lambda e: (
                0 if e["volume_kind"] in ALLOWED_KINDS else 1,
                str(e["path"]),
            )
        )
        entry = matches[0]
    else:
        entry = _latest_continue_rewrite(entries, explicit_volume=bool(volume))
        if entry is None:
            scope_note = f" in volume {volume}" if volume else ""
            report.errors.append(f"missing chapter: no continue/rewrite chapter found{scope_note}")
            return report
        report.chapter_id = entry["id"]

    report.volume = str(entry["volume_id"])
    report.path = entry["path"]
    text = entry["path"].read_text(encoding="utf-8", errors="replace")
    meta, fm_err = parse_front_matter_strict(text)
    if fm_err:
        report.errors.append(fm_err)

    chap_id = str(meta.get("id") or "").strip()
    kind = str(meta.get("kind") or "").strip().lower()

    if not chap_id:
        report.errors.append("missing required front matter: id")
    elif report.chapter_id and normalize_chapter_id(chap_id) != report.chapter_id:
        report.warnings.append(
            f"front matter id {chap_id!r} != chapter {report.chapter_id!r}"
        )

    if not kind:
        report.errors.append("missing required front matter: kind")
    elif kind not in ALLOWED_KINDS:
        report.errors.append(f"bad kind: {kind}")
    else:
        report.kind = kind

    _validate_source_field(meta, kind, report)

    report.chars, report.words = count_chars_words(text)
    effective_kind = report.kind or str(entry["volume_kind"])
    _apply_brief(book, report, effective_kind)
    _apply_session(book, report, effective_kind)
    return report


def _validate_source_field(meta: dict, kind: str, report: QualityReport) -> None:
    if kind == "continue":
        val = str(meta.get("source_after") or "").strip()
        if val:
            report.source_field = "source_after"
            report.source = val
            return
        alt_field, alt_val = source_from_meta(meta)
        if alt_val:
            report.errors.append(
                f"continue chapter requires front matter: source_after (got {alt_field})"
            )
        else:
            report.errors.append("missing required front matter: source_after")
        return

    if kind == "rewrite":
        for key in REWRITE_SOURCE_FIELDS:
            val = str(meta.get(key) or "").strip()
            if val:
                report.source_field = key
                report.source = val
                return
        if str(meta.get("source_after") or "").strip():
            report.errors.append(
                "rewrite chapter requires front matter: source or source_chapter (got source_after)"
            )
        else:
            report.errors.append("missing required front matter: source or source_chapter")
        return

    if kind == "dialogue":
        participants = meta.get("participants")
        if not isinstance(participants, list) or not [p for p in participants if str(p or "").strip()]:
            report.errors.append("dialogue chapter requires non-empty front matter list: participants")
        scene = str(meta.get("scene") or "").strip()
        if not scene:
            report.errors.append("dialogue chapter requires front matter: scene")
        else:
            report.source_field = "scene"
            report.source = scene
        cstat = str(meta.get("canon_status") or "").strip().lower()
        if cstat and cstat not in VALID_DIALOGUE_CANON_STATUSES:
            report.errors.append(f"invalid dialogue canon_status: {cstat!r}")
        return

    source_field, source = source_from_meta(meta)
    if not source:
        report.errors.append("missing required front matter: source_after or source chapter")
    else:
        report.source_field = source_field
        report.source = source


def format_report(report: QualityReport) -> str:
    label = report.chapter_id or "?"
    lines = [f"quality {report.book_id} {label}"]
    if report.path is not None:
        lines.append(f"  file: {display_relpath(report.path, book_id=report.book_id)}")
    if report.kind:
        lines.append(f"  kind: {report.kind}")
    if report.source:
        field_name = report.source_field or "source"
        lines.append(f"  {field_name}: {report.source}")
    if report.chars is not None:
        length = f"  length: {report.chars} chars / {report.words} words"
        if report.target_min is not None and report.target_max is not None:
            if report.target_min == report.target_max:
                length += f"  (brief {report.target_min})"
            else:
                length += f"  (brief {report.target_min}–{report.target_max})"
        lines.append(length)
    if report.brief_path is not None:
        lines.append(f"  brief: {display_relpath(report.brief_path, book_id=report.book_id)}")
    if report.session_path is not None:
        lines.append(f"  session: {display_relpath(report.session_path, book_id=report.book_id)}")
    for item in report.errors:
        lines.append(f"  error: {item}")
    for item in report.warnings:
        lines.append(f"  warning: {item}")
    lines.append("quality: ok" if report.ok else "quality: FAIL")
    return "\n".join(lines)


def source_from_meta(meta: dict) -> tuple[str | None, str | None]:
    for key in SOURCE_FIELDS:
        raw = meta.get(key)
        if raw is None:
            continue
        value = str(raw).strip()
        if value:
            return key, value
    return None, None


def parse_length_target(text: str) -> tuple[int, int] | None:
    ranged = LENGTH_RANGE_RE.search(text)
    if ranged:
        return int(ranged.group(1)), int(ranged.group(2))
    single = LENGTH_SINGLE_RE.search(text)
    if single:
        n = int(single.group(1))
        return n, n
    return None


def find_brief(book: Path, chapter_id: str | None, kind: str) -> Path | None:
    """Resolve per-chapter brief first, then fall back to default continue/rewrite brief."""
    outline = book / "04_outline"
    if not outline.is_dir():
        return None
    chap = normalize_chapter_id(chapter_id or "")
    if chap:
        briefs_dir = outline / "briefs"
        if briefs_dir.is_dir():
            for exact in (briefs_dir / f"{chap}.md", briefs_dir / f"{chap}_brief.md"):
                if exact.is_file():
                    return exact
            for path in sorted(briefs_dir.glob("*.md")):
                stem = path.stem.lower()
                if stem == chap or stem.startswith(f"{chap}_") or stem.startswith(f"{chap}-"):
                    return path
        for direct in (
            outline / f"{chap}_brief.md",
            outline / f"{kind}_brief_{chap}.md",
            outline / f"brief_{chap}.md",
        ):
            if direct.is_file():
                return direct

    if kind == "rewrite":
        candidates = ["rewrite_brief.md"]
    elif kind == "dialogue":
        candidates = ["dialogue_brief.md"]
    else:
        candidates = ["continue_brief.md", "fanwork_brief.md"]
    for name in candidates:
        fallback = outline / name
        if fallback.is_file():
            return fallback
    return None


def find_session_log(book: Path, chapter_id: str, kind: str | None = None) -> Path | None:
    sess_dir = book / "08_sessions"
    if not sess_dir.is_dir():
        return None
    by_chapter: list[Path] = []
    by_task: list[Path] = []
    chap = normalize_chapter_id(chapter_id or "")
    kind_l = (kind or "").lower()
    chap_rx = re.compile(rf"(?<![a-z0-9]){re.escape(chap)}(?![a-z0-9])", re.I) if chap else None

    for path in sorted(p for p in sess_dir.glob("*.md") if p.name != "TEMPLATE.md"):
        text = path.read_text(encoding="utf-8", errors="replace")
        # Ignore forward-looking `## Next` recommendations so a previous chapter's
        # session mentioning "write c005 next" does not falsely satisfy c005.
        scoped_text = NEXT_SECTION_RE.sub("", text)
        blob = f"{path.name}\n{scoped_text}"
        if chap_rx and chap_rx.search(blob):
            by_chapter.append(path)
            continue
        if _session_mentions_task(path, scoped_text, kind_l):
            claimed = _session_claimed_chapters(scoped_text)
            if chap and claimed and chap not in claimed:
                continue
            by_task.append(path)
    if by_chapter:
        return by_chapter[-1]
    if by_task:
        return by_task[-1]
    return None


def session_missing_headings(text: str) -> list[str]:
    return [name for name, rx in HEADING_RES.items() if not rx.search(text)]


def _iter_chapters(book: Path, book_id: str, volume: str | None = None) -> list[dict]:
    volumes = discover_volumes(book, book_id)
    if volume:
        volumes = [v for v in volumes if str(v.get("id")) == volume]
        if not volumes:
            raise ValueError(f"volume not found: {volume}")
    out: list[dict] = []
    for vol in volumes:
        kind = str(vol.get("kind") or "")
        for path in vol.get("chapters") or []:
            out.append(
                {
                    "id": normalize_chapter_id(path.name),
                    "path": path,
                    "volume_id": vol.get("id"),
                    "volume_kind": kind,
                }
            )
    return out


def _latest_continue_rewrite(entries: list[dict], *, explicit_volume: bool = False) -> dict | None:
    if explicit_volume:
        candidates = list(entries)
    else:
        candidates = [e for e in entries if e["volume_kind"] in DEFAULT_LATEST_KINDS]
        if not candidates:
            candidates = [e for e in entries if e["volume_kind"] in ALLOWED_KINDS]
    if not candidates:
        return None
    candidates.sort(key=lambda e: chapter_sort_key(e["path"].name))
    return candidates[-1]


def _apply_brief(book: Path, report: QualityReport, kind: str) -> None:
    brief = find_brief(book, report.chapter_id, kind)
    if brief is None:
        if kind == "rewrite":
            default_name = "rewrite_brief.md"
        elif kind == "dialogue":
            default_name = "dialogue_brief.md"
        else:
            default_name = "continue_brief.md"
        report.warnings.append(f"missing brief: 04_outline/{default_name}")
        return
    report.brief_path = brief
    target = parse_length_target(brief.read_text(encoding="utf-8", errors="replace"))
    if not target:
        report.warnings.append(f"brief has no length target: {brief.name}")
        return
    report.target_min, report.target_max = target
    if report.chars is None:
        return
    lo, hi = target
    if report.chars < lo or report.chars > hi:
        if lo == hi:
            report.warnings.append(f"char count {report.chars} outside brief target {lo}")
        else:
            report.warnings.append(f"char count {report.chars} outside brief target {lo}–{hi}")


def _apply_session(book: Path, report: QualityReport, kind: str) -> None:
    chapter_id = report.chapter_id or ""
    session = find_session_log(book, chapter_id, kind)
    if session is None:
        task = kind if kind in ALLOWED_KINDS else "continue/rewrite"
        report.warnings.append(f"no session log mentioning {chapter_id or 'chapter'} or task {task}")
        return
    report.session_path = session
    text = session.read_text(encoding="utf-8", errors="replace")
    missing = session_missing_headings(text)
    if missing:
        report.warnings.append(f"session {session.name} missing headings: {', '.join(missing)}")


def _session_claimed_chapters(scoped_text: str) -> set[str]:
    claimed: set[str] = set()
    for match in CHAPTER_LINE_RE.finditer(scoped_text):
        claimed.add(normalize_chapter_id(match.group(1)))
    for sec in ACTIONS_SECTION_RE.finditer(scoped_text):
        for ref in ANY_CHAPTER_REF_RE.finditer(sec.group(1)):
            claimed.add(normalize_chapter_id(ref.group(1)))
    return claimed


def _session_mentions_task(path: Path, text: str, kind: str) -> bool:
    if not kind:
        return False
    explicit_tasks = [
        match.group(1).split("|", 1)[0].strip().lower()
        for match in TASK_LINE_RE.finditer(text)
    ]
    if explicit_tasks:
        return kind in explicit_tasks
    if re.search(rf"\btask:\s*{re.escape(kind)}\b", text, re.I):
        return True
    return kind in path.name.lower()
