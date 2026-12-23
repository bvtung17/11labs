"""Đo DOM trang đăng nhập ElevenLabs (Task 1).

    python tools/probe_signin.py          # cửa sổ thật: đăng nhập tay, xem log URL
    python tools/probe_signin.py --dump   # offscreen: in input/button/iframe rồi thoát
"""
import json
import os
import sys
from pathlib import Path

if "--dump" in sys.argv:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication

DUMP_JS = """JSON.stringify({
  url: location.href,
  inputs: [...document.querySelectorAll('input')].map(e => ({name: e.name, type: e.type,
    id: e.id, autocomplete: e.autocomplete, placeholder: e.placeholder,
    testid: e.dataset.testid || ''})),
  buttons: [...document.querySelectorAll('button, [role=button], a[href*="sign"]')].map(e => ({
    text: (e.innerText || e.getAttribute('aria-label') || '').trim().slice(0, 60),
    type: e.type || '', testid: e.dataset.testid || '', href: e.getAttribute('href') || ''})),
  iframes: [...document.querySelectorAll('iframe')].map(e => e.src),
  scripts: [...document.querySelectorAll('script[src]')].map(e => e.src)
    .filter(s => /captcha|turnstile|challenge/i.test(s)),
})"""

app = QApplication(sys.argv)
root = Path(os.environ["APPDATA"]) / "ElevenLabsTool" / "profiles" / "probe"
profile = QWebEngineProfile("ElevenLabs_probe")
profile.setPersistentStoragePath(str(root / "storage"))
profile.setCachePath(str(root / "cache"))
profile.setPersistentCookiesPolicy(QWebEngineProfile.ForcePersistentCookies)
view = QWebEngineView()
page = QWebEnginePage(profile, view)
view.setPage(page)
page.urlChanged.connect(lambda url: print("URL", url.toString(), flush=True))


def dump() -> None:
    page.runJavaScript(DUMP_JS, lambda r: (print(json.dumps(json.loads(r), indent=1)), app.quit()))


if "--dump" in sys.argv:
    page.loadFinished.connect(lambda ok: QTimer.singleShot(8000, dump))
else:
    view.resize(1100, 820)
    view.show()
page.setUrl(QUrl("https://elevenlabs.io/app/sign-in"))
sys.exit(app.exec())
