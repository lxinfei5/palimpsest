"""Compile L2 canon into SillyTavern World Info and a chara_card_v2 writer card."""

from __future__ import annotations

import json
import re
from pathlib import Path

from palimpsest.books import load_yaml
from palimpsest.canon import (
    find_character,
    load_character_states,
    load_divergence,
    load_effective_characters,
    load_effective_lore,
    load_effective_timeline,
    load_open_threads,
)


def build_st_payloads(book_path: Path, book_id: str) -> tuple[dict, dict]:
    """Build SillyTavern (lore_payload, writer_payload) in memory without disk writes."""
    meta = load_yaml(book_path / "00_meta" / "book.yaml")
    system_prompt = _load_system_prompt(book_path)
    characters = load_effective_characters(book_path, include_refs=True)
    world = _load_world(book_path)
    divergence = load_divergence(book_path)

    entries: dict[str, dict] = {}
    uid = 0

    if system_prompt:
        entries[str(uid)] = _wi_entry(
            uid,
            keys=["style", "文风", str(meta.get("title") or book_id), "system"],
            comment="style",
            content=system_prompt,
            constant=True,
            selective=False,
            order=0,
        )
        uid += 1

    div_text = _summarize_divergence(divergence)
    if div_text:
        entries[str(uid)] = _wi_entry(
            uid,
            keys=_keys("AU", "divergence", "分叉", divergence.get("fandom")),
            comment="divergence",
            content=div_text,
            constant=True,
            selective=False,
            order=5,
        )
        uid += 1

    s_order = 100
    other_order = 50
    for card in characters:
        tier = str(card.get("tier") or "C").upper()
        if tier == "S":
            constant, selective, order = True, False, s_order
            s_order += 1
        else:
            constant, selective, order = False, True, other_order
            other_order += 1
        keys = _keys(card.get("name"), card.get("id"), card.get("aliases"))
        entries[str(uid)] = _wi_entry(
            uid,
            keys=keys,
            comment=str(card.get("id") or card.get("name") or uid),
            content=_summarize_character(card),
            constant=constant,
            selective=selective,
            order=order,
        )
        uid += 1

    lore_order = 40
    for card in world:
        keys = _keys(card.get("name"), card.get("id"), card.get("aliases"))
        entries[str(uid)] = _wi_entry(
            uid,
            keys=keys,
            comment=str(card.get("id") or card.get("name") or uid),
            content=_summarize_lore(card),
            constant=False,
            selective=True,
            order=lore_order,
        )
        lore_order += 1
        uid += 1

    entries.update(_continuity_entries(book_path, uid))
    lore_payload = {"entries": entries}
    writer_payload = _writer_card(book_id, meta, characters, system_prompt)
    return lore_payload, writer_payload


def export_st(
    book_path: Path,
    book_id: str,
    *,
    characters: list[str] | None = None,
    all_characters: bool = False,
) -> list[Path]:
    """Write `07_export/st/<book-id>-lore.json`, `<book-id>-writer.json`, and optional character cards."""
    lore_payload, writer_payload = build_st_payloads(book_path, book_id)
    out_dir = book_path / "07_export" / "st"
    lore_path = out_dir / f"{book_id}-lore.json"
    writer_path = out_dir / f"{book_id}-writer.json"
    _write_json(lore_path, lore_payload)
    _write_json(writer_path, writer_payload)
    written: list[Path] = [lore_path, writer_path]

    target_slugs: list[str] = []
    if all_characters:
        for card in load_effective_characters(book_path, include_refs=True):
            tier = str(card.get("tier") or "C").upper()
            if tier in {"S", "A", "B"}:
                cid = str(card.get("id") or "").strip()
                if cid and cid not in target_slugs:
                    target_slugs.append(cid)
    for ident in characters or []:
        card = find_character(book_path, ident, include_refs=True)
        if card is None:
            raise ValueError(f"character not found for ST export: {ident}")
        cid = str(card.get("id") or ident).strip()
        if cid and cid not in target_slugs:
            target_slugs.append(cid)

    for slug in target_slugs:
        filename, payload = build_st_character_card(book_path, book_id, slug)
        cpath = out_dir / filename
        _write_json(cpath, payload)
        written.append(cpath)

    return written


def build_st_character_card(book_path: Path, book_id: str, character_id: str) -> tuple[str, dict]:
    """Build a single-character roleplay `chara_card_v2` payload strictly from L2 canon & states."""
    card = find_character(book_path, character_id, include_refs=True)
    if card is None:
        raise ValueError(f"character not found: {character_id}")

    meta = load_yaml(book_path / "00_meta" / "book.yaml")
    title = str(meta.get("title") or book_id)
    synopsis = str(meta.get("synopsis") or "").strip()
    divergence = load_divergence(book_path)
    states_doc, _ = load_character_states(book_path)

    cid = str(card.get("id") or character_id).strip()
    name = str(card.get("name") or cid).strip()

    state_row = next(
        (
            st
            for st in (states_doc.get("states") or [])
            if isinstance(st, dict) and str(st.get("id") or "").strip().lower() == cid.lower()
        ),
        None,
    )

    desc_lines = [_summarize_character(card)]
    if card.get("backstory"):
        desc_lines.append(f"过往：{card['backstory']}")
    abilities = _join(card.get("abilities"))
    if abilities:
        desc_lines.append(f"能力：{abilities}")
    description = "\n".join(line for line in desc_lines if line)

    personality = _personality_text(card.get("personality"))

    scenario_bits: list[str] = []
    if synopsis:
        scenario_bits.append(f"作品《{title}》：{synopsis}")
    au_premise = str(divergence.get("au_premise") or "").strip()
    if au_premise:
        scenario_bits.append(f"AU 分叉前提：{au_premise}")
    if state_row:
        st_parts = []
        if state_row.get("location"):
            st_parts.append(f"当前位置：{state_row['location']}")
        if state_row.get("emotional"):
            st_parts.append(f"情绪：{state_row['emotional']}")
        know = _join(state_row.get("knowledge"))
        if know:
            st_parts.append(f"已知：{know}")
        inv = _join(state_row.get("inventory"))
        if inv:
            st_parts.append(f"随身：{inv}")
        if st_parts:
            as_of = states_doc.get("as_of_chapter") or "?"
            scenario_bits.append(f"当前状态（as_of {as_of}）：" + "；".join(st_parts))
    scenario = "\n".join(scenario_bits)

    samples: list[str] = []
    for sample in card.get("voice_samples") or []:
        if isinstance(sample, dict):
            q = str(sample.get("quote") or "").strip()
            if q:
                samples.append(q)

    loc_note = str(state_row.get("location") or "").strip() if state_row else ""
    if samples:
        prefix = f"（{loc_note}）" if loc_note else ""
        first_mes = f"{prefix}「{samples[0]}」"
    else:
        first_mes = f"（{name}在{loc_note or '原地'}抬眼看过来。）"

    mes_example = (
        "<START>\n" + "\n".join(f"{{{{char}}}}: {q}" for q in samples)
        if samples
        else ""
    )

    pers_dict = card.get("personality") if isinstance(card.get("personality"), dict) else {}
    speech = str(pers_dict.get("speech_style") or "").strip()
    taboo = _join(pers_dict.get("taboo"))
    guard_lines = [
        f"你正在扮演《{title}》中的角色「{name}」。只依据世界书、角色卡与当前状态行动，禁止全知剧透与 OOC 设定科普。",
    ]
    if speech:
        guard_lines.append(f"说话风格：{speech}")
    if taboo:
        guard_lines.append(f"角色禁忌：{taboo}")
    div_summary = _summarize_divergence(divergence)
    if div_summary:
        guard_lines.append("本作品遵循以下 AU 分叉设定：\n" + div_summary)
    post_history = "\n".join(guard_lines)

    tags = _keys(card.get("tags"), meta.get("tags"), meta.get("genre"), ["roleplay", "palimpsest"])

    payload = {
        "spec": "chara_card_v2",
        "spec_version": "2.0",
        "data": {
            "name": name,
            "description": description,
            "personality": personality,
            "scenario": scenario,
            "first_mes": first_mes,
            "mes_example": mes_example,
            "post_history_instructions": post_history,
            "tags": tags,
            "creator": "Palimpsest",
            "extensions": {
                "world": f"{book_id}-lore",
                "palimpsest_book": book_id,
                "palimpsest_character": cid,
            },
        },
    }
    return f"{book_id}-char-{cid}.json", payload


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _load_system_prompt(book_path: Path) -> str:
    path = book_path / "06_prompts" / "system.md"
    if not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8")
    return re.sub(r"^# [^\n]*\n+", "", text).strip()


def _load_world(book_path: Path) -> list[dict]:
    cards: list[dict] = []
    for cat_cards in load_effective_lore(book_path, include_refs=True).values():
        cards.extend(cat_cards)
    for ev in load_effective_timeline(book_path, include_refs=True):
        cards.append(
            {
                "id": ev.get("id") or "",
                "name": ev.get("id") or "event",
                "aliases": [ev.get("when")] if ev.get("when") else [],
                "kind": "event",
                "summary": ev.get("summary") or "",
                "details": ev.get("when") or "",
            }
        )
    return cards


def _summarize_divergence(div: dict) -> str:
    if not isinstance(div, dict) or not div:
        return ""
    lines: list[str] = []
    if div.get("fandom"):
        lines.append(f"原作：{div['fandom']}")
    if div.get("base_timeline_point"):
        lines.append(f"分叉点：{div['base_timeline_point']}")
    if div.get("au_premise"):
        lines.append(f"AU 前提：{div['au_premise']}")
    for ov in div.get("overrides") or []:
        if not isinstance(ov, dict):
            continue
        target = str(ov.get("target") or "").strip()
        divergent = str(ov.get("divergent") or "").strip()
        canonical = str(ov.get("canonical") or "").strip()
        if target and divergent:
            line = f"- [{target}] {divergent}"
            if canonical:
                line += f"（原作：{canonical}）"
            lines.append(line)
    preserved = _join(div.get("preserved_rules"))
    if preserved:
        lines.append(f"必须保留的原作底线：{preserved}")
    return "\n".join(lines).strip()


def _continuity_entries(book_path: Path, start_uid: int) -> dict[str, dict]:
    out: dict[str, dict] = {}
    uid = start_uid

    states_doc, _spath = load_character_states(book_path)
    states = [s for s in (states_doc.get("states") or []) if isinstance(s, dict)]
    if states:
        lines = [f"角色状态 as_of {states_doc.get('as_of_chapter') or '?'}"]
        keys = ["character_states", "状态"]
        for st in states:
            cid = st.get("id") or ""
            loc = st.get("location") or ""
            emo = st.get("emotional") or ""
            know = _join(st.get("knowledge"))
            inv = _join(st.get("inventory"))
            lines.append(f"- {cid}：地点 {loc}；情绪 {emo}；已知 {know}；随身 {inv}")
            if cid:
                keys.append(str(cid))
        out[str(uid)] = _wi_entry(
            uid,
            keys=keys,
            comment="character_states",
            content="\n".join(lines),
            constant=False,
            selective=True,
            order=20,
        )
        uid += 1

    threads_doc, _tpath = load_open_threads(book_path)
    threads = [t for t in (threads_doc.get("threads") or []) if isinstance(t, dict)]
    if threads:
        lines = ["未收束线索"]
        keys = ["open_threads", "线索"]
        for th in threads:
            title = th.get("title") or th.get("id") or ""
            summary = th.get("summary") or ""
            status = th.get("status") or ""
            lines.append(f"- {title} [{status}]：{summary}")
            if th.get("id"):
                keys.append(str(th["id"]))
            if title:
                keys.append(str(title))
        out[str(uid)] = _wi_entry(
            uid,
            keys=keys,
            comment="open_threads",
            content="\n".join(lines),
            constant=False,
            selective=True,
            order=21,
        )
    return out


def _wi_entry(
    uid: int,
    keys: list[str],
    comment: str,
    content: str,
    *,
    constant: bool,
    selective: bool,
    order: int,
) -> dict:
    return {
        "uid": uid,
        "key": keys,
        "keysecondary": [],
        "comment": comment,
        "content": content.strip(),
        "constant": constant,
        "selective": selective,
        "order": order,
        "position": 0,
        "disable": False,
        "depth": 4,
        "probability": 100,
        "useProbability": True,
        "group": "",
        "sticky": 0,
        "cooldown": 0,
        "delay": 0,
    }


def _keys(*parts) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for part in parts:
        if part is None:
            continue
        items = part if isinstance(part, list) else [part]
        for item in items:
            text = str(item).strip()
            if text and text not in seen:
                seen.add(text)
                out.append(text)
    return out


def _join(value) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return "、".join(str(x).strip() for x in value if x not in (None, ""))
    return str(value).strip()


def _personality_text(pers) -> str:
    if not isinstance(pers, dict):
        return str(pers or "").strip()
    bits: list[str] = []
    traits = _join(pers.get("traits"))
    if traits:
        bits.append(f"特质：{traits}")
    if pers.get("speech_style"):
        bits.append(f"说话语气：{pers['speech_style']}")
    values = _join(pers.get("values"))
    if values:
        bits.append(f"看重：{values}")
    flaws = _join(pers.get("flaws"))
    if flaws:
        bits.append(f"缺陷：{flaws}")
    taboo = _join(pers.get("taboo"))
    if taboo:
        bits.append(f"禁忌：{taboo}")
    return "；".join(bits)


def _goals_text(goals) -> str:
    if not isinstance(goals, dict):
        return str(goals or "").strip()
    bits: list[str] = []
    short = _join(goals.get("short_term"))
    long_term = _join(goals.get("long_term"))
    if short:
        bits.append(f"近期：{short}")
    if long_term:
        bits.append(f"长远：{long_term}")
    return "；".join(bits)


def _rels_text(rels) -> str:
    if not isinstance(rels, list):
        return ""
    bits: list[str] = []
    for rel in rels:
        if not isinstance(rel, dict):
            continue
        chunk = " ".join(
            str(x).strip()
            for x in (rel.get("target"), rel.get("type"), rel.get("note"))
            if x
        )
        if chunk:
            bits.append(chunk)
    return "；".join(bits)


def _summarize_character(card: dict) -> str:
    lines = [f"{card.get('name') or card.get('id')}（{card.get('id')}）"]
    if card.get("summary"):
        lines.append(f"摘要：{card['summary']}")
    if card.get("appearance"):
        lines.append(f"外貌：{card['appearance']}")
    pers = _personality_text(card.get("personality"))
    if pers:
        lines.append(f"性格：{pers}")
    goals = _goals_text(card.get("goals"))
    if goals:
        lines.append(f"目标：{goals}")
    rels = _rels_text(card.get("relationships"))
    if rels:
        lines.append(f"关系：{rels}")
    return "\n".join(lines)


def _summarize_lore(card: dict) -> str:
    lines = [str(card.get("name") or card.get("id") or "")]
    if card.get("kind"):
        lines.append(f"类型：{card['kind']}")
    if card.get("summary"):
        lines.append(f"摘要：{card['summary']}")
    if card.get("details"):
        lines.append(f"细节：{card['details']}")
    related = _join(card.get("related"))
    if related:
        lines.append(f"相关：{related}")
    return "\n".join(line for line in lines if line)


def _writer_card(
    book_id: str,
    meta: dict,
    characters: list[dict],
    system_prompt: str,
) -> dict:
    title = str(meta.get("title") or book_id)
    synopsis = str(meta.get("synopsis") or "")
    defaults = meta.get("defaults") if isinstance(meta.get("defaults"), dict) else {}
    style_notes = str(defaults.get("style_notes") or "").strip()
    personality = "；".join(
        str(x)
        for x in (
            style_notes,
            defaults.get("pov"),
            defaults.get("tense"),
        )
        if x
    )

    first_mes = f"准备续写《{title}》。只使用本书正典、当前状态与任务书。"
    if style_notes:
        first_mes += f"文风约定：{style_notes}"

    examples: list[str] = []
    for card in characters:
        name = card.get("name") or card.get("id")
        for sample in card.get("voice_samples") or []:
            if not isinstance(sample, dict):
                continue
            quote = str(sample.get("quote") or "").strip()
            if quote:
                examples.append(f"{name}: {quote}")
    mes_example = "<START>\n" + "\n".join(examples) if examples else ""

    tags: list[str] = []
    for field in ("tags", "genre"):
        val = meta.get(field) or []
        if isinstance(val, list):
            tags.extend(str(x) for x in val if x)

    return {
        "spec": "chara_card_v2",
        "spec_version": "2.0",
        "data": {
            "name": f"{title}·写作卡",
            "description": synopsis,
            "personality": personality,
            "scenario": synopsis,
            "first_mes": first_mes,
            "mes_example": mes_example,
            "post_history_instructions": system_prompt,
            "tags": tags,
            "creator": "Palimpsest",
            "extensions": {"world": f"{book_id}-lore"},
        },
    }
