"""Shared chapter, front-matter, and text-metric helpers."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

CHAPTER_PREFIX_RE = re.compile(r"^([crsd])(\d+)", re.I)
CHAPTER_NUM_RE = re.compile(r"^([crsd])?(\d+)", re.I)
CHAPTER_TITLE_RE = re.compile(r"^(?:c|r|s|d)\d+[_-](.+)$", re.I)
WORD_RE = re.compile(r"[A-Za-z0-9]+|[\u4e00-\u9fff]")


def parse_front_matter_strict(text: str) -> tuple[dict, str | None]:
    """Parse leading YAML front matter, returning (data, error_message)."""
    if not text.startswith("---"):
        return {}, None
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, None
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}, "unterminated YAML front matter"
    raw_yaml = "\n".join(lines[1:end_idx])
    try:
        data = yaml.safe_load(raw_yaml)
    except yaml.YAMLError as exc:
        return {}, f"invalid YAML front matter: {exc}"
    if data is None:
        return {}, None
    if not isinstance(data, dict):
        return {}, "YAML front matter must be a mapping"
    return data, None


def parse_front_matter(text: str) -> dict:
    """Parse leading YAML front matter, returning {} on absence or error."""
    data, _err = parse_front_matter_strict(text)
    return data


def strip_front_matter(text: str) -> str:
    """Remove leading YAML front matter block if present."""
    if not text.startswith("---"):
        return text
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return text
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            return "".join(lines[idx + 1 :]).lstrip("\r\n")
    return text


def normalize_chapter_id(raw: str) -> str:
    """Normalize chapter identifiers (e.g. 'c4', 'c004_title.md', '4') to 'c004'."""
    text = (raw or "").strip()
    if not text:
        return ""
    if text.lower().endswith(".md"):
        text = Path(text).stem
    match = CHAPTER_NUM_RE.match(text)
    if not match or not match.group(2):
        return text.lower()
    letter = (match.group(1) or "c").lower()
    return f"{letter}{int(match.group(2)):03d}"


def chapter_sort_key(name: str) -> tuple[int, str]:
    """Sort chapters numerically by prefix (c/r/s + digits), falling back to stem."""
    stem = Path(name).stem
    match = CHAPTER_PREFIX_RE.match(stem)
    num = int(match.group(2)) if match else 9999
    return (num, stem)


def parse_title_from_name(name: str) -> str:
    """Extract fallback chapter title from filename like c001_Title.md or r002-Title.md."""
    stem = Path(name).stem
    match = CHAPTER_TITLE_RE.match(stem)
    if match:
        return match.group(1)
    return stem


def chapter_heading(path: Path) -> str:
    """Return the first H1 heading in a chapter markdown file, or filename fallback."""
    text = path.read_text(encoding="utf-8", errors="replace")
    body = strip_front_matter(text)
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip()
    return parse_title_from_name(path.name)


def count_chars_words(text: str) -> tuple[int, int]:
    """Count non-whitespace characters and CJK/alphanumeric words in chapter body."""
    body = strip_front_matter(text)
    chars = sum(1 for ch in body if not ch.isspace())
    words = len(WORD_RE.findall(body))
    return chars, words


def display_relpath(path: Path, book_path: Path | None = None, book_id: str | None = None) -> str:
    """Render a clean POSIX path relative to a book root."""
    if book_path is not None:
        try:
            return path.resolve().relative_to(book_path.resolve()).as_posix()
        except ValueError:
            pass
    if book_id and book_id in path.parts:
        idx = path.parts.index(book_id)
        return "/".join(path.parts[idx + 1 :])
    return path.as_posix()
