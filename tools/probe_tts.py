"""Đo DOM trang Text to Speech (đã đăng nhập) — chỉ đọc, không đổi gì.

    python tools/probe_tts.py <email trong config> [url]
"""
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication

from accounts import account_id_for
from browser import profile_for

DUMP = r"""JSON.stringify((() => {
  const txt = (e) => (e.innerText || e.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim().slice(0, 60);
  const vis = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const attrs = (e) => ({tag: e.tagName.toLowerCase(), text: txt(e), role: e.getAttribute('role') || '',
    testid: e.dataset.testid || '', id: e.id || '', aria: e.getAttribute('aria-label') || '',
    expanded: e.getAttribute('aria-expanded'), checked: e.getAttribute('aria-checked') ?? e.getAttribute('data-state'),
    value: e.getAttribute('aria-valuenow'), min: e.getAttribute('aria-valuemin'), max: e.getAttribute('aria-valuemax'),
    href: e.getAttribute('href') || ''});
  return {
    url: location.href,
    tts_links: [...document.querySelectorAll('a')].filter(a => /text to speech/i.test(txt(a))).map(attrs),
    sliders: [...document.querySelectorAll('[role=slider], input[type=range]')].filter(vis).map(attrs),
    switches: [...document.querySelectorAll('[role=switch], input[type=checkbox]')].filter(vis).map(attrs),
    comboboxes: [...document.querySelectorAll('[role=combobox], select, button[aria-haspopup]')].filter(vis).map(attrs),
    testids: [...new Set([...document.querySelectorAll('[data-testid]')].filter(vis).map(e => e.dataset.testid))],
    labels: [...document.querySelectorAll('label, h2, h3, p, span')].filter(vis)
      .map(txt).filter(t => /^(voice|model|stability|similarity|language|audio effects|output format|speed|style)/i.test(t)),
    panel: (() => {
      const label = [...document.querySelectorAll('*')].find(e => e.children.length === 0 && /^stability$/i.test(txt(e)) && vis(e));
      if (!label) return null;
      let box = label; for (let i = 0; i < 12 && box.parentElement; i++) {
        box = box.parentElement; if (/output format/i.test(box.innerText) && /voice/i.test(box.innerText)) break; }
      return [...box.querySelectorAll('button, [role], input, select, label')].filter(vis).map(attrs);
    })(),
  };
})())"""

app = QApplication([])
email = sys.argv[1]
url = sys.argv[2] if len(sys.argv) > 2 else "https://elevenlabs.io/app/speech-synthesis/text-to-speech"
view = QWebEngineView()
view.resize(1900, 1000)
page = QWebEnginePage(profile_for(account_id_for(email), app), view)
view.setPage(page)
view.show()


def dump() -> None:
    page.runJavaScript(DUMP, 0, lambda r: (print(json.dumps(json.loads(r), indent=1, ensure_ascii=False)), app.quit()))


page.loadFinished.connect(lambda ok: QTimer.singleShot(9000, dump))
page.setUrl(QUrl(url))
QTimer.singleShot(60000, app.quit)
app.exec()
del page, view
