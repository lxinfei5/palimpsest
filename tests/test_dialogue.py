from __future__ import annotations

import json
import shutil
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from palimpsest.books import create_book
from palimpsest.cli import main
from palimpsest.dialogue import init_dialogue, list_dialogues, pack_dialogue
from palimpsest.export.st import build_st_character_card, export_st
from palimpsest.paths import find_root
from palimpsest.quality import check_quality
from palimpsest.reader.server import build_handler
from palimpsest.validate import validate_book


def repo_root() -> Path:
    return find_root(Path(__file__).resolve().parents[1])


def make_workspace(tmp_path: Path) -> Path:
    src = repo_root()
    shutil.copytree(src / "templates", tmp_path / "templates")
    shutil.copytree(src / "schemas", tmp_path / "schemas")
    (tmp_path / "books").mkdir()
    shutil.copytree(src / "books" / "harbor-bell", tmp_path / "books" / "harbor-bell")
    return tmp_path


def test_dialogue_init_list_pack_and_quality(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    ws = make_workspace(tmp_path)
    au = create_book(
        ws,
        "harbor-dialog",
        "港铃·试戏",
        presets=["fanwork", "dialogue"],
        extends=["harbor-bell"],
        fandom="港铃",
    )

    # Unknown character rejected unless --allow-oc
    with pytest.raises(ValueError, match="unknown character"):
        init_dialogue(au, "harbor-dialog", characters=["ghost-char"], scene="测试")

    # Init resolving upstream read-only characters by slug and Chinese name
    rc = main(
        [
            "--root",
            str(ws),
            "dialogue",
            "init",
            "harbor-dialog",
            "--characters",
            "shen-wanchao,顾青桐",
            "--scene",
            "大雾将至，两人在灯塔底楼对质旧账",
            "--title",
            "底楼对质",
            "--location",
            "lighthouse",
        ]
    )
    assert rc == 0
    capsys.readouterr()

    sessions = list_dialogues(au)
    assert len(sessions) == 1
    assert sessions[0]["id"] == "d001"
    assert sessions[0]["participants"] == ["shen-wanchao", "gu-qingtong"]
    assert sessions[0]["canon_status"] == "draft"
    assert validate_book(au) == []

    # Quality gate passes on valid dialogue session
    qreport = check_quality(au, "harbor-dialog", chapter="d001", volume="dialogue")
    assert qreport.ok, f"unexpected quality errors: {qreport.errors}"
    assert qreport.kind == "dialogue"

    # Second session auto-increments to d002
    d2 = init_dialogue(
        au,
        "harbor-dialog",
        characters=["a-mai", "临时路人"],
        scene="码头借火",
        allow_oc=True,
    )
    assert d2.name.startswith("d002")

    # Pack dialogue context pins participants & injects dialogue rules + scene premise
    pack, _warnings = pack_dialogue(au, "harbor-dialog", dialogue_id="d001", max_chars=8000)
    assert "task-kind: dialogue" in pack
    assert "06_prompts/dialogue.md" in pack
    assert "大雾将至，两人在灯塔底楼对质旧账" in pack
    assert "shen-wanchao" in pack
    assert "gu-qingtong" in pack

    # Dialogue list CLI
    assert main(["--root", str(ws), "dialogue", "list", "harbor-dialog"]) == 0
    out = capsys.readouterr().out
    assert "d001" in out and "d002" in out


def test_quality_rejects_broken_dialogue_front_matter(tmp_path: Path):
    ws = make_workspace(tmp_path)
    book = create_book(ws, "bad-dlg", "坏对话", presets=["dialogue"])
    bad = book / "05_manuscript" / "volumes" / "dialogue" / "d001.md"
    bad.write_text(
        "---\nid: d001\nkind: dialogue\nparticipants: []\ncanon_status: invalid\n---\n\n# 空对话\n",
        encoding="utf-8",
    )
    rep = check_quality(book, "bad-dlg", chapter="d001", volume="dialogue")
    assert not rep.ok
    assert any("participants" in e for e in rep.errors)
    assert any("scene" in e for e in rep.errors)
    assert any("canon_status" in e for e in rep.errors)


def test_st_single_character_export_local_and_upstream(tmp_path: Path):
    ws = make_workspace(tmp_path)
    hb = ws / "books" / "harbor-bell"

    # CLI --character export
    rc = main(["--root", str(ws), "export", "st", "harbor-bell", "--character", "shen-wanchao"])
    assert rc == 0
    char_file = hb / "07_export" / "st" / "harbor-bell-char-shen-wanchao.json"
    assert char_file.is_file()
    payload = json.loads(char_file.read_text(encoding="utf-8"))
    assert payload["spec"] == "chara_card_v2"
    assert payload["data"]["name"] == "沈晚潮"
    assert payload["data"]["extensions"]["world"] == "harbor-bell-lore"
    assert payload["data"]["extensions"]["palimpsest_character"] == "shen-wanchao"
    assert "客房没有" in payload["data"]["mes_example"]
    # Must never leak raw prose
    assert "鞋底踩到湿木头" not in char_file.read_text(encoding="utf-8")

    # --all-characters exports S/A/B cards
    written = export_st(hb, "harbor-bell", all_characters=True)
    names = {p.name for p in written}
    assert "harbor-bell-char-shen-wanchao.json" in names
    assert "harbor-bell-char-gu-qingtong.json" in names
    assert "harbor-bell-char-a-mai.json" in names

    # Fanwork referencing harbor-bell can export upstream character card with AU divergence baked in
    au = create_book(
        ws,
        "harbor-au",
        "港铃·AU",
        presets=["fanwork"],
        extends=["harbor-bell"],
        fandom="港铃",
        au_premise="沈晚潮调任海关书吏",
    )
    fname, card = build_st_character_card(au, "harbor-au", "shen-wanchao")
    assert fname == "harbor-au-char-shen-wanchao.json"
    assert "沈晚潮调任海关书吏" in card["data"]["scenario"]


def test_reader_api_presets_and_st_character_download(tmp_path: Path):
    ws = make_workspace(tmp_path)
    handler = build_handler(ws, read_only=False)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        # GET /api/presets
        with urllib.request.urlopen(f"{base}/api/presets") as resp:
            data = json.loads(resp.read().decode("utf-8"))
        assert {p["id"] for p in data["presets"]} >= {"original", "fanwork", "dialogue"}

        # GET /api/download/harbor-bell/st/character/shen-wanchao (in-memory)
        with urllib.request.urlopen(f"{base}/api/download/harbor-bell/st/character/shen-wanchao") as resp:
            card = json.loads(resp.read().decode("utf-8"))
        assert card["spec"] == "chara_card_v2"
        assert card["data"]["name"] == "沈晚潮"

        # Missing character returns 404
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(f"{base}/api/download/harbor-bell/st/character/no-such-person")
        assert exc.value.code == 404

        # POST /api/books with presets + extends
        req = urllib.request.Request(
            f"{base}/api/books",
            data=json.dumps(
                {
                    "id": "web-au",
                    "title": "网页同人",
                    "presets": ["fanwork", "dialogue"],
                    "extends": ["harbor-bell"],
                    "fandom": "港铃",
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            created = json.loads(resp.read().decode("utf-8"))
        assert created["ok"] is True

        # GET /api/books/web-au/canon exposes canon_refs, upstream_characters, divergence
        with urllib.request.urlopen(f"{base}/api/books/web-au/canon") as resp:
            canon_resp = json.loads(resp.read().decode("utf-8"))
        assert canon_resp["canon_refs"] == ["harbor-bell"]
        assert any(c["id"] == "shen-wanchao" and c["source_book"] == "harbor-bell" for c in canon_resp["upstream_characters"])
        assert isinstance(canon_resp["divergence"], dict)

        # GET /api/books/web-au/context?kind=dialogue&characters=shen-wanchao&scene=夜雾测试
        with urllib.request.urlopen(
            f"{base}/api/books/web-au/context?kind=dialogue&characters=shen-wanchao&scene=fog-check"
        ) as resp:
            ctx = json.loads(resp.read().decode("utf-8"))
        assert "fog-check" in ctx["pack"]
        assert "06_prompts/dialogue.md" in ctx["pack"]
    finally:
        server.shutdown()
        server.server_close()
