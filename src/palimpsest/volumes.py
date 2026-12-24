"""Discover manuscript volumes and chapters (including versioned original snapshots)."""

from __future__ import annotations

import re
from pathlib import Path

from palimpsest.books import load_yaml
from palimpsest.chapters import (
    chapter_heading,
    chapter_sort_key,
    parse_title_from_name,
    strip_front_matter,
)
from palimpsest.paths import KIND_LABEL

VERSION_DIR_RE = re.compile(r"^v(\d+)(?:[_-].*)?$", re.I)

__all__ = [
    "chapter_heading",
    "chapter_sort_key",
    "discover_volumes",
    "list_md_chapters",
    "parse_title_from_name",
    "resolve_volume",
    "strip_front_matter",
]


def list_md_chapters(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    seen: set[Path] = set()
    out: list[Path] = []
    for path in directory.glob("*.md"):
        low = path.name.lower()
        if low in {"readme.md"} or low.startswith("readme"):
            continue
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        out.append(path)
    out.sort(key=lambda p: chapter_sort_key(p.name))
    return out


def _volume_meta(vol_dir: Path, defaults: dict) -> dict:
    meta = dict(defaults)
    yml = vol_dir / "volume.yaml"
    if yml.is_file():
        loaded = load_yaml(yml)
        meta.update({k: v for k, v in loaded.items() if v is not None})
    return meta


def _discover_original_versions(original_dir: Path, book_id: str) -> list[dict]:
    """Discover flat original/ chapters plus any original/vNNN_*/ versioned directories."""
    volumes: list[dict] = []
    root_chapters = list_md_chapters(original_dir)
    if root_chapters or (original_dir / "volume.yaml").is_file():
        meta = _volume_meta(
            original_dir,
            {
                "id": "original",
                "title": "原作",
                "kind": "original",
                "order": 0,
                "parent_book": book_id,
            },
        )
        volumes.append(
            {
                **meta,
                "dir": original_dir,
                "chapters": root_chapters,
            }
        )

    version_dirs = sorted(
        (
            child
            for child in original_dir.iterdir()
            if child.is_dir() and VERSION_DIR_RE.match(child.name)
        ),
        key=lambda p: (int(VERSION_DIR_RE.match(p.name).group(1)), p.name),  # type: ignore[union-attr]
    )
    for idx, child in enumerate(version_dirs, start=1):
        chapters = list_md_chapters(child)
        if not chapters and not (child / "volume.yaml").is_file():
            continue
        meta = _volume_meta(
            child,
            {
                "id": child.name,
                "title": f"原作 ({child.name})",
                "kind": "original",
                "order": idx,
                "parent_book": book_id,
            },
        )
        volumes.append(
            {
                **meta,
                "dir": child,
                "chapters": chapters,
            }
        )
    return volumes


def discover_volumes(book_path: Path, book_id: str) -> list[dict]:
    ms = book_path / "05_manuscript"
    volumes: list[dict] = []

    original = ms / "original"
    if original.is_dir():
        volumes.extend(_discover_original_versions(original, book_id))

    vol_root = ms / "volumes"
    if vol_root.is_dir():
        for child in sorted(vol_root.iterdir()):
            if not child.is_dir():
                continue
            chapters = list_md_chapters(child)
            meta = _volume_meta(
                child,
                {
                    "id": child.name,
                    "title": child.name,
                    "kind": "side",
                    "order": 100,
                    "parent_book": book_id,
                },
            )
            kind = str(meta.get("kind") or "side")
            volumes.append(
                {
                    **meta,
                    "dir": child,
                    "chapters": chapters,
                    "kind": kind,
                    "kind_label": KIND_LABEL.get(kind, kind),
                }
            )

    for legacy_kind in ("continue", "rewrite"):
        legacy = ms / legacy_kind
        if not legacy.is_dir():
            continue
        chapters = list_md_chapters(legacy)
        if not chapters:
            continue
        already = any(v.get("id") == legacy_kind and v.get("dir") != legacy for v in volumes)
        if already:
            continue
        volumes.append(
            {
                "id": legacy_kind,
                "title": KIND_LABEL.get(legacy_kind, legacy_kind),
                "kind": legacy_kind,
                "order": 50 if legacy_kind == "continue" else 60,
                "parent_book": book_id,
                "dir": legacy,
                "chapters": chapters,
                "legacy": True,
            }
        )

    for vol in volumes:
        vol.setdefault("kind_label", KIND_LABEL.get(str(vol.get("kind")), str(vol.get("kind"))))
        vol["chapter_count"] = len(vol.get("chapters") or [])

    def _order(vol: dict) -> int:
        raw = vol.get("order")
        return int(raw) if raw is not None else 100

    volumes.sort(key=lambda v: (_order(v), str(v.get("id"))))
    return volumes


def resolve_volume(book_path: Path, book_id: str, volume_id: str | None) -> dict | None:
    want = volume_id or "original"
    vols = discover_volumes(book_path, book_id)
    for vol in vols:
        if vol.get("id") == want:
            return vol
    if want == "original":
        originals = [v for v in vols if v.get("kind") == "original"]
        if originals:
            return originals[0]
    return None
