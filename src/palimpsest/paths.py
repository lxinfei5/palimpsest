"""Repository and book path helpers."""

from __future__ import annotations

import os
import re
from pathlib import Path

BOOK_ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

KIND_LABEL = {
    "original": "原作",
    "continue": "续写",
    "side": "番外",
    "rewrite": "改写",
    "dialogue": "对话",
}


def find_root(explicit: str | Path | None = None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if not (root / "templates" / "book").is_dir():
            raise FileNotFoundError(f"not a Palimpsest root (missing templates/book): {root}")
        return root
    env = os.environ.get("PALIMPSEST_ROOT")
    if env:
        return find_root(env)
    here = Path.cwd().resolve()
    for candidate in [here, *here.parents]:
        if (candidate / "templates" / "book").is_dir() and (candidate / "schemas").is_dir():
            return candidate
    pkg_repo = Path(__file__).resolve().parents[2]
    if (pkg_repo / "templates" / "book").is_dir():
        return pkg_repo
    raise FileNotFoundError(
        "cannot find Palimpsest root. Run inside the repo, or pass --root, or set PALIMPSEST_ROOT."
    )


def books_dir(root: Path) -> Path:
    return root / "books"


def book_dir(root: Path, book_id: str) -> Path:
    return books_dir(root) / book_id


def template_dir(root: Path) -> Path:
    return root / "templates" / "book"


def presets_dir(root: Path) -> Path:
    local = root / "templates" / "presets"
    if local.is_dir():
        return local
    pkg_presets = Path(__file__).resolve().parents[2] / "templates" / "presets"
    if pkg_presets.is_dir():
        return pkg_presets
    return local


def validate_book_id(book_id: str) -> str:
    if not BOOK_ID_RE.match(book_id):
        raise ValueError("book-id must be lowercase letters, digits, and hyphens (e.g. harbor-bell)")
    return book_id
