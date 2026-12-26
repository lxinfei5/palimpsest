"""Palimpsest command line (stdlib argparse, explicit built-in subcommands)."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from palimpsest import __version__
from palimpsest.books import create_book, iter_books, require_book
from palimpsest.canon import sync_character_index
from palimpsest.check import register_cli as register_check
from palimpsest.context import register_cli as register_context
from palimpsest.dialogue import register_cli as register_dialogue
from palimpsest.export import register_cli as register_export
from palimpsest.extract import register_cli as register_extract
from palimpsest.ingest import register_cli as register_ingest
from palimpsest.paths import find_root
from palimpsest.presets import register_cli as register_preset
from palimpsest.quality import register_cli as register_quality
from palimpsest.research import register_cli as register_research
from palimpsest.validate import validate_book


def _root(args: argparse.Namespace) -> Path:
    return find_root(getattr(args, "root", None))


def _env_read_only() -> bool:
    return os.environ.get("PALIMPSEST_READ_ONLY", "").strip().lower() in {"1", "true", "yes", "on"}


def cmd_new(args: argparse.Namespace) -> int:
    presets = list(getattr(args, "preset", None) or [])
    extends = list(getattr(args, "extends", None) or [])
    fandom = getattr(args, "fandom", None)
    au_premise = getattr(args, "au_premise", None)
    dest = create_book(
        _root(args),
        args.book_id,
        args.title,
        presets=presets or None,
        extends=extends or None,
        fandom=fandom,
        au_premise=au_premise,
    )
    print(f"created {dest}")
    if presets:
        print(f"presets: {', '.join(presets)}")
    if extends:
        print(f"canon_refs (read-only): {', '.join(extends)}")
    if "dialogue" in presets:
        print(f"next: palimpsest dialogue init {args.book_id} --characters <slug1,slug2> --scene \"<场景前提>\"")
    elif "fanwork" in presets or extends or fandom:
        print(f"next: edit {dest / '02_canon' / 'divergence.yaml'} or run `palimpsest extract pack {args.book_id} --target divergence`")
    else:
        print(f"next: palimpsest ingest {args.book_id} /path/to/source.txt")
        print(f"      then run `palimpsest extract pack {args.book_id} --target characters` or ask an agent to parse")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    books = iter_books(_root(args))
    if not books:
        print("no books yet. try: palimpsest new my-book")
        return 0
    width = max(len(b["id"]) for b in books)
    for book in books:
        print(f"{book['id']:<{width}}  {book['title']}  [{book['status']}]")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    root = _root(args)
    targets = [args.book_id] if args.book_id else [b["id"] for b in iter_books(root)]
    if not targets:
        print("no books to validate")
        return 0
    failed = 0
    for book_id in targets:
        path = require_book(root, book_id)
        if getattr(args, "sync_index", False):
            idx_path = sync_character_index(path, book_id=book_id)
            print(f"{book_id}: synced {idx_path.relative_to(path).as_posix()}")
        errors = validate_book(path)
        if errors:
            failed += 1
            print(f"{book_id}: FAIL")
            for err in errors:
                print(f"  - {err}")
        else:
            print(f"{book_id}: ok")
    return 1 if failed else 0


def cmd_path(args: argparse.Namespace) -> int:
    print(require_book(_root(args), args.book_id))
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from palimpsest.reader.server import serve

    read_only = bool(getattr(args, "read_only", False)) or _env_read_only()
    serve(
        _root(args),
        host=args.host,
        port=args.port,
        open_browser=getattr(args, "open_browser", False),
        read_only=read_only,
    )
    return 0


def _add_server_options(parser: argparse.ArgumentParser, *, default_open: bool) -> None:
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--read-only",
        action="store_true",
        help="disable write endpoints (POST /api/books, disk export); also honors PALIMPSEST_READ_ONLY=1",
    )
    if default_open:
        parser.add_argument(
            "--no-open",
            dest="open_browser",
            action="store_false",
            default=True,
            help="do not auto-open browser",
        )
    else:
        parser.add_argument(
            "--open",
            dest="open_browser",
            action="store_true",
            default=False,
            help="open in default browser",
        )
    parser.set_defaults(func=cmd_serve)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="palimpsest",
        description="Palimpsest · 叠简 — agent-native novel workshop",
    )
    parser.add_argument("--root", help="repository root (or PALIMPSEST_ROOT)")
    parser.add_argument("--version", action="version", version=f"palimpsest {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_new = sub.add_parser("new", help="create a book sandbox from the template (with optional presets)")
    p_new.add_argument("book_id", help="lowercase-digits-hyphens, e.g. harbor-bell")
    p_new.add_argument("--title", help="display title")
    p_new.add_argument(
        "--preset",
        action="append",
        default=[],
        help="built-in preset to apply (original, fanwork, dialogue; repeatable or comma-separated)",
    )
    p_new.add_argument(
        "--extends",
        action="append",
        default=[],
        help="read-only upstream book-id to borrow canon from (repeatable for crossover)",
    )
    p_new.add_argument("--fandom", help="source fandom / work name (auto-enables fanwork preset)")
    p_new.add_argument("--au-premise", help="one-line AU divergence premise (auto-enables fanwork preset)")
    p_new.set_defaults(func=cmd_new)

    p_list = sub.add_parser("list", help="list books")
    p_list.set_defaults(func=cmd_list)

    p_val = sub.add_parser("validate", help="check book structure, YAML validity, and canon index sync")
    p_val.add_argument("book_id", nargs="?", help="omit to validate every book")
    p_val.add_argument(
        "--sync-index",
        action="store_true",
        help="regenerate 02_canon/characters/_index.yaml from character cards before validating",
    )
    p_val.set_defaults(func=cmd_validate)

    p_path = sub.add_parser("path", help="print a book's directory")
    p_path.add_argument("book_id")
    p_path.set_defaults(func=cmd_path)

    p_serve = sub.add_parser("serve", help="local web workbench & reader server")
    _add_server_options(p_serve, default_open=False)

    p_gui = sub.add_parser("gui", help="alias of `serve --open` (auto-opens browser)")
    _add_server_options(p_gui, default_open=True)

    register_preset(sub)
    register_ingest(sub)
    register_research(sub)
    register_extract(sub)
    register_dialogue(sub)
    register_quality(sub)
    register_context(sub)
    register_export(sub)
    register_check(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (FileNotFoundError, FileExistsError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
