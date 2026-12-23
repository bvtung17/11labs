import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])

import accounts
import browser
from main_window import MainWindow


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "APP_DIR", tmp_path / "appdata")
    monkeypatch.setattr(browser, "_profiles", {})
    path = tmp_path / "accounts.json"
    path.write_text(json.dumps({"accounts": [
        {"email": "one@x.com", "password": "p1"},
        {"email": "two@x.com", "password": "p2"},
    ]}), encoding="utf-8")
    return path


def make(path) -> MainWindow:
    return MainWindow(path, start_url="about:blank")


def test_combo_lists_config_accounts(config):
    window = make(config)
    assert [window.combo.itemText(i) for i in range(window.combo.count())] == ["one@x.com", "two@x.com"]
    assert window.page.profile() is browser.profile_for(accounts.account_id_for("one@x.com"), window)


def test_switch_account_changes_profile(config):
    window = make(config)
    first_autofill = window.autofill
    window.combo.setCurrentIndex(1)
    two = accounts.account_id_for("two@x.com")
    assert window.page.profile() is browser.profile_for(two, window)
    assert window.autofill is not first_autofill
    assert window.autofill._credentials() == ("two@x.com", "p2")
    assert accounts.load_last() == two


def test_last_account_restored(config):
    accounts.save_last(accounts.account_id_for("two@x.com"))
    assert make(config).combo.currentText() == "two@x.com"


def test_config_problem_shown(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "APP_DIR", tmp_path / "appdata")
    bad = tmp_path / "accounts.json"
    bad.write_text("{oops", encoding="utf-8")
    window = make(bad)
    assert window.combo.count() == 0
    assert "không đọc được" in window.config_label.text()


def test_reload_config_keeps_selection(config):
    window = make(config)
    window.combo.setCurrentIndex(1)
    config.write_text(json.dumps({"accounts": [
        {"email": "new@x.com", "password": "n"},
        {"email": "two@x.com", "password": "changed"},
    ]}), encoding="utf-8")
    window.reload_config()
    assert window.combo.currentText() == "two@x.com"
    assert window.autofill._credentials() == ("two@x.com", "changed")


def test_partial_config_problem_stays_visible(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "APP_DIR", tmp_path / "appdata")
    monkeypatch.setattr(browser, "_profiles", {})
    path = tmp_path / "accounts.json"
    path.write_text(json.dumps({"accounts": [
        {"email": "one@x.com", "password": "p"}, {"email": "ONE@x.com", "password": "q"},
    ]}), encoding="utf-8")
    window = make(path)
    assert window.combo.count() == 1
    assert "ONE@x.com" in window.config_label.text()


def test_config_problem_survives_autofill_status(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "APP_DIR", tmp_path / "appdata")
    monkeypatch.setattr(browser, "_profiles", {})
    path = tmp_path / "accounts.json"
    path.write_text(json.dumps({"accounts": [
        {"email": "one@x.com", "password": "p"}, {"email": "ONE@x.com", "password": "q"},
    ]}), encoding="utf-8")
    window = make(path)
    window.autofill.status_changed.emit("Đăng nhập ElevenLabs: đã gửi email và mật khẩu…")
    assert "ONE@x.com" in window.config_label.text()
    assert "đã gửi" in window.status_label.text()


def test_manual_profile_has_no_autofill(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "APP_DIR", tmp_path / "appdata")
    monkeypatch.setattr(browser, "_profiles", {})
    bad = tmp_path / "accounts.json"
    bad.write_text("{oops", encoding="utf-8")
    window = make(bad)
    assert window.autofill is None
    assert "không đọc được" in window.config_label.text()


def test_signed_in_status_from_url(config):
    from PySide6.QtCore import QUrl

    window = make(config)
    window.status_label.setText("…")
    window._refresh_signed_in(QUrl("https://elevenlabs.io/app"))  # may still redirect to sign-in
    assert window.status_label.text() == "…"
    window._refresh_signed_in(QUrl("https://elevenlabs.io/app/home"))  # SPA navigation, no load
    assert "Đã đăng nhập" in window.status_label.text()


def test_apply_config_saves_and_reloads(config):
    import time

    from accounts import Account, account_id_for, load_accounts
    from totp import totp

    window = make(config)
    secret = "JBSWY3DPEHPK3PXP"
    rows = [Account(account_id_for("new@x.com"), "new@x.com", "np", secret)]
    window.apply_config(rows)
    assert load_accounts(config)[0] == rows
    assert [window.combo.itemText(i) for i in range(window.combo.count())] == ["new@x.com"]
    before = totp(secret)
    code = window.autofill._otp()
    assert code in {before, totp(secret, time.time())}


def test_otp_empty_without_secret(config):
    assert make(config).autofill._otp() == ""


def test_tts_controls_initial_state(config):
    from tts_setup import PRESETS

    window = make(config)
    assert window.lang_combo.count() == 130 and window.lang_combo.currentData() is None
    assert window.preset_combo.count() == len(PRESETS)
    assert not window.voice_combo.isEnabled()  # pick the target language first
    assert not window.apply_button.isEnabled()


def test_choose_language_enables_voice_and_saves(config):
    window = make(config)
    window.lang_combo.setCurrentIndex(window.lang_combo.findData("Vietnamese"))
    assert window.voice_combo.isEnabled() and window.apply_button.isEnabled()
    assert window.voice_combo.count() == 1 and window.voice_combo.currentData() == ""  # Auto-select
    assert accounts.load_tts()["language"] == "Vietnamese"


def test_voice_list_fills_combo(config):
    window = make(config)
    window.lang_combo.setCurrentIndex(window.lang_combo.findData("Vietnamese"))
    window._on_voices("voices", {"library": ["Minh Khoi - Natural Storyteller"], "default": ["Roger - Laid-Back"]})
    items = [(window.voice_combo.itemText(i), window.voice_combo.itemData(i)) for i in range(window.voice_combo.count())]
    assert items[0][1] == ""
    assert ("Minh Khoi - Natural Storyteller", "Minh Khoi - Natural Storyteller") in items
    assert ("Roger - Laid-Back (mặc định)", "Roger - Laid-Back") in items
    assert "2" in window.status_label.text() or "1" in window.status_label.text()


def test_tts_config_restored(config):
    window = make(config)
    window.lang_combo.setCurrentIndex(window.lang_combo.findData("Vietnamese"))
    window.preset_combo.setCurrentIndex(window.preset_combo.findData("Phim tài liệu"))
    window._on_voices("voices", {"library": ["Minh Khoi - Natural Storyteller"], "default": []})
    window.voice_combo.setCurrentIndex(window.voice_combo.findData("Minh Khoi - Natural Storyteller"))
    assert accounts.load_tts() == {"language": "Vietnamese", "preset": "Phim tài liệu",
                                   "voice": "Minh Khoi - Natural Storyteller"}
    again = make(config)
    assert again.lang_combo.currentData() == "Vietnamese"
    assert again.preset_combo.currentData() == "Phim tài liệu"
    assert again.voice_combo.currentData() == "Minh Khoi - Natural Storyteller"


def test_changing_language_resets_voice(config):
    window = make(config)
    window.lang_combo.setCurrentIndex(window.lang_combo.findData("Vietnamese"))
    window._on_voices("voices", {"library": ["Minh Khoi - Natural Storyteller"], "default": []})
    window.voice_combo.setCurrentIndex(1)
    window.lang_combo.setCurrentIndex(window.lang_combo.findData("Japanese"))
    assert window.voice_combo.count() == 1 and accounts.load_tts()["voice"] == ""


def test_settings_result_reports_model_and_effects(config):
    window = make(config)
    window.lang_combo.setCurrentIndex(window.lang_combo.findData("Vietnamese"))
    window._on_settings("settings-done", {"model": "Eleven Multilingual v2", "effects": ["Reverb"]})
    text = window.status_label.text()
    assert "Eleven Multilingual v2" in text and "Reverb" in text


def test_settings_result_ok(config):
    window = make(config)
    window.lang_combo.setCurrentIndex(window.lang_combo.findData("Vietnamese"))
    window._on_settings("settings-done", {"model": "Eleven v4", "effects": []})
    assert "Vietnamese" in window.status_label.text() and "⚠" not in window.status_label.text()


def _pick_language(window, language):
    window.lang_combo.setCurrentIndex(window.lang_combo.findData(language))


def test_cached_voices_shown_at_start(config):
    accounts.save_tts({"language": "Vietnamese", "preset": "Phim tài liệu", "voice": ""})
    accounts.save_voice_cache("Vietnamese", {"library": ["Minh Khoi - Natural Storyteller"], "default": []})
    window = make(config)
    assert window.voice_combo.findData("Minh Khoi - Natural Storyteller") > 0


def test_language_change_uses_cache_without_loading(config, monkeypatch):
    accounts.save_voice_cache("Japanese", {"library": ["Aiko - Calm"], "default": []})
    window = make(config)
    calls = []
    monkeypatch.setattr(window, "load_voices", lambda: calls.append(1))
    _pick_language(window, "Japanese")
    assert window.voice_combo.findData("Aiko - Calm") > 0 and calls == []


def test_language_change_without_cache_loads_voices(config, monkeypatch):
    window = make(config)
    calls = []
    monkeypatch.setattr(window, "load_voices", lambda: calls.append(1))
    _pick_language(window, "Vietnamese")
    assert calls == [1]


def test_load_voices_off_tts_page_goes_there_then_loads(config, monkeypatch):
    window = make(config)
    _pick_language(window, "Vietnamese")
    went = []
    monkeypatch.setattr(window, "_go_to_tts", lambda: went.append(1) or False)
    window.load_voices()
    assert went == [1] and window._voices_pending


def test_voices_loaded_after_apply_when_missing(config, monkeypatch):
    window = make(config)
    _pick_language(window, "Vietnamese")
    calls = []
    monkeypatch.setattr(window, "load_voices", lambda: calls.append(1))
    window._on_settings("settings-done", {"model": "Eleven v4", "effects": []})
    assert calls == [1]


def test_voice_list_saved_to_cache(config):
    window = make(config)
    _pick_language(window, "Vietnamese")
    window._on_voices("voices", {"library": ["Minh Khoi - Natural Storyteller"], "default": []})
    assert accounts.load_voice_cache("Vietnamese") == {"library": ["Minh Khoi - Natural Storyteller"], "default": []}
