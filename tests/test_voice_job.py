import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--log-level=3")

import pytest
from PySide6.QtCore import QEventLoop, QTimer, QUrl
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])

import srt_voice
from srt_voice import Part
from tts_setup import TTS_URL
from voice_job import VoiceJob

FIXTURE = Path(__file__).parent / "fixtures" / "generate.html"


def load():
    view = QWebEngineView(); view.resize(1200, 900); view.show()
    profile = QWebEngineProfile(view)  # own profile: download signals do not leak between tests
    page = QWebEnginePage(profile, view); view.setPage(page)
    loop = QEventLoop(); page.loadFinished.connect(loop.quit)
    page.setHtml(FIXTURE.read_text(encoding="utf-8"), QUrl(TTS_URL))
    QTimer.singleShot(10000, loop.quit); loop.exec()
    page._view = view
    return page


def js(page, script):
    box = {}; loop = QEventLoop()
    page.runJavaScript(script, 0, lambda r: (box.setdefault("r", r), loop.quit()))
    QTimer.singleShot(5000, loop.quit); loop.exec()
    return box.get("r")


def run(page, parts, final):
    job = VoiceJob(page, parts, final, retry_ms=50)
    result, steps = {}, []
    loop = QEventLoop()
    job.progress.connect(steps.append)
    job.finished.connect(lambda ok, message: (result.update(ok=ok, message=message), loop.quit()))
    job.start()
    QTimer.singleShot(30000, loop.quit); loop.exec()
    result["steps"] = steps
    return result


@pytest.fixture(autouse=True)
def no_ffmpeg(monkeypatch):
    # The fixture's "audio" is not real mp3: join bytes instead of calling ffmpeg.
    monkeypatch.setattr(srt_voice.shutil, "which", lambda name: None)


def test_parts_generated_downloaded_and_merged(tmp_path):
    page = load()
    js(page, "window.content = 'old text from last time'; 1")
    parts = [Part(1, 2, "[whispers] Một.\nHai.", tmp_path / "v_part01_1-2.mp3"),
             Part(3, 3, "[warmly] Ba.", tmp_path / "v_part02_3-3.mp3")]
    result = run(page, parts, tmp_path / "v.mp3")
    assert result["ok"], result
    # Old editor text cleared; each part pasted whole, generated once.
    assert json.loads(js(page, "JSON.stringify(window.generated)")) == ["[whispers] Một.\nHai.", "[warmly] Ba."]
    assert parts[0].path.read_bytes() == b"MP3:h1" and parts[1].path.read_bytes() == b"MP3:h2"
    assert (tmp_path / "v.mp3").read_bytes() == b"MP3:h1MP3:h2"
    assert str(tmp_path / "v.mp3") in result["message"]


def test_single_part_downloads_straight_to_final_name(tmp_path):
    page = load()
    final = tmp_path / "v.mp3"
    final.write_bytes(b"stale")
    result = run(page, [Part(1, 3, "Xin chào.", final)], final)
    assert result["ok"] and final.read_bytes() == b"MP3:h1"
    # Real bug: a single part counted as "to do" forever and was generated again and again.
    assert json.loads(js(page, "JSON.stringify(window.generated)")) == ["Xin chào."]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["v.mp3"]


def test_existing_part_file_is_not_generated_again(tmp_path):
    page = load()
    parts = [Part(1, 1, "Một.", tmp_path / "v_part01_1-1.mp3"), Part(2, 2, "Hai.", tmp_path / "v_part02_2-2.mp3")]
    parts[0].path.write_bytes(b"MP3:done")  # from an earlier, interrupted run
    result = run(page, parts, tmp_path / "v.mp3")
    assert result["ok"] and json.loads(js(page, "JSON.stringify(window.generated)")) == ["Hai."]
    assert (tmp_path / "v.mp3").read_bytes() == b"MP3:doneMP3:h1"


def test_free_tier_block_stops_the_job(tmp_path):
    # Real run 2026-12-23: "Unusual activity detected ... Free tier usage has been temporarily disabled".
    page = load()
    js(page, "window.blockFree = true; 1")
    result = run(page, [Part(1, 1, "Một.", tmp_path / "v.mp3")], tmp_path / "v.mp3")
    assert not result["ok"] and "Unusual activity" in result["message"]
    assert not (tmp_path / "v.mp3").exists()
