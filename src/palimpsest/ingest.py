"""Deterministic local source ingestion (AGENTS.md §0 Rule 6 & §5.1)."""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import yaml

from palimpsest.books import load_yaml, require_book, utc_now
from palimpsest.paths import find_root
from palimpsest.volumes import VERSION_DIR_RE, list_md_chapters

ALLOWED_SUFFIXES = frozenset({".txt", ".md"})
ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "big5")

_RE_MD_H1 = re.compile(r"^#{1,2}\s+(.+?)\s*$")
_RE_CN_CHAPTER = re.compile(
    r"^第[零一二三四五六七八九十百千万两〇0-9]+[章节回卷集部篇](?:[\s\u3000:：·、\-]+.*)?$"
)
_RE_CN_NUM_HEADING = re.compile(r"^[一二三四五六七八九十百千]+[\s\u3000、.．:：]+(\S.*)$")
_RE_EN_CHAPTER = re.compile(r"^(?:Chapter|CHAPTER|Part|PART)\s+\d+(?:[\s:.\-]+.*)?$")
_RE_NUM_HEADING = re.compile(r"^\d{1,4}[\s\u3000、.．:：]+(\S.*)$")
_RE_TITLE_PREFIX = re.compile(
    r"^(?:第[零一二三四五六七八九十百千万两〇0-9]+[章节回卷集部篇]|"
    r"[一二三四五六七八九十百千]+|"
    r"(?:Chapter|CHAPTER|Part|PART)\s+\d+|"
    r"\d{1,4})[\s\u3000、.．:：·\-]+"
)
_SENTENCE_END = ("。", "！", "？", "；", "……", "”", "」")


@dataclass
class IngestResult:
    book_id: str
    raw_path: Path
    sha256: str
    chapters_count: int
    normalized_full: Path
    normalized_chapters: list[Path] = field(default_factory=list)
    original_dir: Path | None = None
    original_written: bool = False
    original_note: str = ""
    dry_run: bool = False


def register_cli(subparsers) -> None:
    p = subparsers.add_parser(
        "ingest",
        help="deterministically normalize a local txt/md source into 01_sources and 05_manuscript/original",
    )
    p.add_argument("book_id", help="book sandbox id, e.g. my-book")
    p.add_argument(
        "source_file",
        nargs="?",
        help="local .txt/.md path (omit to ingest the sole file already in 01_sources/raw/)",
    )
    p.add_argument(
        "--new-version",
        action="store_true",
        help="if 05_manuscript/original already has chapters, write a new versioned original/vNNN_YYYYMMDD/ without overwriting",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="preview chapter splitting without modifying files",
    )
    p.set_defaults(func=cmd_ingest)


def cmd_ingest(args: argparse.Namespace) -> int:
    root = find_root(getattr(args, "root", None))
    book_path = require_book(root, args.book_id)
    source = Path(args.source_file) if getattr(args, "source_file", None) else None
    result = ingest_source(
        book_path,
        args.book_id,
        source_file=source,
        new_version=bool(getattr(args, "new_version", False)),
        dry_run=bool(getattr(args, "dry_run", False)),
    )
    prefix = "[dry-run] " if result.dry_run else ""
    print(f"{prefix}ingest {result.book_id}")
    print(f"  raw: {result.raw_path.name} (sha256:{result.sha256[:12]})")
    print(f"  chapters: {result.chapters_count}")
    print(f"  original: {result.original_note}")
    return 0


def decode_source_bytes(data: bytes) -> str:
    for enc in ENCODINGS:
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("unable to decode source file as UTF-8 / GB18030 / Big5 text")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.split("\n")]
    return "\n".join(lines).strip("\n") + "\n"


def _is_chapter_heading(line: str) -> tuple[bool, str]:
    stripped = line.strip()
    if not stripped or len(stripped) > 64:
        return False, ""
    md = _RE_MD_H1.match(stripped)
    if md:
        return True, md.group(1).strip()
    if stripped.endswith(_SENTENCE_END):
        return False, ""
    if _RE_CN_CHAPTER.match(stripped):
        return True, stripped
    if _RE_EN_CHAPTER.match(stripped):
        return True, stripped
    if len(stripped) <= 36 and "。" not in stripped:
        if _RE_CN_NUM_HEADING.match(stripped) or _RE_NUM_HEADING.match(stripped):
            return True, stripped
    return False, ""


def _clean_short_title(heading: str) -> str:
    cleaned = _RE_TITLE_PREFIX.sub("", heading).strip()
    return cleaned or heading


def split_chapters(text: str, default_title: str = "正文") -> tuple[str, list[tuple[str, str, str]]]:
    """Split normalized text into (preamble, [(heading, short_title, body), ...])."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    preamble_lines: list[str] = []
    chapters: list[tuple[str, list[str]]] = []

    for line in lines:
        is_heading, heading = _is_chapter_heading(line)
        if is_heading:
            chapters.append((heading, []))
        elif chapters:
            chapters[-1][1].append(line)
        else:
            preamble_lines.append(line)

    preamble = "\n".join(preamble_lines).strip()
    if not chapters:
        body = text.strip()
        if not body:
            raise ValueError("source file contains no readable text")
        return "", [(default_title, default_title, body)]

    out: list[tuple[str, str, str]] = []
    # If preamble is long narrative prose (e.g. a real prologue), keep it as first chapter.
    if len(preamble) > 200:
        out.append(("序", "序", preamble))
        preamble = ""
    for heading, body_lines in chapters:
        body = "\n".join(body_lines).strip()
        out.append((heading, _clean_short_title(heading), body))
    return preamble, out


def _resolve_raw_source(book_path: Path, source_file: Path | None, *, dry_run: bool) -> tuple[Path, bytes]:
    raw_dir = book_path / "01_sources" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    if source_file is not None:
        src = source_file.expanduser().resolve()
        if not src.is_file():
            raise FileNotFoundError(f"source file not found: {src}")
        if src.suffix.lower() not in ALLOWED_SUFFIXES:
            raise ValueError(f"unsupported source format {src.suffix!r}; only .txt and .md are supported")
        data = src.read_bytes()
        dest = raw_dir / src.name
        if dest.resolve() != src:
            if dest.is_file():
                if dest.read_bytes() != data:
                    raise FileExistsError(
                        f"raw file already exists with different content (01_sources/raw is immutable): {dest.name}"
                    )
            elif not dry_run:
                shutil.copy2(src, dest)
        return dest, data

    candidates = sorted(
        p
        for p in raw_dir.iterdir()
        if p.is_file()
        and p.suffix.lower() in ALLOWED_SUFFIXES
        and p.name.upper() != "SOURCE.TXT"
        and not p.name.lower().startswith("readme")
    )
    if not candidates:
        raise FileNotFoundError(f"no .txt/.md source files found under {raw_dir}")
    if len(candidates) > 1:
        names = ", ".join(p.name for p in candidates)
        raise ValueError(f"multiple raw files found ({names}); pass source_file explicitly")
    chosen = candidates[0]
    return chosen, chosen.read_bytes()


def _update_source_manifest(raw_dir: Path, filename: str, sha256: str, chars: int) -> None:
    manifest = raw_dir / "SOURCE.txt"
    existing = manifest.read_text(encoding="utf-8", errors="replace") if manifest.is_file() else ""
    marker = f"sha256: {sha256}"
    if marker in existing:
        return
    block = (
        f"file: {filename}\n"
        f"sha256: {sha256}\n"
        f"chars: {chars}\n"
        f"ingested_at: {utc_now()}\n"
    )
    sep = "\n" if existing and not existing.endswith("\n\n") else ""
    manifest.write_text(existing + sep + block, encoding="utf-8")


def _next_original_version_dir(original_dir: Path) -> tuple[Path, int]:
    max_v = 1
    if original_dir.is_dir():
        for child in original_dir.iterdir():
            if child.is_dir():
                m = VERSION_DIR_RE.match(child.name)
                if m:
                    max_v = max(max_v, int(m.group(1)))
    next_v = max_v + 1
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    candidate = original_dir / f"v{next_v:03d}_{stamp}"
    while candidate.exists():
        next_v += 1
        candidate = original_dir / f"v{next_v:03d}_{stamp}"
    return candidate, next_v


def _has_existing_original(original_dir: Path) -> bool:
    if not original_dir.is_dir():
        return False
    if list_md_chapters(original_dir):
        return True
    for child in original_dir.iterdir():
        if child.is_dir() and VERSION_DIR_RE.match(child.name) and list_md_chapters(child):
            return True
    return False


def _render_original_chapter(chap_id: str, heading: str, short_title: str, body: str) -> str:
    safe_title = short_title.replace('"', '\\"')
    fm = (
        "---\n"
        f"id: {chap_id}\n"
        f'title: "{safe_title}"\n'
        "kind: original\n"
        "---\n\n"
    )
    return f"{fm}# {heading}\n\n{body}\n" if body else f"{fm}# {heading}\n"


def _update_book_meta(book_path: Path, raw_rel: str, chapter_count: int) -> None:
    meta_path = book_path / "00_meta" / "book.yaml"
    meta = load_yaml(meta_path)
    if not meta:
        return
    source = meta.setdefault("source", {})
    if isinstance(source, dict):
        files = list(source.get("files") or [])
        if raw_rel not in files:
            files.append(raw_rel)
        source["files"] = files
    progress = meta.setdefault("progress", {})
    if isinstance(progress, dict):
        progress["original_chapters"] = chapter_count
    if meta.get("status") == "planned":
        meta["status"] = "ingesting"
    meta["updated_at"] = utc_now()
    meta_path.write_text(
        yaml.safe_dump(meta, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


def ingest_source(
    book_path: Path,
    book_id: str,
    *,
    source_file: Path | None = None,
    new_version: bool = False,
    dry_run: bool = False,
) -> IngestResult:
    """Deterministically normalize local raw text and safely initialize original manuscript."""
    raw_path, raw_bytes = _resolve_raw_source(book_path, source_file, dry_run=dry_run)
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    normalized_text = decode_source_bytes(raw_bytes)
    meta = load_yaml(book_path / "00_meta" / "book.yaml")
    default_title = str(meta.get("title") or book_id)
    preamble, chapters = split_chapters(normalized_text, default_title=default_title)

    norm_dir = book_path / "01_sources" / "normalized"
    norm_chaps_dir = norm_dir / "chapters"
    norm_full = norm_dir / "full.md"
    original_dir = book_path / "05_manuscript" / "original"

    result = IngestResult(
        book_id=book_id,
        raw_path=raw_path,
        sha256=sha256,
        chapters_count=len(chapters),
        normalized_full=norm_full,
        dry_run=dry_run,
    )

    existing_original = _has_existing_original(original_dir)
    if existing_original and not new_version:
        result.original_dir = original_dir
        result.original_written = False
        result.original_note = "preserved (05_manuscript/original already has chapters; pass --new-version to write vNNN)"
    elif existing_original and new_version:
        ver_dir, ver_num = _next_original_version_dir(original_dir)
        result.original_dir = ver_dir
        result.original_written = True
        result.original_note = f"new version {ver_dir.name} (v{ver_num:03d})"
    else:
        result.original_dir = original_dir
        result.original_written = True
        result.original_note = f"initialized {len(chapters)} chapter(s) in 05_manuscript/original"

    if dry_run:
        return result

    _update_source_manifest(raw_path.parent, raw_path.name, sha256, len(normalized_text))

    norm_chaps_dir.mkdir(parents=True, exist_ok=True)
    full_blocks: list[str] = []
    if preamble:
        full_blocks.append(preamble)

    for old in norm_chaps_dir.glob("c*.md"):
        old.unlink()

    for idx, (heading, _short_title, body) in enumerate(chapters, start=1):
        chap_id = f"c{idx:03d}"
        chap_md = f"# {heading}\n\n{body}\n" if body else f"# {heading}\n"
        cpath = norm_chaps_dir / f"{chap_id}.md"
        cpath.write_text(chap_md, encoding="utf-8")
        result.normalized_chapters.append(cpath)
        full_blocks.append(chap_md.rstrip())

    norm_full.write_text("\n\n".join(full_blocks).rstrip() + "\n", encoding="utf-8")

    if result.original_written and result.original_dir is not None:
        target_dir = result.original_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        if target_dir != original_dir:
            ver_match = VERSION_DIR_RE.match(target_dir.name)
            order_num = int(ver_match.group(1)) if ver_match else 2
            vol_meta = {
                "id": target_dir.name,
                "title": f"原作 ({target_dir.name})",
                "kind": "original",
                "order": order_num,
                "parent_book": book_id,
                "notes": f"ingested from {raw_path.name} ({sha256[:12]})",
            }
            (target_dir / "volume.yaml").write_text(
                yaml.safe_dump(vol_meta, allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )
        for idx, (heading, short_title, body) in enumerate(chapters, start=1):
            chap_id = f"c{idx:03d}"
            (target_dir / f"{chap_id}.md").write_text(
                _render_original_chapter(chap_id, heading, short_title, body),
                encoding="utf-8",
            )

    _update_book_meta(book_path, f"01_sources/raw/{raw_path.name}", len(chapters))
    return result
