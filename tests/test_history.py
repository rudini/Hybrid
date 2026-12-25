"""Run: uv run python tests/test_history.py"""
import os
import stat
import tempfile
from pathlib import Path

from veilo import app, history
from veilo.core import load_config, regex_spans
from veilo.runner import SessionRunner

app.missing_cloud_cli = lambda cfg: ""  # the cloud is a stand-in here: no real CLI needed


class RegexOnlyGate:
    def scan(self, text: str):
        spans = regex_spans(text)
        return spans, bool(spans)


# private_terms: replaced wherever they show up (any case or separators), also after a session reset
with tempfile.TemporaryDirectory() as tmp:
    terms_sess = app.Session({**load_config(), "private_terms": ["Projekt  Falke"]}, [Path(tmp).resolve()], RegexOnlyGate())
    for _ in range(2):
        out, n = terms_sess._redact("Stand projekt-falke und Projekt Falke.", [], "Test")
        assert "alke" not in out and n == 2 and terms_sess.pseudo.restore(out).count("Projekt Falke") == 2, out
        terms_sess.pseudo = app.Pseudonyms()  # what SessionRunner.reset_session does
    # upload_anyway: not scanned, but the terms are still replaced
    (Path(tmp) / "frei.txt").write_text("Bericht Projekt Falke")
    terms_sess.cfg["upload_anyway"] = ["frei.txt"]
    assert terms_sess.read_file("frei.txt").startswith("Bericht [PII_")
    # private_terms edge cases: umlauts (NFC + macOS NFD), special chars, word-boundary vs substring
    edge_sess = app.Session({**load_config(), "private_terms": ["Müller & Söhne", "Falke"]}, [Path(tmp).resolve()], RegexOnlyGate())
    out_u, n_u = edge_sess._redact("Rechnung Mu\u0308ller & So\u0308hne, Falke_2026, aber Falkenauge bleibt.", [], "Test")
    assert "ller" not in out_u and "Falke_2026" not in out_u and "Falkenauge" in out_u and n_u == 2, out_u
    # scan_file caches spans, not redacted output, so newly added private_terms apply on re-read
    (Path(tmp) / "memo.txt").write_text("Notiz zu Projekt Adler.")
    out1, n1, _ = edge_sess.scan_file(Path(tmp) / "memo.txt", "Notiz zu Projekt Adler.")
    assert "Adler" in out1 and n1 == 0
    edge_sess.cfg["private_terms"] = [*edge_sess.cfg["private_terms"], "Projekt Adler"]
    out2, n2, _ = edge_sess.scan_file(Path(tmp) / "memo.txt", "Notiz zu Projekt Adler.")
    assert "Adler" not in out2 and n2 == 1, (out2, n2)
    # redact_prompt protects NFD umlaut filenames (macOS APFS)
    (Path(tmp) / "Mu\u0308ller.txt").write_text("AHV 756.9217.0769.85")
    rp = edge_sess.redact_prompt("Prüfe Müller.txt bitte")
    assert "Müller" not in rp and "[FILE_" in rp, rp


with tempfile.TemporaryDirectory() as tmp:
    tmp_path = Path(tmp).resolve()
    orig_dir = history.HISTORY_DIR
    history.HISTORY_DIR = tmp_path / "conversations"
    try:
        # 1) Reject invalid/traversal conversation IDs
        for bad in ("../evil", "short", "has space here", "bad/slash"):
            assert history.save_turn(bad, "q", "a") is None
            assert history.load_conversation(bad) is None
            assert history.delete_conversation(bad) is False

        # 2) Save turn, strip private-use marks, enforce 0o700 dir and 0o600 file
        cid = "conv-12345678"
        saved = history.save_turn(cid, "Wie hoch ist mein Lohn?", "Der Lohn ist \ue000[PII_1]\ue0028500 CHF\ue001.", local_only=True)
        assert saved and saved["turns"][0]["answer"] == "Der Lohn ist 8500 CHF."
        d_mode = stat.S_IMODE(history.history_dir().stat().st_mode)
        f_mode = stat.S_IMODE((history.history_dir() / f"{cid}.json").stat().st_mode)
        assert d_mode == 0o700, oct(d_mode)
        assert f_mode == 0o600, oct(f_mode)

        # 3) Append second turn, list newest first, load, delete, clear
        history.save_turn(cid, "Und die Ferien?", "25 Tage.", local_only=True)
        cid2 = "conv-87654321"
        history.save_turn(cid2, "Wetter heute?", "Sonnig.", local_only=False, cloud="claude")
        items = history.list_conversations()
        assert len(items) == 2 and {i["id"] for i in items} == {cid, cid2}
        loaded = history.load_conversation(cid)
        assert loaded and len(loaded["turns"]) == 2

        assert history.delete_conversation(cid2) is True
        assert history.load_conversation(cid2) is None
        assert history.clear_history() == 1
        assert history.list_conversations() == []

        # 4) SessionRunner auto-saves local turn and resumes context after restart (new SessionRunner)
        cfg = load_config()
        cfg["save_history"] = cfg["save_private_history"] = True  # the user's own settings must not decide this test
        cfg["cloud_model"] = ""
        cfg["local_url"] = "http://127.0.0.1:1234/v1"
        cfg["local_model"] = "qwen-test"
        sess = app.Session(cfg, [tmp_path], RegexOnlyGate())
        orig_chat = app.local_chat
        seen_msgs: list[list[dict]] = []
        try:
            def stub_chat(c, msgs):
                seen_msgs.append(list(msgs))
                return {"role": "assistant", "content": f"Antwort #{len(seen_msgs)}"}

            app.local_chat = stub_chat
            r1 = SessionRunner(cfg, sess, RegexOnlyGate(), "http://127.0.0.1:9", str(tmp_path))
            with r1:
                q = r1.start_turn("Erste Frage", "session-abcdef01", local=True)
                while q.get() is not None:
                    pass
            # Verify persisted
            persisted = history.load_conversation("session-abcdef01")
            assert persisted and len(persisted["turns"]) == 1 and persisted["turns"][0]["answer"] == "Antwort #1"

            # Simulate app restart with fresh SessionRunner -> must seed prior turn into local_msgs
            r2 = SessionRunner(cfg, sess, RegexOnlyGate(), "http://127.0.0.1:9", str(tmp_path))
            with r2:
                q2 = r2.start_turn("Zweite Frage", "session-abcdef01", local=True)
                while q2.get() is not None:
                    pass
            assert len(seen_msgs) == 2
            roles = [m["role"] for m in seen_msgs[1]]
            assert roles == ["system", "user", "assistant", "user"], roles
            assert seen_msgs[1][1]["content"] == "Erste Frage"
            assert seen_msgs[1][2]["content"] == "Antwort #1"
            assert seen_msgs[1][3]["content"] == "Zweite Frage"
            persisted2 = history.load_conversation("session-abcdef01")
            assert persisted2 and len(persisted2["turns"]) == 2

            # 5) Switching to the cloud in the same conversation: private-mode turns are not in the recap,
            #    and a recap of earlier cloud turns locks WebFetch (their answers may hold file contents)
            orig_cmd, orig_audit = app.cloud_command, app.AUDIT_PATH
            app.AUDIT_PATH = tmp_path / "audit.jsonl"
            sent: list[tuple[str, bool]] = []
            app.cloud_command = lambda cfg, prompt, url, wd, sid, first, lock=None: \
                sent.append((prompt, bool(lock and lock.exists()))) or ["sh", "-c", "printf Wolke"]
            try:
                r3 = SessionRunner(cfg, sess, RegexOnlyGate(), "http://127.0.0.1:9", str(tmp_path))
                with r3:
                    q3 = r3.start_turn("Dritte Frage", "session-abcdef01")
                    while q3.get() is not None:
                        pass
                assert sent[-1] == ("Dritte Frage", False), sent[-1]  # nothing of "Erste Frage"/"Antwort #1"
                r4 = SessionRunner(cfg, sess, RegexOnlyGate(), "http://127.0.0.1:9", str(tmp_path))
                with r4:
                    q4 = r4.start_turn("Vierte Frage", "session-abcdef01")
                    while q4.get() is not None:
                        pass
                recap, locked = sent[-1]
                assert "Dritte Frage" in recap and "Wolke" in recap and "Erste Frage" not in recap and "Antwort #" not in recap, recap
                assert locked, "a resumed conversation must not fetch web pages"

                # 6) Resume with a gate that finds nothing (worst case): values the conversation replaced before are
                #    known again from its file, so they go out as placeholders; turns sent to another cloud stay here
                class BlindGate:
                    def scan(self, text):
                        return [], False
                long_tail = "x" * 880  # pushes the IBAN across the cut: it must be replaced before the cut, not after
                history.save_turn("session-resume01", "Lohn von Rahel Zwahlen?", long_tail + " CH93 0076 2011 6238 5295 7",
                                  cloud=cfg["cloud"], known=[["PERSON", "Rahel Zwahlen"], ["ACCOUNT", "CH93 0076 2011 6238 5295 7"],
                                                             ["FILE", "Lohn_Zwahlen_Rahel"]])
                history.save_turn("session-resume01", "Für die andere Cloud", "GEHEIM-ANDERE-CLOUD", cloud="nicht-" + cfg["cloud"])
                blind = app.Session(cfg, [tmp_path], BlindGate())
                r5 = SessionRunner(cfg, blind, BlindGate(), "http://127.0.0.1:9", str(tmp_path))
                with r5:
                    q5 = r5.start_turn("Und Lohn_Zwahlen_Rahel.pdf?", "session-resume01")
                    events = []
                    while (ev := q5.get()) is not None:
                        events.append(ev)
                out_prompt = sent[-1][0]
                for leak in ("Zwahlen", "Rahel", "CH93", "6238", "GEHEIM-ANDERE-CLOUD"):
                    assert leak not in out_prompt, (leak, out_prompt)
                assert "[PERSON_1]" in out_prompt and "[FILE_1].pdf" in out_prompt, out_prompt
                labels = [i["label"] for e in events if e["type"] == "outbox" for i in e["items"]]
                assert "Kontext aus dem gespeicherten Gespräch" in labels, labels  # the user sees the recap as its own entry
                # 7) saving can be turned off
                r6 = SessionRunner(cfg | {"save_history": False}, blind, BlindGate(), "http://127.0.0.1:9", str(tmp_path))
                with r6:
                    q6 = r6.start_turn("Nicht speichern", "session-nosave01")
                    while q6.get() is not None:
                        pass
                assert history.load_conversation("session-nosave01") is None
                # 8) Private-mode turns are kept only on request; context goes back only to the same service AND model
                r7 = SessionRunner(cfg | {"save_private_history": False}, sess, RegexOnlyGate(), "http://127.0.0.1:9", str(tmp_path))
                with r7:
                    q7 = r7.start_turn("Privat, nicht speichern", "session-private1", local=True)
                    while q7.get() is not None:
                        pass
                assert history.load_conversation("session-private1") is None
                history.save_turn("session-model001", "Frage an Anbieter A", "ANTWORT-ANBIETER-A", cloud=cfg["cloud"], model="providerA/x")
                r8 = SessionRunner(cfg | {"cloud_model": "providerB/y"}, blind, BlindGate(), "http://127.0.0.1:9", str(tmp_path))
                with r8:
                    q8 = r8.start_turn("Weiter bei Anbieter B", "session-model001")
                    while q8.get() is not None:
                        pass
                assert "ANTWORT-ANBIETER-A" not in sent[-1][0], sent[-1][0]

                # S1 regression: always_local filename stems stay redacted & blocked across conversation resume
                al_dir = tmp_path / "al_resume"
                al_dir.mkdir()
                al_file = al_dir / "zurbuchen_lohn.pdf"
                al_file.write_text("Geheim", encoding="utf-8")
                cfg_al = {**cfg, "always_local": [str(al_dir / "*")]}
                s_al1 = app.Session(cfg_al, [al_dir], BlindGate())
                s_al1.redact_prompt("Prüfe zurbuchen_lohn.pdf")
                assert s_al1._blocked_tokens, "expected always_local token to be blocked"
                r_al1 = SessionRunner(cfg_al, s_al1, BlindGate(), "http://127.0.0.1:9", str(tmp_path))
                with r_al1:
                    q_al1 = r_al1.start_turn("Prüfe zurbuchen_lohn.pdf", "session-al000001")
                    while q_al1.get() is not None:
                        pass
                saved_al = history.load_conversation("session-al000001")
                assert saved_al and saved_al.get("known_blocked"), saved_al
                s_al2 = app.Session(cfg_al, [al_dir], BlindGate())
                r_al2 = SessionRunner(cfg_al, s_al2, BlindGate(), "http://127.0.0.1:9", str(tmp_path))
                with r_al2:
                    q_al2 = r_al2.start_turn("Was stand da drin?", "session-al000001")
                    while q_al2.get() is not None:
                        pass
                assert "zurbuchen_lohn" not in sent[-1][0], f"always_local filename leaked on resume: {sent[-1][0]}"
                assert s_al2._blocked_tokens, "blocked tokens should be restored on resume"

                # B15 regression: reset_session clears _pre_registered
                s_al2._pre_registered.add("[PII_99]")
                r_al2.reset_session()
                assert not s_al2._pre_registered
            finally:
                app.cloud_command, app.AUDIT_PATH = orig_cmd, orig_audit
        finally:
            app.local_chat = orig_chat
    finally:
        history.HISTORY_DIR = orig_dir

print("ok")
