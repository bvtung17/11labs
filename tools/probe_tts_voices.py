"""Đo bộ chọn giọng (lọc ngôn ngữ, tab My voices) và thử slider bằng phím — chạy trên profile bản sao.

    python tools/probe_tts_voices.py <email> <Language>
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

H = r"""
const txt = (e) => (e.innerText || e.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim().slice(0, 160);
const vis = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
const press = (el) => { const r = el.getBoundingClientRect();
  const o = {bubbles: true, cancelable: true, composed: true, clientX: r.x + r.width / 2, clientY: r.y + r.height / 2,
             button: 0, buttons: 1, pointerId: 1, pointerType: 'mouse', isPrimary: true};
  el.dispatchEvent(new PointerEvent('pointerdown', o)); el.dispatchEvent(new MouseEvent('mousedown', o));
  el.dispatchEvent(new PointerEvent('pointerup', {...o, buttons: 0})); el.dispatchEvent(new MouseEvent('mouseup', {...o, buttons: 0}));
  el.dispatchEvent(new MouseEvent('click', {...o, buttons: 0})); };
const dialog = () => [...document.querySelectorAll('[role=dialog]')].find(vis);
const rows = () => [...dialog().querySelectorAll('button[aria-label^="Select "]')].filter(vis).map((b) => {
  let row = b; for (let i = 0; i < 6 && row.parentElement; i++) { row = row.parentElement; if (row.querySelector('[aria-label=Play]')) break; }
  return {use: b.getAttribute('aria-label'), row: txt(row)}; });
"""
LANG = sys.argv[2]
STEPS = [
    ("open_picker", "press(document.querySelector('[data-testid=tts-voice-selector]')); 'ok'", 3000),
    ("toggle_state", r"""const t = [...dialog().querySelectorAll('button[aria-pressed]')].filter(b => txt(b) === 'Exclude');
      const pill = dialog().querySelector('[data-testid=filter-section-selection-pill]');
      JSON.stringify({toggles: t.map(b => ({pressed: b.getAttribute('aria-pressed'), vis: vis(b)})), pills: [...dialog().querySelectorAll('[data-testid=filter-section-selection-pill]')].map(p => p.textContent),
        search: [...dialog().querySelectorAll('input')].map(i => i.value)})""", 300),
]

app = QApplication([])
view = QWebEngineView()
view.resize(1900, 1000)
page = QWebEnginePage(profile_for(account_id_for(sys.argv[1]), app), view)
view.setPage(page)
view.show()
queue = list(STEPS)


def run_next() -> None:
    if not queue:
        app.quit()
        return
    name, script, delay = queue.pop(0)

    def done(result, name=name, delay=delay):
        print(f"===== {name}\n{result}", flush=True)
        QTimer.singleShot(delay, run_next)
    page.runJavaScript("{" + H + "try { " + script + " } catch (e) { 'ERR ' + e } }", 0, done)


page.loadFinished.connect(lambda ok: QTimer.singleShot(9000, run_next))
page.setUrl(QUrl("https://elevenlabs.io/app/speech-synthesis/text-to-speech"))
QTimer.singleShot(120000, app.quit)
app.exec()
del page, view
