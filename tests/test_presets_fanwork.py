from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from palimpsest.books import create_book, load_yaml
from palimpsest.check import check_book
from palimpsest.cli import main
from palimpsest.context import assemble_context
from palimpsest.paths import find_root
from palimpsest.presets import apply_preset, list_presets
from palimpsest.validate import validate_book


def repo_root() -> Path:
    return find_root(Path(__file__).resolve().parents[1])


def make_workspace(tmp_path: Path, *, with_harbor: bool = True) -> Path:
    src = repo_root()
    shutil.copytree(src / "templates", tmp_path / "templates")
    shutil.copytree(src / "schemas", tmp_path / "schemas")
    (tmp_path / "books").mkdir()
    if with_harbor:
        shutil.copytree(src / "books" / "harbor-bell", tmp_path / "books" / "harbor-bell")
    return tmp_path


def test_preset_list_and_show_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    ws = make_workspace(tmp_path, with_harbor=False)
    presets = list_presets(ws)
    ids = [p["id"] for p in presets]
    assert ids == ["original", "dialogue", "fanwork"]

    assert main(["--root", str(ws), "preset", "list"]) == 0
    out = capsys.readouterr().out
    assert "fanwork" in out and "dialogue" in out

    assert main(["--root", str(ws), "preset", "show", "fanwork"]) == 0
    show_out = capsys.readouterr().out
    assert "02_canon/divergence.yaml" in show_out


def test_new_fanwork_and_dialogue_presets_with_readonly_upstream(tmp_path: Path):
    ws = make_workspace(tmp_path, with_harbor=True)
    rc = main(
        [
            "--root",
            str(ws),
            "new",
            "harbor-au",
            "--title",
            "港铃·海关AU",
            "--preset",
            "fanwork,dialogue",
            "--extends",
            "harbor-bell",
            "--fandom",
            "港铃",
            "--au-premise",
            "沈晚潮第二年秋调任海关书吏",
        ]
    )
    assert rc == 0

    au_book = ws / "books" / "harbor-au"
    meta = load_yaml(au_book / "00_meta" / "book.yaml")
    assert meta["source"]["type"] == "fanwork"
    assert meta["presets"] == ["fanwork", "dialogue"]
    assert meta["canon_refs"] == ["harbor-bell"]
    assert meta["fanwork"]["fandom"] == "港铃"
    assert "海关书吏" in meta["fanwork"]["au_premise"]

    assert (au_book / "02_canon" / "divergence.yaml").is_file()
    assert (au_book / "04_outline" / "fanwork_brief.md").is_file()
    assert (au_book / "06_prompts" / "fanwork.md").is_file()
    assert (au_book / "04_outline" / "dialogue_brief.md").is_file()
    assert (au_book / "06_prompts" / "dialogue.md").is_file()
    assert (au_book / "05_manuscript" / "volumes" / "dialogue" / "volume.yaml").is_file()
    assert validate_book(au_book) == []


def test_preset_apply_is_non_destructive(tmp_path: Path):
    ws = make_workspace(tmp_path, with_harbor=False)
    book = create_book(ws, "my-story", "我的故事")
    div_path = book / "02_canon" / "divergence.yaml"
    div_path.write_text("book_id: my-story\nfandom: 自定义\noverrides: []\n", encoding="utf-8")

    res = apply_preset(ws, book, "fanwork", fandom="不会覆盖")
    assert "02_canon/divergence.yaml" in res["skipped"]
    assert "06_prompts/fanwork.md" in res["created"]
    assert "自定义" in div_path.read_text(encoding="utf-8")


def test_validate_catches_bad_canon_refs_cycles_and_divergence(tmp_path: Path):
    ws = make_workspace(tmp_path, with_harbor=False)
    a = create_book(ws, "book-a", "书A")
    b = create_book(ws, "book-b", "书B")

    # Missing upstream book
    meta_a = load_yaml(a / "00_meta" / "book.yaml")
    meta_a["canon_refs"] = ["missing-book"]
    (a / "00_meta" / "book.yaml").write_text(yaml.safe_dump(meta_a, allow_unicode=True), encoding="utf-8")
    errs = validate_book(a)
    assert any("upstream book not found: missing-book" in e for e in errs)

    # Self reference
    meta_a["canon_refs"] = ["book-a"]
    (a / "00_meta" / "book.yaml").write_text(yaml.safe_dump(meta_a, allow_unicode=True), encoding="utf-8")
    errs = validate_book(a)
    assert any("cannot reference self" in e for e in errs)

    # Circular A -> B -> A
    meta_a["canon_refs"] = ["book-b"]
    (a / "00_meta" / "book.yaml").write_text(yaml.safe_dump(meta_a, allow_unicode=True), encoding="utf-8")
    meta_b = load_yaml(b / "00_meta" / "book.yaml")
    meta_b["canon_refs"] = ["book-a"]
    (b / "00_meta" / "book.yaml").write_text(yaml.safe_dump(meta_b, allow_unicode=True), encoding="utf-8")
    errs = validate_book(a)
    assert any("circular canon_refs" in e for e in errs)

    # Break cycle and test invalid divergence.yaml
    meta_b["canon_refs"] = []
    (b / "00_meta" / "book.yaml").write_text(yaml.safe_dump(meta_b, allow_unicode=True), encoding="utf-8")
    (a / "02_canon" / "divergence.yaml").write_text(
        "book_id: book-a\noverrides:\n  - target: character/x\n",
        encoding="utf-8",
    )
    errs = validate_book(a)
    assert any("missing divergent" in e for e in errs)


def test_fanwork_check_and_context_borrow_upstream_readonly(tmp_path: Path):
    ws = make_workspace(tmp_path, with_harbor=True)
    au = create_book(
        ws,
        "harbor-au",
        "港铃·海关AU",
        presets=["fanwork"],
        extends=["harbor-bell"],
        fandom="港铃",
        au_premise="沈晚潮调任海关书吏",
    )

    # Register an OC in divergence.yaml + cite upstream evidence from harbor-bell/c001
    div_doc = {
        "book_id": "harbor-au",
        "fandom": "港铃",
        "base_timeline_point": "c001 之前",
        "au_premise": "沈晚潮第二年秋调任海关书吏",
        "overrides": [
            {
                "id": "div-01",
                "target": "character/shen-wanchao",
                "canonical": "灯塔旧守灯人",
                "divergent": "调任海关书吏，但仍保留钥匙",
                "reason": "双线调查前提",
                "evidence": [
                    {
                        "ref": "harbor-bell/c001",
                        "quote": "沈晚潮",
                        "confidence": "high",
                    }
                ],
            }
        ],
        "preserved_rules": ["大雾起前必须先响港铃"],
        "oc_roster": ["林听澜"],
    }
    (au / "02_canon" / "divergence.yaml").write_text(
        yaml.safe_dump(div_doc, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    # Write a fanwork chapter using upstream character 沈晚潮 + OC 林听澜 (should NOT trigger name-drift!)
    cont_dir = au / "05_manuscript" / "volumes" / "continue"
    cont_dir.mkdir(parents=True, exist_ok=True)
    (cont_dir / "volume.yaml").write_text(
        "id: continue\ntitle: 同人正文\nkind: continue\norder: 50\nparent_book: harbor-au\n",
        encoding="utf-8",
    )
    (cont_dir / "c001.md").write_text(
        "---\nid: c001\nkind: continue\nsource_after: harbor-bell/c003\n---\n\n"
        "# 第一章 海关雾账\n\n"
        "沈晚潮把铜钥匙按在账册上，抬头看向新来的林听澜。\n",
        encoding="utf-8",
    )

    assert validate_book(au) == []
    report = check_book(au, "harbor-au")
    assert report.ok, f"unexpected errors: {report.errors}"
    assert report.evidence_verified >= 1

    # Context pack must include fanwork rules (P1), AU divergence (P2 core), and read-only upstream character
    pack, _warnings = assemble_context(au, "harbor-au", chapter="c001", volume="continue", max_chars=2500)
    assert "06_prompts/fanwork.md" in pack
    assert "AU divergence ledger" in pack
    assert "沈晚潮第二年秋调任海关书吏" in pack
    assert "upstream character S (harbor-bell, read-only)" in pack
