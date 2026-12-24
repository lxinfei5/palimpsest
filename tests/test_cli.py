from __future__ import annotations

from pathlib import Path

import pytest

from palimpsest.books import create_book, iter_books
from palimpsest.cli import main
from palimpsest.paths import find_root
from palimpsest.validate import validate_book
from palimpsest.volumes import discover_volumes


def repo_root() -> Path:
    return find_root(Path(__file__).resolve().parents[1])


def test_find_root():
    root = repo_root()
    assert (root / "templates" / "book").is_dir()
    assert (root / "schemas").is_dir()


def test_demo_book_validates():
    root = repo_root()
    book = root / "books" / "harbor-bell"
    errors = validate_book(book)
    assert errors == []
    vols = discover_volumes(book, "harbor-bell")
    kinds = {v["kind"] for v in vols}
    assert "original" in kinds
    assert "continue" in kinds
    original = next(v for v in vols if v["kind"] == "original")
    assert original["chapter_count"] == 3
    cont = next(v for v in vols if v["id"] == "continue")
    assert cont["chapter_count"] == 1
    assert [v["id"] for v in vols] == ["original", "continue"]


def test_list_includes_demo():
    books = iter_books(repo_root())
    ids = {b["id"] for b in books}
    assert "harbor-bell" in ids


def test_new_book_in_temp_root(tmp_path: Path):
    src = repo_root()
    # mini root
    (tmp_path / "templates").mkdir()
    import shutil

    shutil.copytree(src / "templates" / "book", tmp_path / "templates" / "book")
    (tmp_path / "schemas").mkdir()
    (tmp_path / "books").mkdir()
    dest = create_book(tmp_path, "frost-moon", "霜月")
    assert dest.name == "frost-moon"
    yaml_text = (dest / "00_meta" / "book.yaml").read_text(encoding="utf-8")
    assert "frost-moon" in yaml_text
    assert "霜月" in yaml_text
    assert "{{" not in yaml_text
    assert validate_book(dest) == []
    # isolation: demo book is not inside tmp root
    ids = {b["id"] for b in iter_books(tmp_path)}
    assert ids == {"frost-moon"}


def test_cli_list(capsys: pytest.CaptureFixture[str]):
    rc = main(["--root", str(repo_root()), "list"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "harbor-bell" in out
    assert "港铃" in out


def test_cli_validate_demo():
    rc = main(["--root", str(repo_root()), "validate", "harbor-bell"])
    assert rc == 0


def test_help_lists_core_commands(capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "new" in out and "serve" in out


def test_invalid_book_id(tmp_path: Path):
    src = repo_root()
    import shutil

    shutil.copytree(src / "templates" / "book", tmp_path / "templates" / "book")
    (tmp_path / "schemas").mkdir()
    rc = main(["--root", str(tmp_path), "new", "Bad_ID"])
    assert rc == 2


def test_validate_detects_orphan_card_and_sync_index_fixes(tmp_path: Path):
    import shutil

    src = repo_root()
    shutil.copytree(src / "templates", tmp_path / "templates")
    shutil.copytree(src / "schemas", tmp_path / "schemas")
    (tmp_path / "books").mkdir()
    book = create_book(tmp_path, "sync-demo", "索引同步")
    # Template must not include dead 05_manuscript/exports dir
    assert not (book / "05_manuscript" / "exports").exists()

    card = book / "02_canon" / "characters" / "lin-qing.yaml"
    card.write_text(
        "id: lin-qing\nname: 林青\ntier: S\nsummary: 孤儿角色卡\n",
        encoding="utf-8",
    )
    errors = validate_book(book)
    assert any("missing from _index.yaml" in e for e in errors)

    rc = main(["--root", str(tmp_path), "validate", "sync-demo", "--sync-index"])
    assert rc == 0
    assert validate_book(book) == []


def test_validate_catches_invalid_yaml_and_parse_title_prefixes(tmp_path: Path):
    import shutil
    from palimpsest.books import require_book
    from palimpsest.volumes import parse_title_from_name

    assert parse_title_from_name("c001_雾来之前.md") == "雾来之前"
    assert parse_title_from_name("r002_改写版.md") == "改写版"
    assert parse_title_from_name("s003-番外.md") == "番外"

    src = repo_root()
    shutil.copytree(src / "templates", tmp_path / "templates")
    shutil.copytree(src / "schemas", tmp_path / "schemas")
    (tmp_path / "books").mkdir()
    book = create_book(tmp_path, "bad-yaml", "语法检查")
    (book / "02_canon" / "rules" / "broken.yaml").write_text("id: [unclosed\n", encoding="utf-8")
    errors = validate_book(book)
    assert any("invalid YAML" in e for e in errors)

    with pytest.raises(ValueError):
        require_book(tmp_path, "../escape")

