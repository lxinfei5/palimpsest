"""Built-in writing presets (original, fanwork, dialogue) and non-destructive application."""

from __future__ import annotations

import argparse
from pathlib import Path

import yaml

from palimpsest.books import load_yaml, require_book, utc_now
from palimpsest.paths import find_root, presets_dir, validate_book_id

ORIGINAL_PRESET = {
    "id": "original",
    "title": "原创长篇（默认）",
    "summary": "标准 00–09 可审计小说工程结构：原作冻结、正典/连续性分离、续写/改写分册与质量门禁。",
    "source_type": "original",
    "tags": ["original", "long-form"],
    "recommended_workflows": [
        "palimpsest new <id> --title \"<书名>\"",
        "palimpsest ingest <id> /path/to/raw.txt",
        "palimpsest extract pack <id> --target characters",
        "palimpsest validate <id> --sync-index && palimpsest check <id>",
    ],
}


def list_presets(root: Path) -> list[dict]:
    """Return metadata for all built-in presets (original + templates/presets/*)."""
    out: list[dict] = [dict(ORIGINAL_PRESET)]
    pdir = presets_dir(root)
    if not pdir.is_dir():
        return out
    for child in sorted(pdir.iterdir()):
        if not child.is_dir():
            continue
        meta_path = child / "preset.yaml"
        if not meta_path.is_file():
            continue
        data = load_yaml(meta_path)
        pid = str(data.get("id") or child.name).strip()
        if pid == "original":
            continue
        out.append(
            {
                "id": pid,
                "title": str(data.get("title") or pid),
                "summary": str(data.get("summary") or ""),
                "source_type": str(data.get("source_type") or ""),
                "tags": list(data.get("tags") or []),
                "recommended_workflows": list(data.get("recommended_workflows") or []),
                "_dir": child,
            }
        )
    return out


def load_preset(root: Path, preset_id: str) -> dict:
    """Return a single preset descriptor or raise ValueError if unknown."""
    want = (preset_id or "").strip().lower()
    for item in list_presets(root):
        if str(item["id"]).lower() == want:
            return item
    available = ", ".join(str(p["id"]) for p in list_presets(root))
    raise ValueError(f"unknown preset: {preset_id!r} (available: {available})")


def parse_preset_args(raw_presets: list[str] | None) -> list[str]:
    """Normalize repeatable or comma-separated --preset values into a deduplicated list."""
    if not raw_presets:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw_presets:
        for part in str(item).split(","):
            pid = part.strip().lower()
            if pid and pid not in seen:
                seen.add(pid)
                out.append(pid)
    return out


def apply_preset(
    root: Path,
    book_path: Path,
    preset_id: str,
    *,
    extends: list[str] | None = None,
    fandom: str | None = None,
    au_premise: str | None = None,
    overwrite: bool = False,
) -> dict:
    """Non-destructively apply a preset onto an existing book sandbox.

    Existing files inside the book are skipped unless overwrite=True.
    `book.yaml` is merged cleanly without dropping user fields.
    """
    preset = load_preset(root, preset_id)
    pid = str(preset["id"])

    meta_path = book_path / "00_meta" / "book.yaml"
    meta = load_yaml(meta_path)
    book_id = str(meta.get("id") or book_path.name)
    book_title = str(meta.get("title") or book_id)

    # Validate upstream canon_refs before writing anything.
    validated_refs: list[str] = []
    for raw_ref in extends or []:
        ref_id = validate_book_id(str(raw_ref).strip())
        if ref_id == book_id:
            raise ValueError(f"canon_refs cannot reference self: {book_id}")
        require_book(root, ref_id)
        if ref_id not in validated_refs:
            validated_refs.append(ref_id)

    created_at = str(meta.get("created_at") or utc_now())
    fanwork_meta = meta.get("fanwork") if isinstance(meta.get("fanwork"), dict) else {}
    effective_fandom = (fandom if fandom is not None else str(fanwork_meta.get("fandom") or "")).strip()
    effective_au = (au_premise if au_premise is not None else str(fanwork_meta.get("au_premise") or "")).strip()

    created_files: list[str] = []
    skipped_files: list[str] = []

    preset_folder = preset.get("_dir")
    if isinstance(preset_folder, Path) and preset_folder.is_dir():
        for src in sorted(preset_folder.rglob("*")):
            if not src.is_file() or src.name == "preset.yaml":
                continue
            rel = src.relative_to(preset_folder)
            dest = book_path / rel
            if dest.exists() and not overwrite:
                skipped_files.append(rel.as_posix())
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            text = src.read_text(encoding="utf-8")
            rendered = (
                text.replace("{{BOOK_ID}}", book_id)
                .replace("{{BOOK_TITLE}}", book_title)
                .replace("{{CREATED_AT}}", created_at)
                .replace("{{FANDOM}}", effective_fandom)
                .replace("{{AU_PREMISE}}", effective_au)
            )
            dest.write_text(rendered, encoding="utf-8")
            created_files.append(rel.as_posix())

    # Update book.yaml metadata cleanly.
    meta_changed = False
    existing_presets = [str(x) for x in (meta.get("presets") or []) if str(x).strip()]
    if pid not in existing_presets:
        existing_presets.append(pid)
        meta["presets"] = existing_presets
        meta_changed = True

    source_type = str(preset.get("source_type") or "").strip()
    if source_type:
        source_block = meta.get("source") if isinstance(meta.get("source"), dict) else {}
        cur_type = str(source_block.get("type") or "").strip()
        if not cur_type or cur_type == "original":
            source_block["type"] = source_type
            meta["source"] = source_block
            meta_changed = True

    if validated_refs:
        cur_refs = [str(x) for x in (meta.get("canon_refs") or []) if str(x).strip()]
        for ref_id in validated_refs:
            if ref_id not in cur_refs:
                cur_refs.append(ref_id)
                meta_changed = True
        meta["canon_refs"] = cur_refs

    if pid == "fanwork" or effective_fandom or effective_au or len(meta.get("canon_refs") or []) > 1:
        fw = dict(fanwork_meta)
        if effective_fandom:
            fw["fandom"] = effective_fandom
        else:
            fw.setdefault("fandom", "")
        if effective_au:
            fw["au_premise"] = effective_au
        else:
            fw.setdefault("au_premise", "")
        fw["crossover"] = len(meta.get("canon_refs") or []) > 1 or bool(fw.get("crossover", False))
        meta["fanwork"] = fw
        meta_changed = True

    if meta_changed:
        meta["updated_at"] = utc_now()
        dumped = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False)
        meta_path.write_text(dumped, encoding="utf-8")

    return {
        "book_id": book_id,
        "preset": pid,
        "created": created_files,
        "skipped": skipped_files,
        "canon_refs": list(meta.get("canon_refs") or []),
        "meta_updated": meta_changed,
    }


def register_cli(subparsers) -> None:
    parser = subparsers.add_parser(
        "preset",
        help="list, inspect, or apply built-in writing presets (original, fanwork, dialogue)",
    )
    sub = parser.add_subparsers(dest="preset_cmd", required=True)

    p_list = sub.add_parser("list", help="list available writing presets")
    p_list.set_defaults(func=cmd_preset_list)

    p_show = sub.add_parser("show", help="show details and files of a preset")
    p_show.add_argument("preset_id", help="preset id (original, fanwork, dialogue)")
    p_show.set_defaults(func=cmd_preset_show)

    p_apply = sub.add_parser("apply", help="non-destructively apply a preset to an existing book")
    p_apply.add_argument("book_id", help="target book sandbox id")
    p_apply.add_argument("preset_id", help="preset id (fanwork, dialogue, original)")
    p_apply.add_argument(
        "--extends",
        action="append",
        default=[],
        help="upstream book-id to borrow read-only canon from (repeatable for crossover)",
    )
    p_apply.add_argument("--fandom", help="source fandom / work name (for fanwork preset)")
    p_apply.add_argument("--au-premise", help="one-line AU divergence premise")
    p_apply.add_argument(
        "--overwrite",
        action="store_true",
        help="overwrite existing preset files if already present (default: skip existing)",
    )
    p_apply.set_defaults(func=cmd_preset_apply)


def cmd_preset_list(args: argparse.Namespace) -> int:
    root = find_root(getattr(args, "root", None))
    presets = list_presets(root)
    width = max(len(str(p["id"])) for p in presets)
    for item in presets:
        print(f"{item['id']:<{width}}  {item['title']}  — {item['summary']}")
    return 0


def cmd_preset_show(args: argparse.Namespace) -> int:
    root = find_root(getattr(args, "root", None))
    preset = load_preset(root, args.preset_id)
    print(f"preset: {preset['id']} ({preset['title']})")
    if preset.get("summary"):
        print(f"summary: {preset['summary']}")
    if preset.get("tags"):
        print(f"tags: {', '.join(str(t) for t in preset['tags'])}")
    pdir = preset.get("_dir")
    if isinstance(pdir, Path) and pdir.is_dir():
        files = sorted(
            p.relative_to(pdir).as_posix()
            for p in pdir.rglob("*")
            if p.is_file() and p.name != "preset.yaml"
        )
        print("files:")
        for rel in files:
            print(f"  - {rel}")
    if preset.get("recommended_workflows"):
        print("workflows:")
        for cmd in preset["recommended_workflows"]:
            print(f"  - {cmd}")
    return 0


def cmd_preset_apply(args: argparse.Namespace) -> int:
    root = find_root(getattr(args, "root", None))
    book_path = require_book(root, args.book_id)
    result = apply_preset(
        root,
        book_path,
        args.preset_id,
        extends=list(getattr(args, "extends", None) or []),
        fandom=getattr(args, "fandom", None),
        au_premise=getattr(args, "au_premise", None),
        overwrite=bool(getattr(args, "overwrite", False)),
    )
    print(f"applied preset '{result['preset']}' to {result['book_id']}")
    for rel in result["created"]:
        print(f"  created: {rel}")
    for rel in result["skipped"]:
        print(f"  skipped (exists): {rel}")
    if result["canon_refs"]:
        print(f"  canon_refs (read-only): {', '.join(result['canon_refs'])}")
    return 0
