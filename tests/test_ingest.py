from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from palimpsest.books import create_book, load_yaml
from palimpsest.cli import main
from palimpsest.ingest import ingest_source
from palimpsest.paths import find_root
from palimpsest.validate import validate_book
from palimpsest.volumes import discover_volumes


def repo_root() -> Path:
    return find_root(Path(__file__).resolve().parents[1])


def _temp_root(tmp_path: Path) -> Path:
    src = repo_root()
    shutil.copytree(src / "templates", tmp_path / "templates")
    shutil.copytree(src / "schemas", tmp_path / "schemas")
    (tmp_path / "books").mkdir()
    return tmp_path


def test_ingest_harbor_bell_raw_and_versioning(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    root = _temp_root(tmp_path)
    book = create_book(root, "sea-bell", "海铃测试")
    sample_raw = repo_root() / "books" / "harbor-bell" / "01_sources" / "raw" / "harbor-bell.txt"

    # Dry run does not modify files
    rc = main(["--root", str(root), "ingest", "sea-bell", str(sample_raw), "--dry-run"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "[dry-run]" in out
    assert "chapters: 3" in out
    assert not (book / "05_manuscript" / "original" / "c001.md").exists()

    # Real ingest initializes raw, normalized, original, and book.yaml
    rc = main(["--root", str(root), "ingest", "sea-bell", str(sample_raw)])
    assert rc == 0
    assert (book / "01_sources" / "raw" / "harbor-bell.txt").is_file()
    assert (book / "01_sources" / "raw" / "SOURCE.txt").is_file()
    assert (book / "01_sources" / "normalized" / "full.md").is_file()
    assert (book / "01_sources" / "normalized" / "chapters" / "c003.md").is_file()
    orig_c1 = book / "05_manuscript" / "original" / "c001.md"
    assert orig_c1.is_file()
    c1_text = orig_c1.read_text(encoding="utf-8")
    assert "kind: original" in c1_text
    assert "雾来之前" in c1_text

    meta = load_yaml(book / "00_meta" / "book.yaml")
    assert meta["progress"]["original_chapters"] == 3
    assert "01_sources/raw/harbor-bell.txt" in meta["source"]["files"]
    assert validate_book(book) == []

    # Re-ingest without --new-version never overwrites existing original
    marker = "\n<!-- preserved -->\n"
    orig_c1.write_text(c1_text + marker, encoding="utf-8")
    res = ingest_source(book, "sea-bell")
    assert not res.original_written
    assert marker in orig_c1.read_text(encoding="utf-8")

    # Re-ingest with --new-version writes v002_YYYYMMDD without overwriting v001
    res_v2 = ingest_source(book, "sea-bell", new_version=True)
    assert res_v2.original_written
    assert res_v2.original_dir is not None
    assert res_v2.original_dir.name.startswith("v002_")
    assert marker in orig_c1.read_text(encoding="utf-8")

    vols = discover_volumes(book, "sea-bell")
    vol_ids = [v["id"] for v in vols]
    assert "original" in vol_ids
    assert res_v2.original_dir.name in vol_ids
    assert validate_book(book) == []


def test_ingest_gb18030_and_immutability_guards(tmp_path: Path):
    root = _temp_root(tmp_path)
    book = create_book(root, "gb-book", "编码测试")
    gb_file = tmp_path / "story.txt"
    gb_file.write_bytes("第一章 起风\r\n\r\n风从东边吹来。\r\n\r\n第二章 落雨\r\n\r\n雨点打在瓦上。\r\n".encode("gb18030"))

    res = ingest_source(book, "gb-book", source_file=gb_file)
    assert res.chapters_count == 2
    c2 = (book / "05_manuscript" / "original" / "c002.md").read_text(encoding="utf-8")
    assert "雨点打在瓦上" in c2

    # Mutating a same-named raw file is refused
    changed = tmp_path / "story.txt"
    changed.write_text("第一章 篡改版\n\n不同内容。\n", encoding="utf-8")
    with pytest.raises(FileExistsError):
        ingest_source(book, "gb-book", source_file=changed)

    # Unsupported extension is refused
    bad = tmp_path / "book.pdf"
    bad.write_bytes(b"%PDF-1.4")
    with pytest.raises(ValueError):
        ingest_source(book, "gb-book", source_file=bad)
