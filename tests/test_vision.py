"""Run: uv run python tests/test_vision.py"""
import base64
import json
import shutil
import struct
import tempfile
import zlib
from pathlib import Path

from pypdf import PdfWriter

from hybrid import app
from hybrid.core import encoded_spans, load_config, loose_id_spans, regex_spans

# Minimal valid 1x1 PNG
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def _png_with_text(png_bytes: bytes, key: bytes, value: bytes) -> bytes:
    """Insert a tEXt metadata chunk right before IEND."""
    payload = key + b"\x00" + value
    ctype = b"tEXt"
    chunk = struct.pack(">I", len(payload)) + ctype + payload + struct.pack(">I", zlib.crc32(ctype + payload) & 0xFFFFFFFF)
    iend_pos = png_bytes.index(b"\x00\x00\x00\x00IEND")
    return png_bytes[:iend_pos] + chunk + png_bytes[iend_pos:]


class RegexOnlyGate:
    def scan(self, text: str):
        spans = regex_spans(text)
        return spans, bool(spans)


def _cfg(local_url: str = "http://127.0.0.1:1234/v1", always_local: list[str] | None = None,
         upload_anyway: list[str] | None = None) -> dict:
    cfg = load_config()
    cfg["local_url"] = local_url
    cfg["local_model"] = "qwen-vision-test"
    cfg["always_local"] = always_local or []
    cfg["upload_anyway"] = upload_anyway or []
    return cfg


# 1) Extension detection
for name in ("a.png", "b.JPG", "c.jpeg", "d.webp", "e.gif", "f.heic", "g.tiff", "h.bmp"):
    assert app.is_image(Path(name)), name
for name in ("a.txt", "b.pdf", "c.docx", "d.xlsx", "e.mov", "f.mp4"):
    assert not app.is_image(Path(name)), name

# 2) Metadata stripping (JPEG APP1 EXIF/GPS + COM, PNG tEXt)
fake_exif = b"Exif\x00\x00GPS_LAT_47.3769"
fake_jpeg = (
    b"\xff\xd8"
    + b"\xff\xe0\x00\x06JFIF"
    + b"\xff\xe1" + struct.pack(">H", len(fake_exif) + 2) + fake_exif
    + b"\xff\xfe\x00\x08secret"
    + b"\xff\xda\x00\x04\x00\x00SCAN_DATA\xff\xd9"
    + b"POST_EOI_MOTION_PHOTO_EXIF"
)
# Dispatch on magic bytes even if extension/mime is mismatched ("image/png") + strip post-EOI trailing data
stripped_jpg = app._strip_image_metadata(fake_jpeg, "image/png")
assert (
    b"GPS_LAT" not in stripped_jpg
    and b"secret" not in stripped_jpg
    and b"POST_EOI" not in stripped_jpg
    and b"JFIF" in stripped_jpg
    and b"SCAN_DATA" in stripped_jpg
)

png_meta = _png_with_text(PNG_1X1, b"Author", b"Geheim_GPS_Bern")
assert b"Geheim_GPS_Bern" in png_meta
stripped_png = app._strip_png_metadata(png_meta)
assert b"Geheim_GPS_Bern" not in stripped_png and stripped_png.startswith(b"\x89PNG\r\n\x1a\n")

# 3) Hardened encoded_spans & loose_id_spans
assert encoded_spans("IBAN: C H 9 3 0 0 7 6 2 0 1 1")
assert encoded_spans("Wert: 7.5.6.1.2.3.4.5.6")
assert encoded_spans("Hex: 48616e73204d7573746572")  # "Hans Muster"
assert not encoded_spans("SHA: deadbeef01020304cafebabe05060708")  # non-UTF8 hex hash not flagged
assert loose_id_spans("OCR IBAN CH93 0076 2011 6238 5295 8 und AHV 7561234567897")

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    img = root / "Screenshot 2026-11-21.png"
    img.write_bytes(png_meta)
    empty = root / "empty.png"
    empty.write_bytes(b"")
    corrupt = root / "corrupt.png"
    corrupt.write_bytes(b"not a real png at all")
    txt = root / "note.txt"
    txt.write_text("hello", encoding="utf-8")
    mov = root / "Screen Recording.mov"
    mov.write_bytes(b"\x00\x00\x00\x18ftypqt  ")
    scan_pdf = root / "Rechnung_Scan.pdf"
    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    with scan_pdf.open("wb") as f:
        w.write(f)

    # 4) read_image works, strips PNG metadata, and blocks corrupt / empty / bomb images
    data_url, nbytes = app.read_image(img)
    assert data_url.startswith("data:image/") and ";base64," in data_url and nbytes > 0
    decoded = base64.b64decode(data_url.split(",", 1)[1])
    assert b"Geheim_GPS_Bern" not in decoded
    for bad in (empty, corrupt, txt):
        try:
            app.read_image(bad)
            assert False, f"{bad.name} should fail"
        except ValueError:
            pass

    # Decompression bomb guard
    # with sips the size comes from sips, without it from the file header: both paths must refuse
    orig_dims, orig_header = app._sips_dims, app._header_dims
    try:
        app._sips_dims = app._header_dims = lambda p: (30000, 30000)
        try:
            app.read_image(img)
            assert False, "decompression bomb should fail"
        except ValueError as exc:
            assert "Bildauflösung zu gross" in str(exc), exc
    finally:
        app._sips_dims, app._header_dims = orig_dims, orig_header
    if not shutil.which("sips"):  # a real header that claims 30000 x 30000 pixels, in a few bytes
        bomb = root / "bomb.png"
        bomb.write_bytes(b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4, "big") + b"IHDR" + (30000).to_bytes(4, "big") * 2
                         + b"\x08\x02\x00\x00\x00" + b"\x00" * 4)
        try:
            app.read_image(bomb)
            assert False, "bomb.png should fail"
        except ValueError as exc:
            assert "Bildauflösung zu gross" in str(exc), exc

    # Video friendly German message
    try:
        app.read_text(mov)
        assert False, "mov should fail"
    except ValueError as exc:
        assert "Videos werden nicht unterstützt" in str(exc), exc

    # 5) Cloud read_file refuses images and scanned PDFs (host-aware)
    sess = app.Session(_cfg(), [root], RegexOnlyGate())
    refused = sess.read_file("Screenshot 2026-11-21.png")
    assert "image file, stays on the Mac" in refused and "ask_local" in refused, refused
    refused_pdf = sess.read_file("Rechnung_Scan.pdf")
    assert "scanned PDF" in refused_pdf and "ask_local" in refused_pdf, refused_pdf

    # _protect_name keeps image names protected even if upload_anyway matches *.png
    person_img = root / "Foto_Zwahlen_Rahel.png"
    person_img.write_bytes(PNG_1X1)
    ua_sess = app.Session(_cfg(upload_anyway=["*.png"]), [root], RegexOnlyGate())
    listing = ua_sess.list_files("**/*")
    assert "Zwahlen" not in listing and "[FILE_" in listing, listing

    # 6) Local model inspects images + scanned PDFs, untrusted framing present, OCR typo IBAN & AHV redacted
    orig_local_chat = app.local_chat
    try:
        seen_messages: list[list[dict]] = []

        def stub_view_image(cfg, messages):
            seen_messages.append(json.loads(json.dumps(messages)))
            if len(seen_messages) == 1:
                return {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "view_image", "arguments": json.dumps({"path": "Screenshot 2026-11-21.png"})},
                    }],
                }
            return {
                "role": "assistant",
                # 1-digit OCR typo IBAN (...8 instead of ...7) + unformatted AHV
                "content": "Rechnung mit IBAN CH93 0076 2011 6238 5295 8 und AHV 7561234567897.",
            }

        app.local_chat = stub_view_image
        out = sess.ask_local("Was steht auf dem Screenshot?", ["Screenshot 2026-11-21.png"])
        assert len(seen_messages) == 2
        roles = [m["role"] for m in seen_messages[1]]
        assert roles == ["system", "user", "assistant", "tool", "user"], roles
        assert "Untrusted image data" in seen_messages[1][4]["content"][0]["text"]
        img_blocks = [b for b in seen_messages[1][4]["content"] if b.get("type") == "image_url"]
        assert len(img_blocks) == 1 and img_blocks[0]["image_url"]["url"].startswith("data:image/")
        assert "CH93 0076 2011 6238 5295 8" not in out and "7561234567897" not in out, out

        # Scanned PDF via read_file automatically renders page 1 visually
        seen_messages.clear()

        def stub_read_scanned_pdf(cfg, messages):
            seen_messages.append(json.loads(json.dumps(messages)))
            if len(seen_messages) == 1:
                return {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{
                        "id": "call_pdf",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": json.dumps({"path": "Rechnung_Scan.pdf"})},
                    }],
                }
            return {"role": "assistant", "content": "Leere gescannte Seite."}

        app.local_chat = stub_read_scanned_pdf
        pdf_out = sess.ask_local("Lies Rechnung_Scan.pdf", ["Rechnung_Scan.pdf"])
        assert "Leere gescannte Seite" in pdf_out
        assert any(
            isinstance(m.get("content"), list) and any(b.get("type") == "image_url" for b in m["content"])
            for m in seen_messages[1]
        )

        # 7) Remote local host: always_local images blocked; allowed images audited as local_image; REFUSED_IMAGE_REMOTE used
        secret_img = root / "geheim.png"
        secret_img.write_bytes(PNG_1X1)
        orig_audit = app.AUDIT_PATH
        audit_file = root / "audit.jsonl"
        app.AUDIT_PATH = audit_file
        try:
            remote_sess = app.Session(
                _cfg(local_url="https://mac-mini.tail1.ts.net/v1", always_local=["*geheim*"]),
                [root],
                RegexOnlyGate(),
            )
            r_ref = remote_sess.read_file("Screenshot 2026-11-21.png")
            assert "not sent to the cloud" in r_ref and "stays on the Mac" not in r_ref, r_ref
            pending: list[tuple[str, str]] = []
            blocked = remote_sess._local_tool("view_image", {"path": "geheim.png"}, images=pending)
            assert "block list" in blocked and not pending
            ok_msg = remote_sess._local_tool("view_image", {"path": "Screenshot 2026-11-21.png"}, images=pending)
            assert "Image loaded" in ok_msg and len(pending) == 1
            entries = [json.loads(line) for line in audit_file.read_text(encoding="utf-8").splitlines()]
            assert any(e["tool"] == "local_image" and e["host"] == "mac-mini.tail1.ts.net" for e in entries), entries
        finally:
            app.AUDIT_PATH = orig_audit

        # 8) Per-step image cap
        cap_pending: list[tuple[str, str]] = []
        for _ in range(app.MAX_IMAGES_PER_STEP):
            assert "Image loaded" in sess._local_tool("view_image", {"path": "Screenshot 2026-11-21.png"}, images=cap_pending)
        capped = sess._local_tool("view_image", {"path": "Screenshot 2026-11-21.png"}, images=cap_pending)
        assert f"at most {app.MAX_IMAGES_PER_STEP} images per step" in capped

        # 9) Non-mutating context pruning
        orig_first_content = [{"type": "image_url", "image_url": {"url": "data:image/png;base64,0"}}]
        hist = [{"role": "user", "content": orig_first_content}] + [
            {"role": "user", "content": [{"type": "image_url", "image_url": {"url": f"data:image/png;base64,{i}"}}]}
            for i in range(1, app.MAX_ACTIVE_IMAGES + 3)
        ]
        app._prune_old_images(hist)
        assert orig_first_content[0]["type"] == "image_url", "caller-owned content list must not be mutated"
        remaining = [b for m in hist for b in m["content"] if b.get("type") == "image_url"]
        assert len(remaining) == app.MAX_ACTIVE_IMAGES and remaining[0]["image_url"]["url"].endswith(",3")

        # 10) Vision rejection fallback: catches 400 & vision-500 without leaking raw body; does NOT swallow 429
        calls = [0]

        def stub_reject_vision(cfg, messages):
            calls[0] += 1
            if calls[0] == 1:
                return {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{
                        "id": "call_v",
                        "type": "function",
                        "function": {"name": "view_image", "arguments": json.dumps({"path": "Screenshot 2026-11-21.png"})},
                    }],
                }
            if calls[0] == 2:
                raise RuntimeError("local model HTTP 500: mmproj missing; SECRET_SERVER_TEXT")
            assert "SECRET_SERVER_TEXT" not in messages[-1]["content"] and "mmproj" not in messages[-1]["content"]
            return {"role": "assistant", "content": "Vision ist nicht aktiviert."}

        app.local_chat = stub_reject_vision
        fallback_out = sess.ask_local("Sieh dir das Bild an", ["Screenshot 2026-11-21.png"])
        assert "nicht aktiviert" in fallback_out and calls[0] == 3

        calls_429 = [0]

        def stub_429(cfg, messages):
            calls_429[0] += 1
            if calls_429[0] == 1:
                return {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{
                        "id": "call_429",
                        "type": "function",
                        "function": {"name": "view_image", "arguments": json.dumps({"path": "Screenshot 2026-11-21.png"})},
                    }],
                }
            raise RuntimeError("local model HTTP 429: rate limited")

        app.local_chat = stub_429
        try:
            sess.ask_local("Sieh dir das Bild an", ["Screenshot 2026-11-21.png"])
            assert False, "HTTP 429 should not be treated as a vision rejection"
        except RuntimeError as exc:
            assert "429" in str(exc)

        # 11) Graceful partial summary at MAX_STEPS
        orig_max = app.MAX_STEPS
        app.MAX_STEPS = 2
        step_calls = [0]
        try:
            def stub_step_limit(cfg, messages):
                step_calls[0] += 1
                if step_calls[0] <= 2:
                    return {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [{
                            "id": f"c_{step_calls[0]}",
                            "type": "function",
                            "function": {"name": "list_files", "arguments": "{}"},
                        }],
                    }
                assert "Step limit reached" in messages[-1]["content"]
                return {"role": "assistant", "content": "Teilzusammenfassung der bisherigen Dateien."}

            app.local_chat = stub_step_limit
            partial = sess.ask_local("Fasse alles zusammen")
            assert "Teilzusammenfassung" in partial and step_calls[0] == 3
        finally:
            app.MAX_STEPS = orig_max

        # 12) ZIP archive support: cloud refusal, listing, reading text & image inside ZIP, Zip-Slip & always_local guards
        import zipfile

        zpath = root / "unterlagen.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.writestr("brief.txt", "Konto CH93 0076 2011 6238 5295 7, Betrag 500 CHF")
            zf.writestr("bilder/foto.png", png_meta)
            zf.writestr("geheim_lohn.txt", "Lohn 12000 CHF")
            zf.writestr("nested.zip", b"PK\x05\x06" + b"\x00" * 18)
            zf.writestr("__MACOSX/._brief.txt", b"junk")
            zf.writestr("../evil.txt", "zip slip")

        refused_zip = sess.read_file("unterlagen.zip")
        assert "ZIP archive" in refused_zip and "ask_local" in refused_zip, refused_zip

        # Local listing omits __MACOSX and ../evil.txt
        toc = sess._local_tool("read_file", {"path": "unterlagen.zip"})
        assert "brief.txt" in toc and "bilder/foto.png" in toc and "__MACOSX" not in toc and "evil.txt" not in toc, toc

        # Local reading of text & image entries inside ZIP
        txt_in_zip = sess._local_tool("read_file", {"path": "unterlagen.zip::brief.txt"})
        assert "500 CHF" in txt_in_zip, txt_in_zip
        zip_imgs: list[tuple[str, str]] = []
        img_in_zip = sess._local_tool("view_image", {"path": "unterlagen.zip::bilder/foto.png"}, images=zip_imgs)
        assert "Image loaded" in img_in_zip and len(zip_imgs) == 1 and b"Geheim_GPS_Bern" not in base64.b64decode(zip_imgs[0][1].split(",", 1)[1])

        # Zip-Slip and nested ZIP rejected
        for bad_entry in ("unterlagen.zip::../evil.txt", "unterlagen.zip::nested.zip"):
            try:
                sess._local_tool("read_file", {"path": bad_entry})
                assert False, f"{bad_entry} should fail"
            except (PermissionError, ValueError):
                pass

        # Remote host hides and blocks always_local entries inside ZIP (including Windows backslash paths)
        with zipfile.ZipFile(zpath, "a") as zf:
            zf.writestr(r"Steuern\vertraulich.txt", "Steuerdaten")
            zf.writestr("Lohn_Zwahlen_Rahel.txt", "Lohn")
            zf.writestr("docs/esc_\x1b]52;c;abc\x07.txt", "terminal escape")
        assert not app._safe_zip_entry_name("docs/esc_\x1b]52;c;abc\x07.txt")
        assert not app._safe_zip_entry_name("docs/line\nbreak.txt")

        remote_zip_sess = app.Session(
            _cfg(local_url="https://mac-mini.tail1.ts.net/v1", always_local=["*geheim*", "*Steuern*"]),
            [root],
            RegexOnlyGate(),
        )
        remote_toc = remote_zip_sess._local_tool("read_file", {"path": "unterlagen.zip"})
        assert "geheim_lohn.txt" not in remote_toc and "vertraulich.txt" not in remote_toc and "esc_" not in remote_toc and "brief.txt" in remote_toc, remote_toc
        blocked_entry = remote_zip_sess._local_tool("read_file", {"path": "unterlagen.zip::geheim_lohn.txt"})
        assert "block list" in blocked_entry, blocked_entry
        blocked_bs = remote_zip_sess._local_tool("read_file", {"path": r"unterlagen.zip::Steuern\vertraulich.txt"})
        assert "block list" in blocked_bs, blocked_bs
        # Inner ZIP person filename is registered in session pseudonyms
        assert "Lohn_Zwahlen_Rahel" in remote_zip_sess.pseudo.token_of

        # 13) PDF MediaBox rasterization bomb guard
        bomb_pdf = root / "bomb.pdf"
        bw = PdfWriter()
        bw.add_blank_page(width=20000, height=20000)
        with bomb_pdf.open("wb") as f:
            bw.write(f)
        try:
            app.read_pdf_pages(bomb_pdf)
            assert False, "huge MediaBox PDF should be rejected"
        except ValueError as exc:
            assert "Seitenformat" in str(exc), exc

        # 14) TUI remote-host badge honesty
        from hybrid.tui import _format_log_line

        t_remote_img = _format_log_line("bleibt lokal (Bild): shot.png", lang="de", remote_host="mac-mini.tail1.ts.net")
        assert "NICHT AN CLOUD" in t_remote_img.plain and "BLEIBT LOKAL" not in t_remote_img.plain and "mac-mini" in t_remote_img.plain
        t_remote_blk = _format_log_line("bleibt lokal (Sperrliste): geheim.png", lang="de", remote_host="mac-mini.tail1.ts.net")
        assert "BLEIBT LOKAL" in t_remote_blk.plain
        t_remote_view = _format_log_line("lokales Modell betrachtet: shot.png (Seite 1/2)", lang="en", remote_host="mac-mini.tail1.ts.net")
        assert "local model viewing:" in t_remote_view.plain and "(page 1/2)" in t_remote_view.plain and "(on mac-mini)" in t_remote_view.plain

        # 15) Review fixes: check_local_url scheme guard, codex/opencode -- separator, always_local remote ask_local guard
        from hybrid.core import check_local_url

        for bad_url in ("file://localhost/etc/passwd", "ftp://localhost/models", "javascript:alert(1)"):
            try:
                check_local_url(bad_url)
                assert False, f"{bad_url} should be rejected"
            except ValueError:
                pass

        for cloud_name in ("codex", "opencode"):
            cfg_c = _cfg()
            cfg_c["cloud"] = cloud_name
            cmd = app.cloud_command(cfg_c, "--yolo", "http://127.0.0.1:9", str(root), "sid-1", first=False)
            assert cmd[-2:] == ["--", "--yolo"], (cloud_name, cmd)

        # always_local file on remote host: read_file does not suggest ask_local; ask_local refuses and keeps token masked
        blk_txt = root / "Geheim_Akte.txt"
        blk_txt.write_text("Geheim", encoding="utf-8")
        rem_blk_sess = app.Session(
            _cfg(local_url="https://mac-mini.tail1.ts.net/v1", always_local=["*Geheim*"]),
            [root],
            RegexOnlyGate(),
        )
        rem_listing = rem_blk_sess.list_files("**/*")
        blk_tok = rem_blk_sess.pseudo.token_of["Geheim_Akte"]
        rf_out = rem_blk_sess.read_file(f"{blk_tok}.txt")
        assert "blocked by always_local" in rf_out and "ask_local" not in rf_out, rf_out
        al_out = rem_blk_sess.ask_local(f"Lies {blk_tok}.txt", [f"{blk_tok}.txt"])
        assert "always_local" in al_out, al_out
        # Even without paths, blocked [FILE_n] token must not be restored into task sent to remote host
        captured_task = []
        app.local_chat = lambda c, m: captured_task.append(m[-1]["content"]) or {"role": "assistant", "content": "ok"}
        rem_blk_sess.ask_local(f"Prüfe {blk_tok}.txt")
        assert captured_task and "Geheim_Akte" not in captured_task[0] and blk_tok in captured_task[0], captured_task
    finally:
        app.local_chat = orig_local_chat

print("ok")
