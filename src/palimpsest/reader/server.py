"""Local HTTP server & API for Palimpsest Web Workbench (supports --read-only mode)."""

from __future__ import annotations

import json
import mimetypes
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from palimpsest import __version__
from palimpsest.books import create_book, iter_books, load_yaml, require_book
from palimpsest.canon import (
    canon_counts,
    load_all_lore,
    load_canon_refs,
    load_character_states,
    load_characters,
    load_conflicts,
    load_divergence,
    load_effective_characters,
    load_extras,
    load_open_threads,
    load_relationships,
    load_timeline,
    strip_internal_keys,
)
from palimpsest.chapters import parse_front_matter
from palimpsest.check import DEFAULT_THREAD_WINDOW, check_book, format_report as format_check_report
from palimpsest.context import DEFAULT_MAX_CHARS, assemble_context
from palimpsest.export.epub import build_epub_bytes, export_epub
from palimpsest.export.st import build_st_character_card, build_st_payloads, export_st
from palimpsest.presets import list_presets
from palimpsest.quality import check_quality, format_report as format_quality_report
from palimpsest.validate import validate_book
from palimpsest.volumes import (
    chapter_heading,
    discover_volumes,
    resolve_volume,
    strip_front_matter,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
VALID_ST_TYPES = frozenset({"lore", "writer"})


def _json_bytes(payload: object) -> bytes:
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str).encode("utf-8")


def _safe_int(raw: str | None, default: int, *, lo: int = 1, hi: int = 500_000) -> int | None:
    if raw is None or not str(raw).strip():
        return default
    try:
        val = int(str(raw).strip())
    except ValueError:
        return None
    return max(lo, min(hi, val))


def build_handler(root: Path, *, read_only: bool = False):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

        def _send(self, code: int, body: bytes, content_type: str, headers: dict | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if headers:
                for k, v in headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, code: int, payload: object) -> None:
            self._send(code, _json_bytes(payload), "application/json; charset=utf-8")

        def _read_body_json(self) -> dict:
            try:
                length = int(self.headers.get("Content-Length", 0))
                if length <= 0:
                    return {}
                raw = self.rfile.read(length).decode("utf-8")
                data = json.loads(raw) if raw.strip() else {}
                return data if isinstance(data, dict) else {}
            except Exception:
                return {}

        def _require_book_or_error(self, book_id: str) -> Path | None:
            try:
                return require_book(root, book_id)
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return None
            except FileNotFoundError:
                self._send_json(404, {"error": f"book not found: {book_id}"})
                return None

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            qs = parse_qs(parsed.query)
            if path.startswith("/api/"):
                return self._api_get(path, qs)
            return self._static(path)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            qs = parse_qs(parsed.query)
            if not path.startswith("/api/"):
                self._send_json(404, {"error": "not found"})
                return
            if read_only:
                self._send_json(403, {"error": "server is running in read-only mode"})
                return
            body = self._read_body_json()
            self._api_post(path, qs, body)

        def _static(self, path: str) -> None:
            rel = "index.html" if path in {"/", "/index.html"} else path.lstrip("/")
            if ".." in rel:
                self._send(400, b"bad path", "text/plain")
                return
            file_path = (STATIC_DIR / rel).resolve()
            if not str(file_path).startswith(str(STATIC_DIR.resolve())) or not file_path.is_file():
                self._send(404, b"not found", "text/plain")
                return
            ctype = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("json") or ctype.endswith("javascript"):
                ctype = f"{ctype}; charset=utf-8"
            self._send(200, file_path.read_bytes(), ctype)

        def _api_get(self, path: str, qs: dict) -> None:
            parts = path.strip("/").split("/")

            # GET /api/config
            if path == "/api/config":
                self._send_json(200, {"read_only": read_only, "version": __version__})
                return

            # GET /api/presets
            if path == "/api/presets":
                presets = [
                    {k: v for k, v in p.items() if not k.startswith("_")}
                    for p in list_presets(root)
                ]
                self._send_json(200, {"presets": presets})
                return

            # GET /api/books
            if path == "/api/books":
                books = []
                for book in iter_books(root):
                    bpath = Path(book["path"])
                    vols = discover_volumes(bpath, book["id"])
                    books.append(
                        {
                            **{k: book[k] for k in ("id", "title", "status", "language", "content_rating", "synopsis")},
                            "volumes": [
                                {
                                    "id": v["id"],
                                    "title": v.get("title"),
                                    "kind": v.get("kind"),
                                    "kind_label": v.get("kind_label"),
                                    "order": v.get("order"),
                                    "chapter_count": v.get("chapter_count"),
                                }
                                for v in vols
                            ],
                        }
                    )
                self._send_json(200, {"books": books})
                return

            # GET /api/download/<book_id>/epub/<vol> (strictly read-only; builds in memory if not exported)
            if len(parts) == 5 and parts[0] == "api" and parts[1] == "download" and parts[3] == "epub":
                book_id = parts[2]
                vol_id = parts[4]
                bpath = self._require_book_or_error(book_id)
                if bpath is None:
                    return
                vol = resolve_volume(bpath, book_id, vol_id)
                if vol is None:
                    self._send_json(404, {"error": f"volume not found: {vol_id}"})
                    return
                resolved_vol_id = str(vol.get("id") or vol_id)
                filename = f"{book_id}-{resolved_vol_id}.epub"
                epub_path = bpath / "07_export" / "epub" / filename
                if epub_path.is_file():
                    payload = epub_path.read_bytes()
                else:
                    try:
                        filename, payload = build_epub_bytes(bpath, book_id, resolved_vol_id)
                    except Exception as exc:
                        self._send_json(404, {"error": f"epub generation failed: {exc}"})
                        return
                headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
                self._send(200, payload, "application/epub+zip", headers)
                return

            # GET /api/download/<book_id>/st/character/<slug> (read-only single-character roleplay card)
            if (
                len(parts) == 6
                and parts[0] == "api"
                and parts[1] == "download"
                and parts[3] == "st"
                and parts[4] == "character"
            ):
                book_id = parts[2]
                char_slug = parts[5]
                bpath = self._require_book_or_error(book_id)
                if bpath is None:
                    return
                try:
                    filename, card_payload = build_st_character_card(bpath, book_id, char_slug)
                    payload_bytes = (
                        json.dumps(card_payload, ensure_ascii=False, indent=2) + "\n"
                    ).encode("utf-8")
                except ValueError as exc:
                    self._send_json(404, {"error": str(exc)})
                    return
                except Exception as exc:
                    self._send_json(500, {"error": f"st character export failed: {exc}"})
                    return
                headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
                self._send(200, payload_bytes, "application/json; charset=utf-8", headers)
                return

            # GET /api/download/<book_id>/st/<type> (whitelisted to lore | writer; strictly read-only)
            if len(parts) == 5 and parts[0] == "api" and parts[1] == "download" and parts[3] == "st":
                book_id = parts[2]
                st_type = parts[4]
                if st_type not in VALID_ST_TYPES:
                    self._send_json(400, {"error": f"invalid st export type: {st_type!r} (expected lore or writer)"})
                    return
                bpath = self._require_book_or_error(book_id)
                if bpath is None:
                    return
                filename = f"{book_id}-{st_type}.json"
                st_path = bpath / "07_export" / "st" / filename
                if st_path.is_file():
                    payload_bytes = st_path.read_bytes()
                else:
                    try:
                        lore_payload, writer_payload = build_st_payloads(bpath, book_id)
                        chosen = lore_payload if st_type == "lore" else writer_payload
                        payload_bytes = (
                            json.dumps(chosen, ensure_ascii=False, indent=2) + "\n"
                        ).encode("utf-8")
                    except Exception as exc:
                        self._send_json(500, {"error": f"st export failed: {exc}"})
                        return
                headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
                self._send(200, payload_bytes, "application/json; charset=utf-8", headers)
                return

            # Book-scoped endpoints: /api/books/<id>/...
            if len(parts) >= 3 and parts[0] == "api" and parts[1] == "books":
                book_id = parts[2]
                bpath = self._require_book_or_error(book_id)
                if bpath is None:
                    return

                # GET /api/books/<id>/overview
                if len(parts) == 4 and parts[3] == "overview":
                    meta = load_yaml(bpath / "00_meta" / "book.yaml")
                    vols = discover_volumes(bpath, book_id)
                    agent_state = ""
                    state_file = bpath / "_agent" / "STATE.md"
                    if state_file.is_file():
                        agent_state = state_file.read_text(encoding="utf-8", errors="replace")

                    ccounts = canon_counts(bpath)
                    cstates, _ = load_character_states(bpath)
                    cstate_count = len(cstates.get("states") or [])
                    threads_doc, _ = load_open_threads(bpath)
                    thread_list = threads_doc.get("threads") or []
                    open_thread_count = sum(
                        1 for t in thread_list if isinstance(t, dict) and t.get("status") == "open"
                    )

                    total_chars = 0
                    for vol in vols:
                        for ch in vol.get("chapters") or []:
                            txt = strip_front_matter(ch.read_text(encoding="utf-8", errors="replace"))
                            total_chars += len(txt.strip())

                    self._send_json(
                        200,
                        {
                            "id": book_id,
                            "meta": meta,
                            "agent_state": agent_state,
                            "stats": {
                                "volumes": len(vols),
                                "total_chapters": sum(v.get("chapter_count", 0) for v in vols),
                                "total_chars": total_chars,
                                **ccounts,
                                "character_states": cstate_count,
                                "open_threads": open_thread_count,
                                "total_threads": len(thread_list),
                            },
                        },
                    )
                    return

                # GET /api/books/<id>/toc
                if len(parts) == 4 and parts[3] == "toc":
                    meta = load_yaml(bpath / "00_meta" / "book.yaml")
                    vols = discover_volumes(bpath, book_id)
                    self._send_json(
                        200,
                        {
                            "id": book_id,
                            "title": meta.get("title") or book_id,
                            "synopsis": meta.get("synopsis") or "",
                            "volumes": [
                                {
                                    "id": v["id"],
                                    "title": v.get("title"),
                                    "kind": v.get("kind"),
                                    "kind_label": v.get("kind_label"),
                                    "order": v.get("order"),
                                    "chapters": [
                                        {
                                            "file": p.name,
                                            "title": chapter_heading(p),
                                            "size": len(strip_front_matter(p.read_text(encoding="utf-8", errors="replace"))),
                                        }
                                        for p in v["chapters"]
                                    ],
                                }
                                for v in vols
                            ],
                        },
                    )
                    return

                # GET /api/books/<id>/chapters/<volume_id>/<filename>
                if len(parts) == 6 and parts[3] == "chapters":
                    volume_id = parts[4]
                    filename = parts[5]
                    if "/" in filename or "\\" in filename or ".." in filename or filename.startswith("."):
                        self._send_json(400, {"error": "bad filename"})
                        return
                    vol = resolve_volume(bpath, book_id, volume_id)
                    if not vol:
                        self._send_json(404, {"error": "volume not found"})
                        return
                    chapter = (vol["dir"] / filename).resolve()
                    if chapter.parent != vol["dir"].resolve() or not chapter.is_file() or chapter.suffix.lower() != ".md":
                        self._send_json(404, {"error": "chapter not found"})
                        return
                    raw = chapter.read_text(encoding="utf-8", errors="replace")
                    front_matter = parse_front_matter(raw)
                    markdown = strip_front_matter(raw)
                    self._send_json(
                        200,
                        {
                            "book_id": book_id,
                            "volume_id": vol["id"],
                            "volume_title": vol.get("title"),
                            "volume_kind": vol.get("kind"),
                            "file": filename,
                            "title": chapter_heading(chapter),
                            "front_matter": front_matter,
                            "markdown": markdown,
                            "chars": len(markdown.strip()),
                            "raw": raw,
                        },
                    )
                    return

                # GET /api/books/<id>/canon
                if len(parts) == 4 and parts[3] == "canon":
                    char_index = load_yaml(bpath / "02_canon" / "characters" / "_index.yaml")
                    characters = [strip_internal_keys(c) for c in load_characters(bpath)]
                    upstream_characters = [
                        {**strip_internal_keys(c), "source_book": c["_source_book"]}
                        for c in load_effective_characters(bpath, include_refs=True)
                        if c.get("_source_book")
                    ]
                    extras = load_extras(bpath)
                    relationships = load_relationships(bpath)
                    lore = load_all_lore(bpath)
                    timeline = load_timeline(bpath)
                    divergence = load_divergence(bpath)
                    canon_refs = load_canon_refs(bpath)

                    self._send_json(
                        200,
                        {
                            "index": char_index,
                            "characters": characters,
                            "upstream_characters": upstream_characters,
                            "extras": extras,
                            "relationships": relationships,
                            "locations": [strip_internal_keys(x) for x in lore["locations"]],
                            "rules": [strip_internal_keys(x) for x in lore["rules"]],
                            "items": [strip_internal_keys(x) for x in lore["items"]],
                            "factions": [strip_internal_keys(x) for x in lore["factions"]],
                            "glossary": [strip_internal_keys(x) for x in lore["glossary"]],
                            "timeline": timeline,
                            "divergence": divergence,
                            "canon_refs": canon_refs,
                        },
                    )
                    return

                # GET /api/books/<id>/continuity
                if len(parts) == 4 and parts[3] == "continuity":
                    vol_arg = qs.get("volume", [None])[0] or None
                    cstates, _ = load_character_states(bpath, volume=vol_arg)
                    threads, _ = load_open_threads(bpath, volume=vol_arg)
                    conflicts, _ = load_conflicts(bpath, volume=vol_arg)

                    self._send_json(
                        200,
                        {
                            "character_states": cstates,
                            "open_threads": threads.get("threads") or [],
                            "threads_meta": {k: v for k, v in threads.items() if k != "threads"},
                            "conflicts": conflicts,
                        },
                    )
                    return

                # GET /api/books/<id>/outline
                if len(parts) == 4 and parts[3] == "outline":
                    outline_dir = bpath / "04_outline"
                    files = []
                    if outline_dir.is_dir():
                        for f in sorted(outline_dir.rglob("*.md")):
                            rel = f.relative_to(outline_dir).as_posix()
                            files.append(
                                {
                                    "file": rel,
                                    "title": f.stem,
                                    "content": f.read_text(encoding="utf-8", errors="replace"),
                                }
                            )
                    self._send_json(200, {"files": files})
                    return

                # GET /api/books/<id>/sessions
                if len(parts) == 4 and parts[3] == "sessions":
                    sessions_dir = bpath / "08_sessions"
                    sessions = []
                    if sessions_dir.is_dir():
                        for f in sorted(sessions_dir.glob("*.md"), reverse=True):
                            if f.name == "TEMPLATE.md":
                                continue
                            sessions.append(
                                {"file": f.name, "content": f.read_text(encoding="utf-8", errors="replace")}
                            )
                    self._send_json(200, {"sessions": sessions})
                    return

                # GET /api/books/<id>/validate
                if len(parts) == 4 and parts[3] == "validate":
                    errors = validate_book(bpath)
                    self._send_json(200, {"ok": len(errors) == 0, "errors": errors})
                    return

                # GET /api/books/<id>/quality
                if len(parts) == 4 and parts[3] == "quality":
                    chapter_arg = qs.get("chapter", [None])[0] or None
                    vol_arg = qs.get("volume", [None])[0] or None
                    try:
                        report = check_quality(bpath, book_id, chapter=chapter_arg, volume=vol_arg)
                    except ValueError as exc:
                        self._send_json(400, {"error": str(exc)})
                        return
                    self._send_json(
                        200,
                        {
                            "ok": report.ok,
                            "volume": report.volume,
                            "chapter_id": report.chapter_id,
                            "kind": report.kind,
                            "source_field": report.source_field,
                            "source": report.source,
                            "chars": report.chars,
                            "words": report.words,
                            "target_min": report.target_min,
                            "target_max": report.target_max,
                            "brief_path": report.brief_path.relative_to(bpath).as_posix() if report.brief_path else None,
                            "session_path": report.session_path.relative_to(bpath).as_posix() if report.session_path else None,
                            "errors": report.errors,
                            "warnings": report.warnings,
                            "formatted": format_quality_report(report),
                        },
                    )
                    return

                # GET /api/books/<id>/check
                if len(parts) == 4 and parts[3] == "check":
                    vol_arg = qs.get("volume", [None])[0] or None
                    win = _safe_int(qs.get("thread_window", [None])[0], DEFAULT_THREAD_WINDOW, lo=1, hi=100)
                    if win is None:
                        self._send_json(400, {"error": "invalid thread_window"})
                        return
                    try:
                        report = check_book(bpath, book_id, volume=vol_arg, thread_window=win)
                    except ValueError as exc:
                        self._send_json(400, {"error": str(exc)})
                        return
                    self._send_json(
                        200,
                        {
                            "ok": report.ok,
                            "volume": report.volume,
                            "allowlist_size": report.allowlist_size,
                            "chapters_scanned": report.chapters_scanned,
                            "latest_chapter": report.latest_chapter,
                            "thread_chapter": report.thread_chapter,
                            "thread_window": report.thread_window,
                            "as_of_chapter": report.as_of_chapter,
                            "threads_checked": report.threads_checked,
                            "evidence_checked": report.evidence_checked,
                            "evidence_verified": report.evidence_verified,
                            "errors": report.errors,
                            "warnings": report.warnings,
                            "formatted": format_check_report(report),
                        },
                    )
                    return

                # GET /api/books/<id>/context
                if len(parts) == 4 and parts[3] == "context":
                    chapter_arg = qs.get("chapter", [None])[0] or None
                    vol_arg = qs.get("volume", [None])[0] or None
                    kind_arg = qs.get("kind", ["auto"])[0] or "auto"
                    if kind_arg not in {"auto", "continue", "rewrite", "dialogue"}:
                        self._send_json(400, {"error": f"invalid kind: {kind_arg}"})
                        return
                    max_chars_arg = _safe_int(qs.get("max_chars", [None])[0], DEFAULT_MAX_CHARS, lo=0, hi=500_000)
                    if max_chars_arg is None:
                        self._send_json(400, {"error": "invalid max_chars"})
                        return
                    raw_chars = qs.get("characters", [None])[0] or ""
                    pinned_chars = [c.strip() for c in raw_chars.split(",") if c.strip()] or None
                    scene_arg = qs.get("scene", [None])[0] or None
                    try:
                        pack, warnings = assemble_context(
                            bpath,
                            book_id,
                            chapter=chapter_arg,
                            volume=vol_arg,
                            kind=kind_arg,
                            max_chars=max_chars_arg,
                            characters=pinned_chars,
                            scene=scene_arg,
                        )
                    except ValueError as exc:
                        self._send_json(400, {"error": str(exc)})
                        return
                    self._send_json(
                        200,
                        {
                            "pack": pack,
                            "warnings": warnings,
                            "chars": len(pack),
                            "lines": pack.count("\n"),
                        },
                    )
                    return

            self._send_json(404, {"error": "unknown api endpoint"})

        def _api_post(self, path: str, qs: dict, body: dict) -> None:
            parts = path.strip("/").split("/")

            # POST /api/books (create new book)
            if path == "/api/books":
                book_id = str(body.get("id") or "").strip()
                title = str(body.get("title") or "").strip()
                presets = body.get("presets")
                extends = body.get("extends")
                fandom = body.get("fandom")
                au_premise = body.get("au_premise")
                if not book_id:
                    self._send_json(400, {"error": "id is required"})
                    return
                try:
                    dest = create_book(
                        root,
                        book_id,
                        title or book_id,
                        presets=presets if isinstance(presets, list) else ([presets] if isinstance(presets, str) and presets.strip() else None),
                        extends=extends if isinstance(extends, list) else ([extends] if isinstance(extends, str) and extends.strip() else None),
                        fandom=str(fandom).strip() if fandom else None,
                        au_premise=str(au_premise).strip() if au_premise else None,
                    )
                    self._send_json(200, {"ok": True, "id": book_id, "title": title or book_id, "path": str(dest)})
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                return

            # POST /api/books/<id>/export/epub
            if len(parts) == 5 and parts[0] == "api" and parts[1] == "books" and parts[3] == "export" and parts[4] == "epub":
                book_id = parts[2]
                bpath = self._require_book_or_error(book_id)
                if bpath is None:
                    return
                vol_id = str(body.get("volume") or qs.get("volume", ["original"])[0])
                try:
                    out = export_epub(bpath, book_id, vol_id)
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "volume": vol_id,
                            "filename": out.name,
                            "download_url": f"/api/download/{book_id}/epub/{vol_id}",
                        },
                    )
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                return

            # POST /api/books/<id>/export/st
            if len(parts) == 5 and parts[0] == "api" and parts[1] == "books" and parts[3] == "export" and parts[4] == "st":
                book_id = parts[2]
                bpath = self._require_book_or_error(book_id)
                if bpath is None:
                    return
                try:
                    files = export_st(bpath, book_id)
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "files": [f.name for f in files],
                            "lore_url": f"/api/download/{book_id}/st/lore",
                            "writer_url": f"/api/download/{book_id}/st/writer",
                        },
                    )
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                return

            self._send_json(404, {"error": "unknown api endpoint"})

    return Handler


def serve(
    root: Path,
    host: str = "127.0.0.1",
    port: int = 8765,
    open_browser: bool = False,
    *,
    read_only: bool = False,
) -> None:
    handler = build_handler(root, read_only=read_only)
    httpd = ThreadingHTTPServer((host, port), handler)
    url = f"http://{host}:{port}/"
    mode = "read-only" if read_only else "read-write (local)"
    print(f"Palimpsest Workbench  {url}")
    print(f"root                  {root}")
    print(f"mode                  {mode}")
    print("ctrl-c to stop")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")
    finally:
        httpd.server_close()
