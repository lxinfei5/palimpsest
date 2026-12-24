from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from palimpsest.check import (
    check_book,
    collect_allowlist,
    find_unknown_person_names,
    is_person_like_name,
)
from palimpsest.cli import main
from palimpsest.paths import find_root


def repo_root() -> Path:
    return find_root(Path(__file__).resolve().parents[1])


def _cli_root(tmp_path: Path) -> Path:
    src = repo_root()
    shutil.copytree(src / "templates", tmp_path / "templates")
    shutil.copytree(src / "schemas", tmp_path / "schemas")
    (tmp_path / "books").mkdir()
    return tmp_path


def _copy_harbor(tmp_path: Path) -> Path:
    root = _cli_root(tmp_path)
    dest = root / "books" / "harbor-bell"
    shutil.copytree(repo_root() / "books" / "harbor-bell", dest)
    return dest


def test_harbor_bell_check_exits_0(capsys: pytest.CaptureFixture[str]):
    rc = main(["--root", str(repo_root()), "check", "harbor-bell"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "check harbor-bell all" in out
    assert "name-drift: ok" in out
    assert "open-threads: ok" in out
    assert "stale-states: ok" in out
    assert "check: ok" in out
    assert "赵铁柱" not in out


def test_harbor_bell_check_continue_volume(capsys: pytest.CaptureFixture[str]):
    rc = main(["--root", str(repo_root()), "check", "harbor-bell", "--volume", "continue"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "check harbor-bell continue" in out
    assert "check: ok" in out


def test_unknown_name_zhao_tiezhu_is_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    book = _copy_harbor(tmp_path)
    chapter = book / "05_manuscript" / "volumes" / "continue" / "c005.md"
    chapter.write_text(
        "---\nid: c005\nkind: continue\n---\n\n"
        "码头货箱侧面用炭笔写着三个字：「赵铁柱」。\n",
        encoding="utf-8",
    )
    rc = main(["--root", str(tmp_path), "check", "harbor-bell", "--volume", "continue"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "赵铁柱" in out
    assert "name-drift" in out
    assert "check: FAIL" in out


def test_unknown_name_in_sentence_is_error():
    allow = {"顾青桐", "沈晚潮", "阿麦", "灰屿", "灯塔", "鹿回头"}
    found = find_unknown_person_names("赵铁柱走在码头上。", allow)
    assert "赵铁柱" in found


def test_locations_and_canon_names_not_flagged():
    root = repo_root()
    book = root / "books" / "harbor-bell"
    allow = collect_allowlist(book)
    for name in ("顾青桐", "沈晚潮", "沈叔", "阿麦", "灰屿", "灯塔", "鹿回头", "铜铃", "港铃"):
        assert name in allow
    text = "顾青桐站在灰屿灯塔下看鹿回头，阿麦说沈叔在敲铜铃。"
    assert find_unknown_person_names(text, allow) == []
    assert is_person_like_name("赵铁柱")
    assert is_person_like_name("欧阳铁柱")
    assert not is_person_like_name("灰屿")
    assert not is_person_like_name("灯塔")
    assert not is_person_like_name("朱砂")
    assert not is_person_like_name("边角磨圆")
    assert find_unknown_person_names("青花，边角磨圆。", allow) == []


def test_stale_states_are_warning_only(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    book = _copy_harbor(tmp_path)
    states = book / "03_continuity" / "character_states.yaml"
    text = states.read_text(encoding="utf-8")
    states.write_text(text.replace("as_of_chapter: c004", "as_of_chapter: c001"), encoding="utf-8")
    rc = main(["--root", str(tmp_path), "check", "harbor-bell"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "stale-states" in out
    assert "behind latest c004" in out
    assert "check: ok" in out


def test_open_thread_missing_keyword_is_warning(tmp_path: Path):
    book = tmp_path / "books" / "drift-demo"
    (book / "00_meta").mkdir(parents=True)
    (book / "00_meta" / "book.yaml").write_text(
        "id: drift-demo\ntitle: Drift\n", encoding="utf-8"
    )
    (book / "02_canon" / "characters").mkdir(parents=True)
    (book / "02_canon" / "characters" / "_index.yaml").write_text(
        "characters: []\n", encoding="utf-8"
    )
    (book / "03_continuity").mkdir(parents=True)
    (book / "03_continuity" / "open_threads.yaml").write_text(
        "threads:\n"
        "  - id: th-x\n"
        "    title: 独角兽密室\n"
        "    status: open\n"
        "    summary: 密室里藏着独角兽的角。\n"
        "    must_keep_on_continue: true\n",
        encoding="utf-8",
    )
    (book / "03_continuity" / "character_states.yaml").write_text(
        "as_of_chapter: c001\nstates: []\n", encoding="utf-8"
    )
    vol = book / "05_manuscript" / "volumes" / "continue"
    vol.mkdir(parents=True)
    (vol / "volume.yaml").write_text("id: continue\nkind: continue\n", encoding="utf-8")
    (vol / "c001.md").write_text(
        "---\nid: c001\nkind: continue\n---\n\n今天天气很好，海边没有异常。\n",
        encoding="utf-8",
    )
    report = check_book(book, "drift-demo", volume="continue")
    assert report.ok
    assert any("独角兽密室" in w and "open-threads" in w for w in report.warnings)


def test_unknown_volume_exits_2(capsys: pytest.CaptureFixture[str]):
    rc = main(["--root", str(repo_root()), "check", "harbor-bell", "--volume", "side-99"])
    err = capsys.readouterr().err
    assert rc == 2
    assert "volume not found" in err


def test_evidence_verification_passes_on_demo_and_catches_fabrication(tmp_path: Path):
    demo_report = check_book(repo_root() / "books" / "harbor-bell", "harbor-bell")
    assert demo_report.ok
    assert demo_report.evidence_checked == 14
    assert demo_report.evidence_verified == 14

    book = _copy_harbor(tmp_path)
    item = book / "02_canon" / "items" / "harbor-bell.yaml"
    raw = item.read_text(encoding="utf-8")
    injected = raw.replace(
        "tags: [bell]",
        "  - ref: c003\n    quote: 一段完全捏造的伪造引文\n    confidence: high\n"
        "  - ref: c999\n    quote: 缺失章节\n    confidence: high\n"
        "tags: [bell]",
    )
    item.write_text(injected, encoding="utf-8")
    rep = check_book(book, "harbor-bell")
    assert not rep.ok
    assert any("quote not found in c003" in e for e in rep.errors)
    assert any("ref 'c999' does not match" in e for e in rep.errors)


def test_common_3char_nouns_not_flagged_and_ignore_names(tmp_path: Path):
    allow = {"顾青桐", "沈晚潮"}
    prose = "桌上摆着青铜器、玻璃瓶与青花瓷，窗外白玉兰映着明月光，长明灯照亮石头路。"
    assert find_unknown_person_names(prose, allow) == []

    book = _copy_harbor(tmp_path)
    meta = book / "00_meta" / "book.yaml"
    meta.write_text(
        meta.read_text(encoding="utf-8") + "\ncheck:\n  ignore_names: [赵铁柱]\n",
        encoding="utf-8",
    )
    chap = book / "05_manuscript" / "volumes" / "continue" / "c005.md"
    chap.write_text(
        "---\nid: c005\nkind: continue\nsource_after: c004\n---\n\n「赵铁柱」三个字。\n",
        encoding="utf-8",
    )
    rep = check_book(book, "harbor-bell", volume="continue")
    assert rep.ok


def test_open_threads_no_protagonist_false_pass_and_volume_continuity(tmp_path: Path):
    # Scanning only continue (c004) must warn on th-002 ("名字" not in c004),
    # NOT falsely pass just because protagonist 沈晚潮 appears in c004.
    rep = check_book(repo_root() / "books" / "harbor-bell", "harbor-bell", volume="continue")
    assert rep.ok
    assert any("th-002" in w for w in rep.warnings)

    # Volume-scoped continuity override
    book = _copy_harbor(tmp_path)
    scoped = book / "03_continuity" / "volumes" / "continue"
    scoped.mkdir(parents=True)
    (scoped / "character_states.yaml").write_text(
        "book_id: harbor-bell\nas_of_chapter: c001\nstates: []\n",
        encoding="utf-8",
    )
    rep_vol = check_book(book, "harbor-bell", volume="continue")
    assert any("stale-states" in w and "c001" in w for w in rep_vol.warnings)

