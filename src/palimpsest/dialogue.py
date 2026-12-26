"""Auditable character dialogue & scene improv sandbox (`05_manuscript/volumes/dialogue/`)."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

from palimpsest.books import require_book, utc_now
from palimpsest.canon import find_character, load_character_states
from palimpsest.chapters import (
    chapter_heading,
    normalize_chapter_id,
    parse_front_matter,
)
from palimpsest.context import DEFAULT_MAX_CHARS, assemble_context
from palimpsest.paths import find_root
from palimpsest.volumes import list_md_chapters

DIALOGUE_ID_RE = re.compile(r"^d(\d+)$", re.I)
VALID_CANON_STATUSES = frozenset({"draft", "reviewed", "promoted"})


def _slugify_title(text: str) -> str:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", (text or "").strip())
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-_")
    return cleaned[:32]


def _next_dialogue_id(dialogue_dir: Path) -> str:
    highest = 0
    for path in list_md_chapters(dialogue_dir):
        cid = normalize_chapter_id(path.name)
        m = DIALOGUE_ID_RE.match(cid)
        if m:
            highest = max(highest, int(m.group(1)))
    return f"d{highest + 1:03d}"


def ensure_dialogue_volume(book_path: Path, book_id: str) -> Path:
    vol_dir = book_path / "05_manuscript" / "volumes" / "dialogue"
    vol_dir.mkdir(parents=True, exist_ok=True)
    vol_yaml = vol_dir / "volume.yaml"
    if not vol_yaml.is_file():
        payload = {
            "id": "dialogue",
            "title": "角色对话 / 试戏",
            "kind": "dialogue",
            "order": 80,
            "parent_book": book_id,
            "notes": "可审计的角色对戏与采访草稿分册；默认不自动改写 02_canon 与 03_continuity。",
        }
        vol_yaml.write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return vol_dir


def init_dialogue(
    book_path: Path,
    book_id: str,
    *,
    characters: list[str],
    scene: str,
    dialogue_id: str | None = None,
    title: str | None = None,
    location: str | None = None,
    as_of: str | None = None,
    allow_oc: bool = False,
) -> Path:
    """Create an auditable dialogue session file under `05_manuscript/volumes/dialogue/`."""
    scene_text = (scene or "").strip()
    if not scene_text:
        raise ValueError("dialogue scene premise (--scene) is required")

    raw_chars = [c.strip() for c in characters if c and c.strip()]
    if not raw_chars:
        raise ValueError("at least one participant (--characters) is required")

    resolved_ids: list[str] = []
    resolved_cards: list[tuple[str, dict | None]] = []
    for item in raw_chars:
        card = find_character(book_path, item, include_refs=True)
        if card is None:
            if not allow_oc:
                raise ValueError(
                    f"unknown character {item!r} (not in local 02_canon or canon_refs; pass --allow-oc to allow)"
                )
            cid = item
        else:
            cid = str(card.get("id") or item)
        if cid not in resolved_ids:
            resolved_ids.append(cid)
            resolved_cards.append((cid, card))

    vol_dir = ensure_dialogue_volume(book_path, book_id)

    if dialogue_id:
        did = normalize_chapter_id(dialogue_id)
        if not DIALOGUE_ID_RE.match(did):
            if did.startswith("c") and did[1:].isdigit():
                did = f"d{did[1:]}"
            else:
                raise ValueError(f"dialogue id must match dNNN (e.g. d001), got: {dialogue_id!r}")
    else:
        did = _next_dialogue_id(vol_dir)

    for existing in list_md_chapters(vol_dir):
        if normalize_chapter_id(existing.name) == did:
            raise FileExistsError(f"dialogue session already exists: {existing.name}")

    display_title = (title or scene_text[:20]).strip()
    slug = _slugify_title(title or "")
    filename = f"{did}_{slug}.md" if slug else f"{did}.md"
    dest = vol_dir / filename

    if not as_of:
        states_doc, _ = load_character_states(book_path)
        as_of = str(states_doc.get("as_of_chapter") or "").strip() or None

    front_matter: dict[str, object] = {
        "id": did,
        "kind": "dialogue",
        "title": display_title,
        "participants": resolved_ids,
        "scene": scene_text,
    }
    if location and location.strip():
        front_matter["location"] = location.strip()
    if as_of:
        front_matter["as_of_chapter"] = as_of
    front_matter["canon_status"] = "draft"
    front_matter["created_at"] = utc_now()

    fm_yaml = yaml.safe_dump(front_matter, allow_unicode=True, sort_keys=False).strip()

    cue_lines: list[str] = []
    for cid, card in resolved_cards:
        if card is None:
            cue_lines.append(f"- **{cid}**（临时 OC / 未入典）")
            continue
        name = str(card.get("name") or cid)
        src_tag = f" [只读借用: {card['_source_book']}]" if card.get("_source_book") else ""
        pers = card.get("personality") if isinstance(card.get("personality"), dict) else {}
        speech = str(pers.get("speech_style") or "").strip()
        sample_quote = ""
        for sample in card.get("voice_samples") or []:
            if isinstance(sample, dict) and str(sample.get("quote") or "").strip():
                sample_quote = str(sample["quote"]).strip()
                break
        detail_parts = []
        if speech:
            detail_parts.append(f"语气：{speech}")
        if sample_quote:
            detail_parts.append(f"例句：「{sample_quote}」")
        suffix = f" — {'；'.join(detail_parts)}" if detail_parts else ""
        cue_lines.append(f"- **{name}** (`{cid}`){src_tag}{suffix}")

    body_lines = [
        "---",
        fm_yaml,
        "---",
        "",
        f"# {display_title}",
        "",
        f"> **场景前提**：{scene_text}",
        "> **正典状态**：`draft`（试戏草稿不自动改写 `02_canon/` 与 `03_continuity/`；满意内容请用 `palimpsest extract` 抽回。）",
        "",
        "## 出场角色语气提示（来自 L2 正典）",
        *cue_lines,
        "",
        "## Dialogue",
        "",
        "<!-- 在此展开角色对白；建议每轮标明说话人姓名，例如：**角色名**：「……」 -->",
        "",
    ]
    dest.write_text("\n".join(body_lines), encoding="utf-8")
    return dest


def list_dialogues(book_path: Path) -> list[dict]:
    """List all dialogue sessions under `05_manuscript/volumes/dialogue/`."""
    vol_dir = book_path / "05_manuscript" / "volumes" / "dialogue"
    rows: list[dict] = []
    for path in list_md_chapters(vol_dir):
        raw = path.read_text(encoding="utf-8", errors="replace")
        fm = parse_front_matter(raw)
        rows.append(
            {
                "id": str(fm.get("id") or normalize_chapter_id(path.name)),
                "file": path.name,
                "path": path,
                "title": str(fm.get("title") or chapter_heading(path)),
                "participants": list(fm.get("participants") or []),
                "scene": str(fm.get("scene") or ""),
                "canon_status": str(fm.get("canon_status") or "draft"),
            }
        )
    return rows


def find_dialogue_file(book_path: Path, dialogue_id: str) -> Path:
    want = normalize_chapter_id(dialogue_id)
    vol_dir = book_path / "05_manuscript" / "volumes" / "dialogue"
    for path in list_md_chapters(vol_dir):
        if normalize_chapter_id(path.name) == want:
            return path
    raise FileNotFoundError(f"dialogue session not found: {dialogue_id}")


def pack_dialogue(
    book_path: Path,
    book_id: str,
    *,
    dialogue_id: str | None = None,
    characters: list[str] | None = None,
    scene: str | None = None,
    max_chars: int = DEFAULT_MAX_CHARS,
    include_research: bool = False,
) -> tuple[str, list[str]]:
    """Assemble a dialogue-focused context pack from a session id or ad-hoc participants/scene."""
    resolved_chars = list(characters or [])
    resolved_scene = scene
    focus_chapter = None
    focus_volume = None

    if dialogue_id:
        dpath = find_dialogue_file(book_path, dialogue_id)
        fm = parse_front_matter(dpath.read_text(encoding="utf-8", errors="replace"))
        if not resolved_chars:
            resolved_chars = [str(p) for p in (fm.get("participants") or []) if str(p).strip()]
        if not resolved_scene:
            resolved_scene = str(fm.get("scene") or "").strip() or None
        focus_chapter = str(fm.get("id") or normalize_chapter_id(dpath.name))
        focus_volume = "dialogue"

    return assemble_context(
        book_path,
        book_id,
        chapter=focus_chapter,
        volume=focus_volume,
        kind="dialogue",
        max_chars=max_chars,
        include_research=include_research,
        characters=resolved_chars or None,
        scene=resolved_scene,
    )


def register_cli(subparsers) -> None:
    parser = subparsers.add_parser(
        "dialogue",
        help="create, list, and pack auditable character dialogue / scene improv sessions",
    )
    sub = parser.add_subparsers(dest="dialogue_cmd", required=True)

    p_init = sub.add_parser("init", help="scaffold a new dialogue session in 05_manuscript/volumes/dialogue/")
    p_init.add_argument("book_id", help="book sandbox id")
    p_init.add_argument(
        "--characters",
        required=True,
        help="comma-separated character ids/names (resolved across local 02_canon and canon_refs)",
    )
    p_init.add_argument("--scene", required=True, help="one-line scene premise or conflict prompt")
    p_init.add_argument("--id", dest="dialogue_id", help="explicit session id like d001 (default: auto-increment)")
    p_init.add_argument("--title", help="optional display title")
    p_init.add_argument("--location", help="optional canon location id/name")
    p_init.add_argument("--as-of", dest="as_of", help="timeline anchor chapter, e.g. c003")
    p_init.add_argument(
        "--allow-oc",
        action="store_true",
        help="allow participants not yet registered in 02_canon/characters/",
    )
    p_init.set_defaults(func=cmd_dialogue_init)

    p_list = sub.add_parser("list", help="list dialogue sessions in a book")
    p_list.add_argument("book_id", help="book sandbox id")
    p_list.set_defaults(func=cmd_dialogue_list)

    p_pack = sub.add_parser("pack", help="assemble a dialogue-focused context pack")
    p_pack.add_argument("book_id", help="book sandbox id")
    p_pack.add_argument("--id", dest="dialogue_id", help="existing dialogue session id, e.g. d001")
    p_pack.add_argument("--characters", help="comma-separated character ids/names to pin")
    p_pack.add_argument("--scene", help="ad-hoc scene premise")
    p_pack.add_argument("--max-chars", type=int, default=DEFAULT_MAX_CHARS)
    p_pack.add_argument("--include-research", action="store_true")
    p_pack.set_defaults(func=cmd_dialogue_pack)


def cmd_dialogue_init(args: argparse.Namespace) -> int:
    root = find_root(getattr(args, "root", None))
    book_path = require_book(root, args.book_id)
    chars = [c.strip() for c in str(args.characters).split(",") if c.strip()]
    path = init_dialogue(
        book_path,
        args.book_id,
        characters=chars,
        scene=args.scene,
        dialogue_id=getattr(args, "dialogue_id", None),
        title=getattr(args, "title", None),
        location=getattr(args, "location", None),
        as_of=getattr(args, "as_of", None),
        allow_oc=bool(getattr(args, "allow_oc", False)),
    )
    print(f"created {path}")
    print(f"next: palimpsest dialogue pack {args.book_id} --id {normalize_chapter_id(path.name)}")
    return 0


def cmd_dialogue_list(args: argparse.Namespace) -> int:
    root = find_root(getattr(args, "root", None))
    book_path = require_book(root, args.book_id)
    rows = list_dialogues(book_path)
    if not rows:
        print(f"no dialogue sessions in {args.book_id}. try: palimpsest dialogue init {args.book_id} --characters ... --scene ...")
        return 0
    for row in rows:
        who = ", ".join(str(p) for p in row["participants"])
        print(f"{row['id']}  [{row['canon_status']}]  ({who})  {row['title']}  — {row['scene']}")
    return 0


def cmd_dialogue_pack(args: argparse.Namespace) -> int:
    root = find_root(getattr(args, "root", None))
    book_path = require_book(root, args.book_id)
    raw_chars = getattr(args, "characters", None) or ""
    chars = [c.strip() for c in raw_chars.split(",") if c.strip()] if raw_chars else None
    pack, warnings = pack_dialogue(
        book_path,
        args.book_id,
        dialogue_id=getattr(args, "dialogue_id", None),
        characters=chars,
        scene=getattr(args, "scene", None),
        max_chars=int(getattr(args, "max_chars", DEFAULT_MAX_CHARS)),
        include_research=bool(getattr(args, "include_research", False)),
    )
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    sys.stdout.write(pack)
    if pack and not pack.endswith("\n"):
        sys.stdout.write("\n")
    return 0
