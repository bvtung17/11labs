"""Cửa sổ chính: trang ElevenLabs nhúng + chọn tài khoản từ config/accounts.json."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from accounts import CONFIG_PATH, Account, load_accounts, load_last, save_accounts, save_last
from accounts_dialog import AccountsDialog
from browser import BrowserPage, profile_for
from elevenlabs_login import APP_URL, SIGNIN_URL, STATUS_SIGNED_IN, LoginAutofill, is_signed_in_url
from totp import totp

MANUAL_PROFILE = "manual"  # no account in config: sign in by hand on this profile


class MainWindow(QMainWindow):
    def __init__(self, config_path: Path = CONFIG_PATH, *, start_url: str | None = None) -> None:
        super().__init__()
        self.setWindowTitle("ElevenLabs")
        self.resize(1280, 860)
        self._config_path = config_path
        self._start_url = start_url
        self.accounts: list[Account] = []
        self._current_id = ""
        self.page: BrowserPage | None = None
        self.autofill: LoginAutofill | None = None

        self.combo = QComboBox()
        self.combo.setMinimumWidth(260)
        self.login_button = QPushButton("Đăng nhập")
        self.reload_page_button = QPushButton("Tải lại trang")
        self.reload_config_button = QPushButton("Nạp lại config")
        self.config_button = QPushButton("Config…")
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        # Config problems stay put: the autofill status must not overwrite them.
        self.config_label = QLabel()
        self.config_label.setWordWrap(True)
        self.config_label.setStyleSheet("color: #b45309;")
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Tài khoản:"))
        bar.addWidget(self.combo)
        bar.addWidget(self.login_button)
        bar.addWidget(self.reload_page_button)
        bar.addWidget(self.reload_config_button)
        bar.addWidget(self.config_button)
        bar.addWidget(self.status_label, 1)
        self.view = QWebEngineView()
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addLayout(bar)
        layout.addWidget(self.config_label)
        layout.addWidget(self.view, 1)
        self.setCentralWidget(central)

        self.combo.currentIndexChanged.connect(self._on_combo)
        self.login_button.clicked.connect(self._login)
        self.reload_page_button.clicked.connect(self.view.reload)
        self.reload_config_button.clicked.connect(self.reload_config)
        self.config_button.clicked.connect(self.open_config)
        self.reload_config(initial=True)

    # -- accounts -----------------------------------------------------------
    def reload_config(self, initial: bool = False) -> None:
        keep = self._current_id if not initial else load_last()
        self.accounts, problems = load_accounts(self._config_path)
        ids = [account.account_id for account in self.accounts]
        self.combo.blockSignals(True)
        self.combo.clear()
        self.combo.addItems([account.email for account in self.accounts])
        index = ids.index(keep) if keep in ids else 0
        self.combo.setCurrentIndex(index if ids else -1)
        self.combo.blockSignals(False)
        target = ids[index] if ids else MANUAL_PROFILE
        if target != self._current_id:
            self._open(target)  # same account: credentials() reads the reloaded list
        if problems:
            self.config_label.setText(" ".join(problems))
        elif not ids:
            self.config_label.setText("Chưa có tài khoản trong config/accounts.json.")
        else:
            self.config_label.clear()
        self.config_label.setVisible(bool(self.config_label.text()))

    def open_config(self) -> None:
        dialog = AccountsDialog(self.accounts, self)
        if dialog.exec() == AccountsDialog.Accepted:
            self.apply_config(dialog.accounts())

    def apply_config(self, accounts: list[Account]) -> None:
        try:
            save_accounts(accounts, self._config_path)
        except OSError as error:
            QMessageBox.warning(self, "Config tài khoản", f"Không lưu được {self._config_path}: {error}")
            return
        self.reload_config()

    def _account(self, account_id: str) -> Account | None:
        return next((a for a in self.accounts if a.account_id == account_id), None)

    def _credentials(self, account_id: str) -> tuple[str, str]:
        account = self._account(account_id)
        return (account.email, account.password) if account else ("", "")

    def _otp(self, account_id: str) -> str:
        account = self._account(account_id)
        return totp(account.totp_secret) if account and account.totp_secret else ""

    def _on_combo(self, index: int) -> None:
        if 0 <= index < len(self.accounts):
            self._open(self.accounts[index].account_id)

    # -- page ---------------------------------------------------------------
    def _login(self) -> None:
        if self.autofill is not None:
            self.autofill.allow_submit_again()
        self.page.setUrl(QUrl(SIGNIN_URL))

    def _open(self, account_id: str) -> None:
        if self.autofill is not None:
            self.autofill.stop()
            self.autofill.deleteLater()
            self.autofill = None
        old_page = self.page
        self._current_id = account_id
        self.page = BrowserPage(profile_for(account_id, QApplication.instance()), self.view)
        self.view.setPage(self.page)
        if old_page is not None:
            old_page.deleteLater()
        self.page.urlChanged.connect(self._refresh_signed_in)
        if account_id != MANUAL_PROFILE:  # manual: nothing to fill, sign in by hand
            self.autofill = LoginAutofill(
                self.page,
                lambda current=account_id: self._credentials(current),
                self,
                otp=lambda current=account_id: self._otp(current),
            )
            self.autofill.status_changed.connect(self._set_status)
            save_last(account_id)
            self._set_status(f"Đang mở ElevenLabs cho {self._credentials(account_id)[0]}…")
        self.page.setUrl(QUrl(self._start_url or (APP_URL if account_id != MANUAL_PROFILE else SIGNIN_URL)))

    def _refresh_signed_in(self, url: QUrl) -> None:
        # Bare /app may still redirect to sign-in; a deeper /app/... page means signed in.
        signed_in_by_autofill = self.autofill is not None and self.autofill.state == STATUS_SIGNED_IN
        if is_signed_in_url(url) and url.path().rstrip("/") != "/app" and not signed_in_by_autofill:
            self._set_status("Đã đăng nhập.")

    def _set_status(self, message: str) -> None:
        self.status_label.setText(message)
