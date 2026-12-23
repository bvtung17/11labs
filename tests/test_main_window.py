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
