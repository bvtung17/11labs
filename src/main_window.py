"""Cửa sổ chính: trang ElevenLabs nhúng + chọn tài khoản từ config/accounts.json
+ cấu hình Text to Speech (ngôn ngữ đích, kiểu nội dung, giọng)."""
from __future__ import annotations

import json
import time
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from accounts import (
    CONFIG_PATH, Account, account_id_for, load_accounts, load_last, load_tts, load_voice_cache, save_accounts, save_last,
    save_tts, save_voice_caches,
)
from accounts_dialog import AccountsDialog
from browser import BrowserPage, profile_for
from elevenlabs_login import APP_URL, SIGNIN_URL, STATUS_SIGNED_IN, LoginAutofill, is_signed_in_url, is_signin_url
from srt_voice import plan_parts
from totp import totp
from tts_setup import (
    LANGUAGE_CODES, LANGUAGES, PRESETS, TTS_URL, StepRunner, is_tts_url, settings_script,
    voice_preload_script, voice_select_script,
)
from voice_job import DONE, QUOTA, VoiceJob

MANUAL_PROFILE = "manual"  # no account in config: sign in by hand on this profile
# Spare profile only: what the user types on the sign-in form, to save the account once signed in.
_READ_TYPED = """JSON.stringify(['sign-in-email-input', 'sign-in-password-input'].map((id) =>
  (document.querySelector(`input[data-testid="${id}"]`) || {}).value || ''))"""
AUTO_VOICE = "Auto-select (ElevenLabs tự chọn giọng)"
SRT_IDLE = "Tạo voice từ phụ đề…"
SRT_BUSY = "Dừng tạo voice"
_TTS_PROGRESS = {
    "loading": "đang chờ trang Text to Speech tải",
    "panel-opening": "đang mở bảng Settings",
    "language-opening": "đang chọn ngôn ngữ", "language-picked": "đang chọn ngôn ngữ",
    "language-expanding": "đang mở mục Language",
    "adjusting-stability": "đang chỉnh Stability", "adjusting-similarity": "đang chỉnh Similarity",
    "effects-opening": "đang kiểm tra Audio effects",
    "picker-opening": "đang mở danh sách giọng", "picker-loading": "đang mở danh sách giọng",
    "filter-clearing": "đang bỏ lọc ngôn ngữ cũ",
    "voice-searching": "đang tìm giọng", "voice-waiting": "đang tìm giọng",
    "voice-tab": "đang tìm giọng", "voice-picked": "đang chọn giọng",
}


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
        self._runner: StepRunner | None = None
        self._apply_pending = False  # apply TTS settings once the TTS page shows
        self._preloader: StepRunner | None = None  # set = this page's voice lists done or loading
        self._auto_tts_done = False  # after sign-in, go to TTS once per opened account
        self._srt_plan: list | None = None  # cues to voice: the job starts once the settings are applied
        self._srt_tried: set[str] = set()  # accounts used for this subtitle (out of credits: next one)
        self._voice_job: VoiceJob | None = None
        self._typed = ("", "")  # (email, password) typed by hand on the spare profile, kept in memory only
        self._capture = QTimer(self, interval=1000)
        self._capture.timeout.connect(self._read_typed)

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
        layout.addLayout(self._build_tts_bar())
        layout.addWidget(self.config_label)
        layout.addWidget(self.view, 1)
        self.setCentralWidget(central)

        self.combo.currentIndexChanged.connect(self._on_combo)
        self.login_button.clicked.connect(self._login)
        self.reload_page_button.clicked.connect(self.view.reload)
        self.reload_config_button.clicked.connect(self.reload_config)
        self.config_button.clicked.connect(self.open_config)
        self._restore_tts()
        self.reload_config(initial=True)

    # -- text to speech: controls ---------------------------------------------
    def _build_tts_bar(self) -> QHBoxLayout:
        self.lang_combo = QComboBox()
        self.lang_combo.addItem("Chọn ngôn ngữ đích…", None)
        for language in LANGUAGES:
            self.lang_combo.addItem(language, language)
        self.preset_combo = QComboBox()
        for name, (stability, similarity) in PRESETS.items():
            self.preset_combo.addItem(f"{name} — {stability}% / {similarity}%", name)
        self.voice_combo = QComboBox()
        self.voice_combo.setMinimumWidth(300)
        self.load_voices_button = QPushButton("Tải lại giọng")
        self.load_voices_button.setToolTip(
            "Tải lại giọng miễn phí của mọi ngôn ngữ từ ElevenLabs (tự chạy sau khi đăng nhập).")
        self.apply_button = QPushButton("Áp dụng")
        self.apply_button.setToolTip("Mở Text to Speech và đặt ngôn ngữ, Stability, Similarity, giọng.")
        self.srt_button = QPushButton(SRT_IDLE)
        self.srt_button.setToolTip("Chọn file .srt: kiểm tra, chia đoạn <= 10.000 ký tự, tạo voice từng đoạn, "
                                   "tải mp3 về cạnh file phụ đề rồi ghép.")
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Text to Speech — Ngôn ngữ đích:"))
        bar.addWidget(self.lang_combo)
        bar.addWidget(QLabel("Kiểu nội dung (Stability / Similarity):"))
        bar.addWidget(self.preset_combo)
        bar.addWidget(QLabel("Giọng:"))
        bar.addWidget(self.voice_combo, 1)
        bar.addWidget(self.load_voices_button)
        bar.addWidget(self.apply_button)
        bar.addWidget(self.srt_button)
        return bar

    def _restore_tts(self) -> None:
        config = load_tts()
        language = config.get("language") if config.get("language") in LANGUAGES else None
        preset_index = self.preset_combo.findData(config.get("preset"))
        self.lang_combo.setCurrentIndex(max(0, self.lang_combo.findData(language)) if language else 0)
        self.preset_combo.setCurrentIndex(max(0, preset_index))
        self._reset_voices(config.get("voice") or "")
        self.lang_combo.currentIndexChanged.connect(self._on_language_changed)
        self.preset_combo.currentIndexChanged.connect(lambda _i: self._save_tts())
        self.voice_combo.currentIndexChanged.connect(lambda _i: self._save_tts())
        self.load_voices_button.clicked.connect(lambda: self.preload_voices())
        self.apply_button.clicked.connect(self.apply_tts)
        self.srt_button.clicked.connect(self.choose_srt)

    def _reset_voices(self, keep: str = "") -> None:
        """Auto-select + giọng miễn phí đã lưu của ngôn ngữ đích (+ giọng đã chọn); bật khi có ngôn ngữ."""
        language = self.lang_combo.currentData()
        cached = load_voice_cache(language) if language else None
        self._fill_voices(cached or {}, keep)
        has_language = language is not None
        for widget in (self.voice_combo, self.apply_button, self.srt_button):
            widget.setEnabled(has_language)

    def _save_tts(self) -> None:
        save_tts({
            "language": self.lang_combo.currentData() or "",
            "preset": self.preset_combo.currentData(),
            "voice": self.voice_combo.currentData() or "",
        })

    def _on_language_changed(self, _index: int) -> None:
        self._reset_voices()
        self._save_tts()
        language = self.lang_combo.currentData()
        if language and load_voice_cache(language) is None:
            self._set_status(f"Chưa có danh sách giọng cho {language}: app tải sẵn sau khi đăng nhập "
                             "(hoặc bấm \"Tải lại giọng\").")

    def preload_voices(self, url: QUrl | None = None) -> None:
        """Tải sẵn giọng miễn phí của mọi ngôn ngữ qua API của trang đã đăng nhập (chạy nền)."""
        if not is_signed_in_url(url or self.page.url()):
            self._set_status("Chưa tải được danh sách giọng: cần đăng nhập ElevenLabs trước.")
            return
        if self._preloader is not None:
            self._preloader.stop()
            self._preloader.deleteLater()
        run_id = str(time.time())
        self._preloader = StepRunner(
            self.page, lambda: voice_preload_script(LANGUAGE_CODES, run_id), {"preloaded"}, self,
            max_attempts=150, on_page=is_signed_in_url,
        )
        self._preloader.finished.connect(self._on_preloaded)
        self._preloader.start()

    def _on_preloaded(self, status: str, data: dict) -> None:
        voices, failed = data.get("voices", {}), data.get("failed", [])
        if status != "preloaded" or not voices:
            self._preloader = None  # retry on the next signed-in page
            if status != "left-page":  # left the app pages: just wait for the next one
                self._set_status("Không tải được danh sách giọng từ ElevenLabs; bấm \"Tải lại giọng\" để thử.")
            return
        save_voice_caches(voices)
        if self.lang_combo.currentData() in voices:
            self._fill_voices(voices[self.lang_combo.currentData()], self.voice_combo.currentData() or "")
        message = f"Đã tải sẵn giọng miễn phí cho {len(voices)} ngôn ngữ."
        if failed:
            message += f" Lỗi {len(failed)} ngôn ngữ (giữ danh sách cũ): {', '.join(failed[:5])}"
            message += "…" if len(failed) > 5 else "."
        self._set_status(message)

    def _fill_voices(self, voices: dict, keep: str) -> None:
        library, default = voices.get("library", []), voices.get("default", [])
        self.voice_combo.blockSignals(True)
        self.voice_combo.clear()
        self.voice_combo.addItem(AUTO_VOICE, "")
        for name in library:
            self.voice_combo.addItem(name, name)
        for name in default:
            if name not in library:
                self.voice_combo.addItem(f"{name} (mặc định)", name)
        if keep and self.voice_combo.findData(keep) < 0:
            self.voice_combo.addItem(keep, keep)
        self.voice_combo.setCurrentIndex(max(0, self.voice_combo.findData(keep)))
        self.voice_combo.blockSignals(False)

    # -- text to speech: page jobs ---------------------------------------------
    def _run(self, script, done: set[str], on_finished) -> None:
        if self._runner is not None:
            self._runner.stop()
            self._runner.deleteLater()
        self._runner = StepRunner(self.page, script, done, self)
        self._runner.progress.connect(
            lambda status: self._set_status(f"Text to Speech: {_TTS_PROGRESS.get(status, status)}…")
        )
        self._runner.finished.connect(on_finished)
        self._runner.start()

    def _go_to_tts(self) -> bool:
        """True nếu đang ở trang Text to Speech; không thì mở trang đó."""
        if is_tts_url(self.page.url()):
            return True
        if self._start_url:  # tests: never leave the test page
            return False
        self._set_status("Text to Speech: đang mở trang…")
        self.page.setUrl(QUrl(TTS_URL))
        return False

    def apply_tts(self) -> None:
        language = self.lang_combo.currentData()
        if not language:
            return
        self._apply_pending = True  # before navigating: Qt emits urlChanged inside setUrl
        if not self._go_to_tts():
            return
        self._apply_pending = False
        stability, similarity = PRESETS[self.preset_combo.currentData()]
        self._run(lambda: settings_script(language, stability, similarity), {"settings-done"}, self._on_settings)

    def _on_settings(self, status: str, data: dict) -> None:
        if status != "settings-done":
            self._tts_failed(status, data)
            return
        stability, similarity = PRESETS[self.preset_combo.currentData()]
        message = (f"Text to Speech: đã đặt {self.lang_combo.currentData()}, "
                   f"Stability {stability}%, Similarity {similarity}%.")
        model = data.get("model", "")
        if "v4" not in model.casefold():
            message += f" ⚠ Model đang là \"{model}\", không phải Eleven v4: chọn lại trên trang."
        if data.get("effects"):
            message += f" ⚠ Audio effects đang bật ({', '.join(data['effects'])}): tắt trên trang."
        self._set_status(message)
        voice = self.voice_combo.currentData()
        if voice:
            self._run(lambda: voice_select_script(voice), {"voice-done"},
                      lambda s, d, base=message: self._on_voice_selected(s, d, base, voice))
        else:
            self._start_voice_job()

    def _on_voice_selected(self, status: str, data: dict, base: str, voice: str) -> None:
        if status != "voice-done":
            self._tts_failed(status, data, f"không chọn được giọng \"{voice}\"")
            return
        self._set_status(f"{base} Giọng: {voice}.")
        self._start_voice_job()

    def _tts_failed(self, status: str, data: dict, what: str = "không tự hoàn tất được") -> None:
        note = " Chưa tạo voice từ phụ đề." if self._srt_plan is not None else ""
        if self._srt_plan is not None:
            self._srt_plan = None
            self._srt_idle()
        if status == "left-page":
            self._set_status("Text to Speech: đã rời trang, dừng cấu hình." + note)
            return
        self._set_status(f"Text to Speech: {what} (bước cuối: {data.get('last', status)}); bấm lại để thử.{note}")

    # -- text to speech: voice from subtitles --------------------------------
    def choose_srt(self) -> None:
        if self._voice_job is not None or self._srt_plan is not None:  # "Dừng tạo voice"
            self._srt_plan = None
            if self._voice_job is not None:
                self._voice_job.stop()
            else:
                self._srt_idle()
                self._set_status("Tạo voice: đã dừng.")
            return
        path, _ = QFileDialog.getOpenFileName(self, "Chọn file phụ đề", "",
                                              "Phụ đề / lời voice (*.srt *.txt);;Mọi file (*)")
        if path:
            self.start_srt(Path(path))

    def start_srt(self, srt: Path) -> None:
        parts, errors = plan_parts(srt)
        if errors:
            shown = "\n".join(errors[:15]) + (f"\n… và {len(errors) - 15} lỗi khác." if len(errors) > 15 else "")
            self._warn(f"File phụ đề chưa hợp lệ, chưa tạo voice:\n\n{shown}")
            return
        todo = [part for part in parts if not part.path.exists()]
        characters = sum(len(part.text) for part in todo)
        skipped = f" ({len(parts) - len(todo)} câu đã có mp3, bỏ qua)" if len(todo) < len(parts) else ""
        if not self._confirm(
            f"{srt.name}: {len(parts)} câu → mỗi câu một file mp3{skipped}:\n"
            f"1.mp3 … {parts[-1].path.name} trong thư mục {parts[0].path.parent}\n"
            f"Ngôn ngữ {self.lang_combo.currentData()}, giọng: {self.voice_combo.currentText()}.\n"
            f"Cần khoảng {characters:,} credits; hết credit sẽ tự chuyển sang tài khoản khác trong config.\n\n"
            "Tạo voice?"
        ):
            return
        self._srt_plan = parts
        self._srt_tried = {self._current_id}
        self.srt_button.setText(SRT_BUSY)
        self.apply_tts()  # the job starts once language, preset and voice are set

    def _start_voice_job(self) -> None:
        if self._srt_plan is None:
            return
        parts, self._srt_plan = self._srt_plan, None
        if self._runner is not None:
            self._runner.stop()
        self._voice_job = VoiceJob(self.page, parts, self, voice=self.voice_combo.currentData() or "")
        self._voice_job.progress.connect(lambda text: self._set_status(f"Tạo voice: {text}"))
        self._voice_job.finished.connect(lambda status, message, p=parts: self._on_voice_job_done(status, message, p))
        self.srt_button.setText(SRT_BUSY)
        self.apply_button.setEnabled(False)  # the voice picker would get in the job's way
        self._voice_job.start()

    def _on_voice_job_done(self, status: str, message: str, parts: list) -> None:
        if self._voice_job is not None:
            self._voice_job.deleteLater()
        self._voice_job = None
        if status == QUOTA and self._switch_account_for(parts, message):
            return
        self._srt_idle()
        if status == QUOTA:
            self._set_status(f"Tạo voice dừng: Hết credit ở tất cả {len(self._srt_tried)} tài khoản ({message}). "
                             "Thêm tài khoản rồi chọn lại phụ đề: câu đã có mp3 được bỏ qua.")
        else:
            self._set_status(f"Tạo voice: {message}" if status == DONE else f"Tạo voice dừng: {message}")

    def _switch_account_for(self, parts: list, reason: str) -> bool:
        """Hết credit: mở tài khoản kế tiếp chưa dùng (theo thứ tự config), tạo tiếp sau khi đăng nhập."""
        ids = [account.account_id for account in self.accounts]
        start = ids.index(self._current_id) + 1 if self._current_id in ids else 0
        nxt = next((ids[(start + i) % len(ids)] for i in range(len(ids))
                    if ids[(start + i) % len(ids)] not in self._srt_tried), None)
        if nxt is None:
            return False
        old = self._credentials(self._current_id)[0]
        self._srt_tried.add(nxt)
        self.combo.setCurrentIndex(ids.index(nxt))  # opens its page: sign-in, then the saved settings
        self._srt_plan = parts  # after the switch (opening a page drops any plan); same cues, done ones skipped
        self.srt_button.setText(SRT_BUSY)
        self._set_status(f"Tạo voice: {old} hết credit ({reason}). Chuyển sang {self._credentials(nxt)[0]}, "
                         "tạo tiếp sau khi đăng nhập…")
        return True

    def _srt_idle(self) -> None:
        self.srt_button.setText(SRT_IDLE)
        self.apply_button.setEnabled(self.lang_combo.currentData() is not None)

    def _confirm(self, text: str) -> bool:
        return QMessageBox.question(self, "Tạo voice từ phụ đề", text) == QMessageBox.Yes

    def _warn(self, text: str) -> None:
        QMessageBox.warning(self, "Tạo voice từ phụ đề", text)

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
        if self._runner is not None:
            self._runner.stop()
        if self._preloader is not None:
            self._preloader.stop()
            self._preloader.deleteLater()
            self._preloader = None  # new page: load again once signed in (its own voices)
        self._apply_pending = False
        self._auto_tts_done = False
        if self._srt_plan is not None:
            self._srt_plan = None
            self._srt_idle()
        if self._voice_job is not None:
            self._voice_job.stop()  # its page goes away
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
        self._typed = ("", "")
        if account_id == MANUAL_PROFILE:
            self._capture.start()
        else:
            self._capture.stop()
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
        signed_in = is_signed_in_url(url) and url.path().rstrip("/") != "/app"
        if signed_in and not signed_in_by_autofill:
            self._set_status("Đã đăng nhập.")
        if signed_in and self._current_id == MANUAL_PROFILE and self._typed[1]:
            self._save_manual_account()
        if signed_in and self._preloader is None:
            self.preload_voices(url)  # API only: no navigation, fine in tests too
        if self._start_url:  # tests: no automatic navigation
            return
        if is_tts_url(url) and self._apply_pending:
            self._apply_pending = False
            self.apply_tts()
        elif signed_in and not self._auto_tts_done and self.lang_combo.currentData():
            # After sign-in: open Text to Speech once and apply the saved settings.
            self._auto_tts_done = True
            self.apply_tts()  # opens the page first if needed (then applies on arrival)

    def _read_typed(self) -> None:
        if self._current_id == MANUAL_PROFILE and is_signin_url(self.page.url()):
            self.page.runJavaScript(_READ_TYPED, 0, self._on_typed)

    def _on_typed(self, result: object) -> None:
        if self._current_id != MANUAL_PROFILE:
            return
        try:
            email, password = (str(v).strip() for v in json.loads(result))
        except (TypeError, ValueError):
            return
        if email and password:
            self._typed = (email, password)

    def _save_manual_account(self) -> None:
        """Đăng nhập tay thành công: thêm (hoặc cập nhật mật khẩu) tài khoản vào config, secret 2FA để trống."""
        email, password = self._typed
        self._typed = ("", "")
        current, problems = load_accounts(self._config_path)
        if problems:  # saving now would drop the rows the loader skipped
            self._set_status(f"Đã đăng nhập {email}, chưa lưu vào config vì config đang lỗi: {' '.join(problems)}")
            return
        account_id = account_id_for(email)
        known = next((a for a in current if a.account_id == account_id), None)
        if known:
            current = [Account(a.account_id, a.email, password, a.totp_secret) if a is known else a for a in current]
        else:
            current.append(Account(account_id, email, password, ""))
        try:
            save_accounts(current, self._config_path)
        except OSError as error:
            self._set_status(f"Đã đăng nhập {email}, không lưu được config: {error}")
            return
        # Keep this signed-in page: only the list changes.
        self.accounts = current
        self._current_id = account_id
        self.combo.blockSignals(True)
        self.combo.clear()
        self.combo.addItems([a.email for a in current])
        self.combo.setCurrentIndex([a.account_id for a in current].index(account_id))
        self.combo.blockSignals(False)
        self._capture.stop()
        save_last(account_id)
        self.config_label.clear()
        self.config_label.setVisible(False)
        self._set_status(f"Đã lưu tài khoản {email} vào config (chưa có secret 2FA: thêm trong Config… nếu cần).")

    def _set_status(self, message: str) -> None:
        self.status_label.setText(message)
