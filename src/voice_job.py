"""Tạo voice từ phụ đề: lần lượt từng đoạn (dán, Generate, tải mp3), rồi ghép (user, 2026-12-23)."""
from __future__ import annotations

import subprocess
import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWebEngineCore import QWebEngineDownloadRequest

from srt_voice import Part, merge_mp3
from tts_setup import StepRunner, generate_script

_STEPS = {
    "loading": "đang chờ trang Text to Speech", "waiting-auth": "đang chờ trang đăng nhập xong",
    "clearing": "đang xóa văn bản cũ", "pasting": "đang dán văn bản", "preparing": "đang chuẩn bị",
    "api-error": "lỗi API History, đang thử lại", "generating": "đang tạo giọng (Generate speech)",
    "downloading": "đang tải mp3",
}


class VoiceJob(QObject):
    progress = Signal(str)
    finished = Signal(bool, str)  # (thành công, thông báo)

    def __init__(self, page, parts: list[Part], final: Path, parent: QObject | None = None, *,
                 retry_ms: int = 1000, max_attempts: int = 1200, download_timeout_ms: int = 120000) -> None:
        super().__init__(parent)
        self._page = page
        self._parts = parts
        self._final = final
        self._retry_ms = retry_ms
        self._max_attempts = max_attempts  # 1200 x 1 s: a 10,000-character part may take minutes
        self._current: Part | None = None
        self._runner: StepRunner | None = None
        self._timeout = QTimer(self, singleShot=True, interval=download_timeout_ms)
        self._timeout.timeout.connect(lambda: self._finish(False, "Không nhận được file mp3 tải về."))
        self._done = False
        self._finished_parts: list[Part] = []

    def start(self) -> None:
        # Several parts: a part file left by an interrupted run is kept (no credits spent again).
        if len(self._parts) > 1:
            self._finished_parts = [p for p in self._parts if p.path.exists()]
        self._page.profile().downloadRequested.connect(self._on_download)
        self._next()

    def stop(self) -> None:
        self._finish(False, "Đã dừng tạo voice.")

    def _label(self, part: Part) -> str:
        return f"Đoạn {self._parts.index(part) + 1}/{len(self._parts)} (câu {part.first}-{part.last})"

    def _next(self) -> None:
        todo = [p for p in self._parts if p not in self._finished_parts]
        if not todo:
            self._merge()
            return
        part = self._current = todo[0]
        part.path.unlink(missing_ok=True)
        run_id = f"{time.time()}-{part.first}"
        self._runner = StepRunner(self._page, lambda: generate_script(part.text, part.path.name, run_id),
                                  {"download-started", "blocked", "clear-missing", "paste-mismatch"}, self,
                                  retry_ms=self._retry_ms, max_attempts=self._max_attempts)
        self._runner.progress.connect(lambda s, p=part: self.progress.emit(f"{self._label(p)}: {_STEPS.get(s, s)}…"))
        self._runner.finished.connect(self._on_step)
        self._runner.start()

    def _on_step(self, status: str, data: dict) -> None:
        if status == "download-started":
            self._timeout.start()  # the file itself arrives through downloadRequested
            return
        reasons = {
            "blocked": f"ElevenLabs từ chối tạo giọng: {data.get('message', '')}",
            "clear-missing": "Không tìm thấy nút xóa văn bản (Clear text) trên trang.",
            "paste-mismatch": "Văn bản trong ô soạn khác văn bản đã dán.",
            "left-page": "Đã rời trang Text to Speech.",
        }
        self._finish(False, reasons.get(status, f"Không tạo được (bước cuối: {data.get('last', status)})."))

    def _on_download(self, item: QWebEngineDownloadRequest) -> None:
        part = self._current
        if self._done or part is None or item.suggestedFileName() != part.path.name:
            return  # not ours
        item.setDownloadDirectory(str(part.path.parent))
        item.setDownloadFileName(part.path.name)
        item.isFinishedChanged.connect(lambda: self._on_downloaded(item, part))
        item.accept()

    def _on_downloaded(self, item: QWebEngineDownloadRequest, part: Part) -> None:
        if self._done or part is not self._current:
            return
        self._timeout.stop()
        if item.state() != QWebEngineDownloadRequest.DownloadCompleted or not part.path.exists():
            self._finish(False, f"{self._label(part)}: tải mp3 lỗi ({item.interruptReasonString()}).")
            return
        self.progress.emit(f"{self._label(part)}: đã tải {part.path.name}.")
        self._finished_parts.append(part)
        self._current = None
        self._next()

    def _merge(self) -> None:
        if len(self._parts) > 1:
            self.progress.emit(f"Đang ghép {len(self._parts)} file mp3…")
            try:
                merge_mp3([p.path for p in self._parts], self._final)
            except (OSError, subprocess.CalledProcessError) as error:
                self._finish(False, f"Ghép mp3 lỗi: {error}")
                return
        self._finish(True, f"Đã tạo {self._final}")

    def _finish(self, ok: bool, message: str) -> None:
        if self._done:
            return
        self._done = True
        self._timeout.stop()
        if self._runner is not None:
            self._runner.stop()
        try:
            self._page.profile().downloadRequested.disconnect(self._on_download)
        except (RuntimeError, TypeError):
            pass
        self.finished.emit(ok, message)
