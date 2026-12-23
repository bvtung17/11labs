import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--log-level=3")

from PySide6.QtCore import QEventLoop, QObject, QTimer, QUrl, Signal
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])

from tts_setup import (
    LANGUAGES, PRESETS, TTS_URL, StepRunner, is_tts_url, settings_script, voice_list_script,
    voice_select_script,
)

FIXTURE = Path(__file__).parent / "fixtures" / "tts.html"


def wait(ms):
    loop = QEventLoop(); QTimer.singleShot(ms, loop.quit); loop.exec()


def load():
    # A shown view: a hidden page would clamp the page's timers to ~1 s.
    view = QWebEngineView(); view.resize(1200, 900); view.show()
    page = QWebEnginePage(view); view.setPage(page)
    loop = QEventLoop(); page.loadFinished.connect(loop.quit)
    page.setHtml(FIXTURE.read_text(encoding="utf-8"), QUrl(TTS_URL))
    QTimer.singleShot(10000, loop.quit); loop.exec()
    page._view = view  # keep the view alive with the page
    return page


def js(page, script):
    box = {}; loop = QEventLoop()
    page.runJavaScript(script, 0, lambda r: (box.setdefault("r", r), loop.quit()))
    QTimer.singleShot(5000, loop.quit); loop.exec()
    return box.get("r")


def run(page, make_script, done, max_attempts=400):
    runner = StepRunner(page, make_script, done, retry_ms=50, max_attempts=max_attempts)
    result = {}
    loop = QEventLoop()
    runner.finished.connect(lambda status, data: (result.update(status=status, data=data), loop.quit()))
    runner.start()
    QTimer.singleShot(30000, loop.quit); loop.exec()
    return result


def slider(page, name):
    return js(page, f"document.querySelector('[role=slider][aria-label={name}]').getAttribute('aria-valuenow')")


def test_presets_match_user_table():
    assert PRESETS["Kể chuyện, storytelling"] == (35, 80)
    assert PRESETS["Video viral, gây tò mò"] == (30, 80)
    assert PRESETS["Tâm sự, truyền cảm hứng"] == (35, 85)
    assert PRESETS["Review sản phẩm"] == (45, 80)
    assert PRESETS["Kiến thức, giải thích"] == (50, 85)
    assert PRESETS["Tin tức, phân tích"] == (65, 85)
    assert PRESETS["Kể chuyện kinh dị, bí ẩn"] == (30, 80)
    assert PRESETS["Phim tài liệu"] == (55, 85)
    assert len(PRESETS) == 8


def test_languages_measured_list():
    assert len(LANGUAGES) == 129 and "Vietnamese" in LANGUAGES and "Baoulé" in LANGUAGES


def test_tts_url_helper():
    assert is_tts_url(QUrl(TTS_URL))
    assert not is_tts_url(QUrl("https://elevenlabs.io/app/home"))
    assert not is_tts_url(QUrl("https://evil.example/app/speech-synthesis/text-to-speech"))


def test_settings_applied():
    page = load()
    result = run(page, lambda: settings_script("Vietnamese", 35, 80), {"settings-done"})
    assert result["status"] == "settings-done"
    assert result["data"]["model"] == "Eleven v4" and result["data"]["effects"] == []
    assert slider(page, "Stability") == "0.35" and slider(page, "Similarity") == "0.8"
    assert js(page, "document.getElementById('lang').textContent") == "Vietnamese"


def test_settings_reports_effects_and_model():
    page = load()
    js(page, "document.getElementById('model').textContent = 'Eleven Multilingual v2';"
             "const b = document.createElement('button'); b.textContent = 'Reverb';"
             "document.getElementById('fxbody').prepend(b); 1")
    result = run(page, lambda: settings_script("English", 50, 75), {"settings-done"})
    assert result["data"]["model"] == "Eleven Multilingual v2"
    assert result["data"]["effects"] == ["Reverb"]


def test_settings_auto_language():
    page = load()
    js(page, "document.getElementById('lang').textContent = 'Japanese'; 1")
    result = run(page, lambda: settings_script("", 50, 75), {"settings-done"})
    assert result["status"] == "settings-done"
    assert js(page, "document.getElementById('lang').textContent") == "Auto (Recommended)"


def test_voice_list_for_language_excludes_custom_rates():
    page = load()
    result = run(page, lambda: voice_list_script("Vietnamese"), {"voices"})
    assert result["status"] == "voices"
    assert result["data"]["library"] == ["Minh Khoi - Natural Storyteller", "Ninh Đôn – Deep & Warm"]
    assert result["data"]["default"] == ["Roger - Laid-Back, Casual, Resonant", "Sarah - Mature, Reassuring, Confident"]
    assert js(page, "document.getElementById('picker').style.display") == "none"  # closed again
    assert "use:" not in "".join(js(page, "window.log"))  # listing never selects a voice


def test_voice_select_library_voice():
    page = load()
    result = run(page, lambda: voice_select_script("Ninh Đôn – Deep & Warm"), {"voice-done"})
    assert result["status"] == "voice-done"
    assert js(page, "document.getElementById('voice').textContent") == "Ninh Đôn – Deep & Warm"


def test_voice_select_default_voice():
    page = load()
    result = run(page, lambda: voice_select_script("Sarah - Mature, Reassuring, Confident"), {"voice-done"})
    assert result["status"] == "voice-done"
    assert js(page, "document.getElementById('voice').textContent").startswith("Sarah")


def test_voice_select_unknown_gives_up():
    page = load()
    result = run(page, lambda: voice_select_script("Nobody - Ghost"), {"voice-done"}, max_attempts=25)
    assert result["status"] == "failed"


class FakePage(QObject):
    loadFinished = Signal(bool)

    def __init__(self, url=TTS_URL):
        super().__init__(); self._url = QUrl(url); self.calls = 0

    def url(self):
        return self._url

    def runJavaScript(self, script, world, callback):
        self.calls += 1
        QTimer.singleShot(0, lambda: callback(json.dumps({"status": "loading"})))


def test_runner_stops_when_page_leaves_tts():
    page = FakePage()
    runner = StepRunner(page, lambda: "x", {"done"}, retry_ms=0, max_attempts=50)
    seen = []
    runner.finished.connect(lambda s, d: seen.append(s))
    runner.start()
    page._url = QUrl("https://elevenlabs.io/app/sign-in")
    wait(100)
    assert page.calls == 1 and seen == ["left-page"]


def test_select_after_listing_returns_to_explore():
    # Real run 2026-12-23: the list job leaves the picker on "My voices" (remembered),
    # so picking a library voice next must go back to "Explore".
    page = load()
    assert run(page, lambda: voice_list_script("Vietnamese"), {"voices"})["status"] == "voices"
    result = run(page, lambda: voice_select_script("Ninh Đôn – Deep & Warm"), {"voice-done"})
    assert result["status"] == "voice-done"
    assert js(page, "document.getElementById('voice').textContent") == "Ninh Đôn – Deep & Warm"


def test_voice_list_keeps_exclude_on_when_remembered():
    # Real picker remembers "Exclude"; pressing the toggle again would turn it OFF.
    page = load()
    js(page, "window.presetExclude(); 1")
    result = run(page, lambda: voice_list_script("Vietnamese"), {"voices"})
    assert "Paid Voice - Custom Rate" not in result["data"]["library"]
    assert js(page, "document.getElementById('exclude').getAttribute('aria-pressed')") == "true"
    assert "exclude:false" not in js(page, "window.log")


def test_voice_list_clears_remembered_search():
    # Real run: picking a voice leaves its name in the (remembered) search box,
    # which would cut the next voice list down to that name.
    page = load()
    assert run(page, lambda: voice_select_script("Ninh Đôn – Deep & Warm"), {"voice-done"})["status"] == "voice-done"
    result = run(page, lambda: voice_list_script("Vietnamese"), {"voices"})
    assert result["data"]["library"] == ["Minh Khoi - Natural Storyteller", "Ninh Đôn – Deep & Warm"]


def test_voice_list_waits_for_list_to_settle():
    # Real run: right after clearing the search the list held 8 of 30 rows.
    page = load()
    js(page, "window.slowRows = true; 1")
    result = run(page, lambda: voice_list_script("Vietnamese"), {"voices"})
    assert result["data"]["library"] == ["Minh Khoi - Natural Storyteller", "Ninh Đôn – Deep & Warm"]


def test_narrow_window_opens_settings_panel():
    page = load()
    js(page, "window.makeNarrow(); 1")
    result = run(page, lambda: settings_script("Vietnamese", 35, 80), {"settings-done"})
    assert result["status"] == "settings-done"
    assert slider(page, "Stability") == "0.35"


def test_narrow_window_voice_list_ignores_settings_drawer():
    page = load()
    js(page, "window.makeNarrow(); 1")
    result = run(page, lambda: voice_list_script("Vietnamese"), {"voices"})
    assert result["data"]["library"] == ["Minh Khoi - Natural Storyteller", "Ninh Đôn – Deep & Warm"]


def test_voice_list_switches_remembered_language_filter():
    # Real app run: the picker still had "Vietnamese" when the target became Japanese.
    page = load()
    js(page, "window.presetFilter('Vietnamese'); 1")
    result = run(page, lambda: voice_list_script("Japanese"), {"voices"})
    assert result["status"] == "voices"
    assert result["data"]["library"] == ["Aiko - Calm Narrator"]
