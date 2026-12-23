"""Mở từng menu trên trang TTS (ngôn ngữ, giọng, audio effects) rồi in nội dung — chỉ đọc.

    python tools/probe_tts_menus.py <email>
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

HELPERS = r"""
const txt = (e) => (e.innerText || e.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim().slice(0, 80);
const vis = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
const attrs = (e) => Object.fromEntries(Object.entries({tag: e.tagName.toLowerCase(), text: txt(e),
  role: e.getAttribute('role'), testid: e.dataset.testid, aria: e.getAttribute('aria-label'),
  selected: e.getAttribute('aria-selected') ?? e.getAttribute('aria-checked'), state: e.getAttribute('data-state'),
  disabled: e.disabled || e.getAttribute('aria-disabled'), placeholder: e.getAttribute('placeholder')})
  .filter(([k, v]) => v !== null && v !== undefined && v !== '' && v !== false));
const press = (el) => {
  const r = el.getBoundingClientRect();
  const o = {bubbles: true, cancelable: true, composed: true, clientX: r.x + r.width / 2, clientY: r.y + r.height / 2,
             button: 0, buttons: 1, pointerId: 1, pointerType: 'mouse', isPrimary: true};
  el.dispatchEvent(new PointerEvent('pointerdown', o)); el.dispatchEvent(new MouseEvent('mousedown', o));
  el.dispatchEvent(new PointerEvent('pointerup', {...o, buttons: 0})); el.dispatchEvent(new MouseEvent('mouseup', {...o, buttons: 0}));
  el.dispatchEvent(new MouseEvent('click', {...o, buttons: 0}));
};
const popups = () => [...document.querySelectorAll('[role=listbox], [role=dialog], [role=menu], [data-radix-popper-content-wrapper]')].filter(vis);
"""
STEPS = [
    ("language", "press(document.querySelector('[role=combobox][aria-label=\"Language override\"]'))"),
    ("voice", "press(document.querySelector('[data-testid=tts-voice-selector]'))"),
    ("audio_effects", "press([...document.querySelectorAll('button')].find(b => txt(b) === 'Audio effects'))"),
]
DUMP = HELPERS + r"""
JSON.stringify(popups().map(p => ({popup: attrs(p),
  items: [...p.querySelectorAll('[role=option], [role=menuitem], [role=tab], [role=switch], [role=checkbox], button, input, h2, h3, label')]
    .filter(vis).map(attrs).slice(0, 150)})))
"""
PANEL_AFTER_EFFECTS = HELPERS + r"""
JSON.stringify((() => { const b = [...document.querySelectorAll('button')].find(b => txt(b) === 'Audio effects');
  let box = b; for (let i = 0; i < 4; i++) box = box.parentElement;
  return [...box.querySelectorAll('button, [role], input, label')].filter(vis).map(attrs); })())
"""

app = QApplication([])
view = QWebEngineView()
view.resize(1900, 1000)
page = QWebEnginePage(profile_for(account_id_for(sys.argv[1]), app), view)
view.setPage(page)
view.show()
out = {}
queue = list(STEPS)


def run_next() -> None:
    if not queue:
        print(json.dumps(out, indent=1, ensure_ascii=False))
        app.quit()
        return
    name, click = queue.pop(0)
    page.runJavaScript("{" + HELPERS + "try { " + click + "; 'ok' } catch (e) { 'ERR ' + e } }", 0, lambda r, name=name: (print("click", name, r, file=sys.stderr), QTimer.singleShot(3000, lambda: dump(name))))


def dump(name: str) -> None:
    script = PANEL_AFTER_EFFECTS if name == "audio_effects" else DUMP
    def done(result, name=name):
        print("dump", name, (result or "None")[:120], file=sys.stderr)
        out[name] = json.loads(result) if result else None
        # close popups (Escape) before the next step
        page.runJavaScript("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true})); "
                           "document.activeElement && document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));", 0,
                           lambda _r: QTimer.singleShot(1500, run_next))
    page.runJavaScript("{" + script + "}", 0, done)


page.loadFinished.connect(lambda ok: QTimer.singleShot(9000, run_next))
page.setUrl(QUrl("https://elevenlabs.io/app/speech-synthesis/text-to-speech"))
QTimer.singleShot(90000, app.quit)
app.exec()
del page, view
