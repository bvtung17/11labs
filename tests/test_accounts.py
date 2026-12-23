import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import accounts
from accounts import Account, account_id_for, load_accounts, load_last, save_last


def write(path: Path, data) -> Path:
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


def test_load_valid(tmp_path):
    path = write(tmp_path / "a.json", {"accounts": [
        {"email": "one@x.com", "password": "p1"},
        {"email": "two@x.com", "password": "p2"},
    ]})
    loaded, problems = load_accounts(path)
    assert [(a.email, a.password) for a in loaded] == [("one@x.com", "p1"), ("two@x.com", "p2")]
    assert problems == []


def test_account_id_stable():
    assert account_id_for(" A@B.c ") == account_id_for("a@b.c")
    assert account_id_for("a@b.c") != account_id_for("z@b.c")
    assert len(account_id_for("a@b.c")) == 12


def test_load_missing_file(tmp_path):
    loaded, problems = load_accounts(tmp_path / "none.json")
    assert loaded == [] and len(problems) == 1 and "none.json" in problems[0]


def test_load_corrupt_file_unchanged(tmp_path):
    path = write(tmp_path / "a.json", "{oops")
    loaded, problems = load_accounts(path)
    assert loaded == [] and len(problems) == 1
    assert path.read_text(encoding="utf-8") == "{oops"


def test_load_skips_bad_rows_and_duplicates(tmp_path):
    path = write(tmp_path / "a.json", {"accounts": [
        {"email": "one@x.com", "password": "first"},
        {"password": "no-email"},
        "not-an-object",
        {"email": "ONE@x.com", "password": "dup"},
        {"email": "two@x.com"},
    ]})
    loaded, problems = load_accounts(path)
    assert [(a.email, a.password) for a in loaded] == [("one@x.com", "first"), ("two@x.com", "")]
    assert len(problems) == 3
    assert any("ONE@x.com" in p for p in problems)


def test_repr_hides_password():
    assert "secret" not in repr(Account("id", "a@b.c", "secret"))


def test_last_roundtrip(tmp_path):
    state = tmp_path / "sub" / "state.json"
    assert load_last(state) == ""
    save_last("abc", state)
    assert load_last(state) == "abc"
    write(state, "{bad")
    assert load_last(state) == ""


def test_profile_dirs_isolated(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(accounts, "APP_DIR", tmp_path)
    import browser

    a, b = browser.profile_for("aaa", app), browser.profile_for("bbb", app)
    assert a is browser.profile_for("aaa", app)
    assert a.persistentStoragePath() != b.persistentStoragePath()
    assert Path(a.persistentStoragePath()).is_relative_to(tmp_path / "profiles" / "aaa")


def test_user_agent_hides_qtwebengine(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(accounts, "APP_DIR", tmp_path)
    import browser

    monkeypatch.setattr(browser, "_profiles", {})
    agent = browser.profile_for("ua", app).httpUserAgent()
    assert "QtWebEngine" not in agent and "Chrome/" in agent


def test_load_totp_secret(tmp_path):
    path = write(tmp_path / "a.json", {"accounts": [
        {"email": "one@x.com", "password": "p", "totp_secret": "jbsw y3dp ehpk 3pxp"},
        {"email": "two@x.com", "password": "p"},
    ]})
    loaded, problems = load_accounts(path)
    assert [a.totp_secret for a in loaded] == ["JBSWY3DPEHPK3PXP", ""]
    assert problems == []


def test_invalid_totp_secret_reported(tmp_path):
    path = write(tmp_path / "a.json", {"accounts": [
        {"email": "one@x.com", "password": "p", "totp_secret": "not base32 !!"},
    ]})
    loaded, problems = load_accounts(path)
    assert loaded[0].totp_secret == ""
    assert len(problems) == 1 and "one@x.com" in problems[0]


def test_repr_hides_totp_secret():
    assert "JBSW" not in repr(Account("id", "a@b.c", "pw", "JBSWY3DPEHPK3PXP"))


def test_save_accounts_roundtrip(tmp_path):
    from accounts import save_accounts

    path = tmp_path / "config" / "accounts.json"
    rows = [Account(account_id_for("one@x.com"), "one@x.com", "p1", "JBSWY3DPEHPK3PXP"),
            Account(account_id_for("two@x.com"), "two@x.com", "", "")]
    save_accounts(rows, path)
    loaded, problems = load_accounts(path)
    assert loaded == rows and problems == []
    assert not list(path.parent.glob("*.tmp"))  # written via temp file + replace


def test_tts_config_roundtrip_keeps_last(tmp_path):
    from accounts import load_tts, save_tts

    state = tmp_path / "state.json"
    save_last("acc1", state)
    assert load_tts(state) == {}
    save_tts({"language": "Vietnamese", "preset": "Phim tài liệu", "voice": ""}, state)
    save_last("acc2", state)
    assert load_tts(state) == {"language": "Vietnamese", "preset": "Phim tài liệu", "voice": ""}
    assert load_last(state) == "acc2"


def test_voice_cache_roundtrip(tmp_path):
    from accounts import load_tts, load_voice_cache, save_tts, save_voice_caches

    state = tmp_path / "state.json"
    save_tts({"language": "Vietnamese"}, state)
    assert load_voice_cache("Vietnamese", state) is None
    save_voice_caches({"Vietnamese": {"library": ["A - x"], "default": []},
                       "Japanese": {"library": ["B - y"], "default": ["C - z"]}}, state)
    save_voice_caches({"Japanese": {"library": ["D - w"], "default": []}}, state)  # a later round
    assert load_voice_cache("Vietnamese", state) == {"library": ["A - x"], "default": []}  # kept
    assert load_voice_cache("Japanese", state) == {"library": ["D - w"], "default": []}
    assert load_tts(state) == {"language": "Vietnamese"}
