"""Cấu hình trang Text to Speech của ElevenLabs (user, 2026-12-23).

DOM đo bằng tools/probe_tts*.py (docs/elevenlabs-dom.md). Mỗi script làm một
bước rồi trả JSON {"status": ...}; StepRunner chạy lại tới khi xong, như
vòng đăng nhập. Menu Radix mở bằng pointerdown, slider chỉnh bằng phím.
"""
from __future__ import annotations

import json
from typing import Callable

from PySide6.QtCore import QObject, QTimer, QUrl, Signal

TTS_URL = "https://elevenlabs.io/app/speech-synthesis/text-to-speech"
_TTS_PATH = "/app/speech-synthesis/text-to-speech"
AUTO_LANGUAGE = "Auto (Recommended)"

# Bảng đề xuất của user: (Stability %, Similarity %).
PRESETS: dict[str, tuple[int, int]] = {
    "Kể chuyện, storytelling": (35, 80),
    "Video viral, gây tò mò": (30, 80),
    "Tâm sự, truyền cảm hứng": (35, 85),
    "Review sản phẩm": (45, 80),
    "Kiến thức, giải thích": (50, 85),
    "Tin tức, phân tích": (65, 85),
    "Kể chuyện kinh dị, bí ẩn": (30, 80),
    "Phim tài liệu": (55, 85),
}

# Ô "Language override" trên trang (đo 2026-12-23): đúng tên ElevenLabs dùng.
LANGUAGES = (
    "Acehnese", "Afrikaans", "Amharic", "Antillean Creole", "Arabic", "Armenian", "Assamese",
    "Asturian", "Azerbaijani", "Balinese", "Baoulé", "Bashkir", "Basque", "Belarusian", "Bengali",
    "Betawi", "Bhili", "Bikol", "Bosnian", "Bulgarian", "Burmese", "Cantonese", "Catalan", "Cebuano",
    "Chichewa", "Chinese", "Croatian", "Czech", "Danish", "Dogri", "Dutch", "English", "Estonian",
    "Ewe", "Fang", "Filipino", "Finnish", "French", "Fula (Pulaar)", "Galician", "Georgian", "German",
    "Greek", "Gujarati", "Hausa", "Hebrew", "Hindi", "Hungarian", "Icelandic", "Ilocano",
    "Indonesian", "Irish", "Italian", "Jamaican Creole", "Japanese", "Javanese", "Kabyle", "Kamba",
    "Kannada", "Kashmiri", "Kazakh", "Khmer", "Kinyarwanda", "Kirghiz", "Konkani", "Korean", "Lao",
    "Latvian", "Lingala", "Lithuanian", "Luganda", "Luhya", "Luxembourgish", "Macedonian",
    "Makasar", "Malagasy", "Malay", "Malayalam", "Maltese", "Maori", "Marathi", "Mongolian",
    "Morisyen", "Nepali", "Norwegian", "Occitan", "Odia", "Okinawan", "Papiamento", "Pashto",
    "Persian", "Polish", "Portuguese", "Punjabi", "Romanian", "Russian", "Sasak", "Serbian", "Shona",
    "Sindhi", "Sinhala", "Slovak", "Slovenian", "Somali", "Sorani Kurdish", "Spanish", "Sukuma",
    "Sundanese", "Swahili", "Swedish", "Tajik", "Tamil", "Tatar", "Telugu", "Thai", "Tibetan",
    "Tigrinya", "Tswana", "Turkish", "Ukrainian", "Urdu", "Uyghur", "Uzbek", "Vietnamese", "Welsh",
    "Wolof", "Yoruba", "Zaza", "Zulu",
)


def is_tts_url(url: QUrl) -> bool:
    return url.host().casefold() == "elevenlabs.io" and url.path().startswith(_TTS_PATH)


_HELPERS = r"""
  const txt = (e) => ((e && (e.innerText || e.textContent || e.getAttribute('aria-label'))) || '')
    .replace(/\s+/g, ' ').trim();
  const vis = (e) => { if (!e) return false; const r = e.getBoundingClientRect();
    const s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden'; };
  const press = (el) => { const r = el.getBoundingClientRect();
    const o = {bubbles: true, cancelable: true, composed: true, clientX: r.x + r.width / 2,
      clientY: r.y + r.height / 2, button: 0, buttons: 1, pointerId: 1, pointerType: 'mouse', isPrimary: true};
    el.dispatchEvent(new PointerEvent('pointerdown', o)); el.dispatchEvent(new MouseEvent('mousedown', o));
    el.dispatchEvent(new PointerEvent('pointerup', {...o, buttons: 0}));
    el.dispatchEvent(new MouseEvent('mouseup', {...o, buttons: 0}));
    el.dispatchEvent(new MouseEvent('click', {...o, buttons: 0})); };
  const setValue = (field, value) => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(field, value);
    field.dispatchEvent(new Event('input', {bubbles: true}));
    field.dispatchEvent(new Event('change', {bubbles: true})); };
  const selector = () => document.querySelector('[data-testid="tts-voice-selector"]');
  // The voice picker; in a narrow window the settings panel is a role=dialog drawer too.
  const dialog = () => [...document.querySelectorAll('[role=dialog]')].find((d) => vis(d) &&
    [...d.querySelectorAll('h2')].some((h) => txt(h) === 'Select a voice')) || null;
  // Narrow window: the settings panel hides behind the "Settings" tab button.
  const openPanel = () => { const t = document.querySelector('[data-testid="tts-settings-tab"]');
    if (vis(t)) { press(t); return true; } return false; };
  const escape = () => [document.activeElement, document].forEach((t) => t && t.dispatchEvent(
    new KeyboardEvent('keydown', {key: 'Escape', bubbles: true})));
  // Voice rows: their "Use" button is labelled "Select <name>".
  const voiceNames = (dlg) => [...dlg.querySelectorAll('button[aria-label^="Select "]')].filter(vis)
    .map((b) => b.getAttribute('aria-label').slice(7).trim());
  const voiceRows = (dlg) => [...dlg.querySelectorAll('button[aria-label^="Select "]')].filter(vis)
    .map((b) => { let row = b; for (let i = 0; i < 6 && row.parentElement; i++) {
      row = row.parentElement; if (row.querySelector('[aria-label=Play]')) break; } return txt(row); });
  const tab = (dlg, name) => [...dlg.querySelectorAll('[role=tab]')].find((t) => txt(t) === name);
"""


def _script(body: str, **values: object) -> str:
    consts = "".join(f"  const {k} = {json.dumps(v, ensure_ascii=False)};\n" for k, v in values.items())
    return "JSON.stringify((() => {\n" + _HELPERS + consts + body + "\n})());"


def settings_script(language: str, stability: int, similarity: int) -> str:
    """Ngôn ngữ ("" = Auto), Stability/Similarity (%), rồi đọc model + audio effects để báo."""
    return _script(r"""
  const slider = (name) => document.querySelector(`[role=slider][aria-label="${name}"]`);
  const st = slider('Stability'), si = slider('Similarity');
  const lang = document.querySelector('[role=combobox][aria-label="Language override"]');
  const model = document.querySelector('[data-testid="tts-model-selector"]');
  if (!vis(st) || !vis(si) || !lang || !model) return {status: openPanel() ? 'panel-opening' : 'loading'};
  const wanted = language || autoLanguage;
  if (txt(lang) !== wanted) {
    const options = [...document.querySelectorAll('[role=listbox] [role=option]')].filter(vis);
    if (options.length) {
      const option = options.find((o) => language ? o.getAttribute('aria-label') === language
                                                  : txt(o) === autoLanguage);
      if (!option) return {status: 'language-missing'};
      press(option);
      return {status: 'language-picked'};
    }
    press(lang);
    return {status: 'language-opening'};
  }
  // Radix slider: keys move the thumb; React shows the new value a moment later,
  // so the keys go one at a time and the next step reads the result.
  window.__ttsAdjusting = window.__ttsAdjusting || {};
  for (const [s, target, key] of [[st, stability, 'stability'], [si, similarity, 'similarity']]) {
    const current = Math.round(+s.getAttribute('aria-valuenow') * 100);
    if (current === target) continue;
    if (!window.__ttsAdjusting[key]) {
      window.__ttsAdjusting[key] = true;
      const tick = (n) => {
        const now = Math.round(+s.getAttribute('aria-valuenow') * 100);
        if (now === target || n > 120) { delete window.__ttsAdjusting[key]; return; }
        const far = Math.abs(target - now) >= 10;
        const key2 = now < target ? (far ? 'PageUp' : 'ArrowRight') : (far ? 'PageDown' : 'ArrowLeft');
        s.focus();
        s.dispatchEvent(new KeyboardEvent('keydown', {key: key2, bubbles: true}));
        setTimeout(() => tick(n + 1), 60);
      };
      tick(0);
    }
    return {status: 'adjusting-' + key};
  }
  const fx = [...document.querySelectorAll('button')].find((b) => vis(b) && txt(b) === 'Audio effects');
  if (fx && fx.getAttribute('aria-expanded') !== 'true' && fx.dataset.state !== 'open') {
    press(fx);
    return {status: 'effects-opening'};
  }
  // Effects sit between the "Audio effects" header and "Output Format": only "Add effect" = off.
  const buttons = [...document.querySelectorAll('button')].filter(vis);
  const from = buttons.indexOf(fx), to = buttons.findIndex((b) => txt(b) === 'Output Format');
  const effects = from >= 0 && to > from
    ? buttons.slice(from + 1, to).map(txt).filter((t) => t && t !== 'Add effect') : [];
  return {status: 'settings-done', model: txt(model), effects};
""", language=language, stability=stability, similarity=similarity, autoLanguage=AUTO_LANGUAGE)


def voice_list_script(language: str) -> str:
    """Mở bộ chọn giọng, lọc ngôn ngữ + loại giọng tính giá riêng, đọc 2 tab rồi đóng. Không chọn giọng."""
    return _script(r"""
  const dlg = dialog();
  if (!dlg) {
    if (!vis(selector())) return {status: openPanel() ? 'panel-opening' : 'loading'};
    press(selector());
    return {status: 'picker-opening'};
  }
  // The picker remembers its language filter: a different one shows its name plus a
  // "Clear languages" button, and the chip only says "Select Language" once cleared.
  const filter = [...dlg.querySelectorAll('button')].find((b) => vis(b) &&
    (txt(b) === 'Select Language' || txt(b) === language));
  if (!filter) {
    const clear = [...dlg.querySelectorAll('button[aria-label="Clear languages"]')].find(vis);
    if (clear) { press(clear); return {status: 'filter-clearing'}; }
    return {status: 'picker-loading'};
  }
  if (txt(filter) !== language) {
    const option = [...document.querySelectorAll('[role=option], [role=menuitem], [cmdk-item]')]
      .filter(vis).find((o) => txt(o) === language);
    if (option) { press(option); return {status: 'filter-language'}; }
    press(filter);
    return {status: 'filter-opening'};
  }
  // Free plan: voices with a custom credit rate are "not available for free users".
  // The filter is the aria-pressed "Exclude" toggle inside the "Custom rates" section
  // (the section header / chevron also say "Exclude" once it is on: never press those).
  // The picker remembers it, so press only while it is off.
  const exclude = [...dlg.querySelectorAll('button[aria-pressed]')].find((b) => vis(b) && txt(b) === 'Exclude');
  if (!exclude || exclude.getAttribute('aria-pressed') !== 'true') {
    if (exclude) { press(exclude); return {status: 'rates-excluded'}; }
    const header = [...dlg.querySelectorAll('button')].find((b) => vis(b) &&
      [...b.querySelectorAll('span')].some((sp) => sp.textContent.trim() === 'Custom rates'));
    if (!header) return {status: 'picker-loading'};
    press(header);
    return {status: 'rates-opening'};
  }
  // The picker remembers the search box too (a voice pick leaves its name there).
  const search = [...dlg.querySelectorAll('input')].find((i) => vis(i) && /start typing/i.test(i.placeholder || ''));
  if (search && search.value) { setValue(search, ''); return {status: 'search-clearing'}; }
  const explore = tab(dlg, 'Explore'), mine = tab(dlg, 'My voices');
  if (dlg.dataset.ttsLibrary === undefined) {
    if (explore && explore.getAttribute('aria-selected') !== 'true') { press(explore); return {status: 'tab-explore'}; }
    // The list reloads after each filter/search change and fills in batches (real run:
    // 8 of 30 rows at first): take it once every row is in the language and the count
    // has not changed for 2 s, or after 20 s whatever is there.
    const rows = voiceRows(dlg);
    const now = Date.now();
    if (!dlg.dataset.ttsStart) dlg.dataset.ttsStart = now;
    if (String(rows.length) !== dlg.dataset.ttsCount) { dlg.dataset.ttsCount = rows.length; dlg.dataset.ttsSince = now; }
    const settled = rows.length > 0 && rows.every((r) => r.includes(language)) && now - dlg.dataset.ttsSince >= 2000;
    if (!settled && now - dlg.dataset.ttsStart < 20000) return {status: 'library-loading'};
    dlg.dataset.ttsLibrary = JSON.stringify(voiceNames(dlg).filter((_, i) => rows[i].includes(language)));
  }
  if (mine && mine.getAttribute('aria-selected') !== 'true') { press(mine); return {status: 'tab-mine'}; }
  if (!dlg.dataset.ttsMineSettled) { dlg.dataset.ttsMineSettled = '1'; return {status: 'default-loading'}; }
  const result = {status: 'voices', library: JSON.parse(dlg.dataset.ttsLibrary), default: voiceNames(dlg)};
  escape();
  return result;
""", language=language)


def voice_select_script(name: str) -> str:
    """Chọn giọng theo tên đầy đủ ("Tên - mô tả"): tìm ở Explore rồi My voices, bấm Use."""
    return _script(r"""
  const sel = selector();
  if (!sel) return {status: openPanel() ? 'panel-opening' : 'loading'};
  if (txt(sel) === name || sel.getAttribute('aria-label') === 'Select voice - ' + name) {
    if (dialog()) escape();
    return {status: 'voice-done'};
  }
  const dlg = dialog();
  if (!dlg) {
    if (!vis(sel)) return {status: openPanel() ? 'panel-opening' : 'loading'};
    press(sel);
    return {status: 'picker-opening'};
  }
  // The picker remembers its tab (the list job leaves it on "My voices"): start at Explore.
  const explore = tab(dlg, 'Explore');
  if (!dlg.dataset.ttsPhase) {
    dlg.dataset.ttsPhase = 'explore';
    if (explore && explore.getAttribute('aria-selected') !== 'true') { press(explore); return {status: 'voice-tab'}; }
  }
  const search = [...dlg.querySelectorAll('input')].find((i) => vis(i) && /start typing|search/i.test(i.placeholder || '')
    && !/languages/i.test(i.placeholder || ''));
  if (!search) return {status: 'picker-loading'};
  const short = name.split(/ [-–] /)[0];
  if (search.value !== short) { setValue(search, short); return {status: 'voice-searching'}; }
  const use = [...dlg.querySelectorAll('button[aria-label^="Select "]')].filter(vis)
    .find((b) => b.getAttribute('aria-label').slice(7).trim() === name);
  if (use) { press(use); return {status: 'voice-picked'}; }
  const waited = +(dlg.dataset.ttsWait || 0) + 1;
  dlg.dataset.ttsWait = waited;
  const mine = tab(dlg, 'My voices');
  if (waited > 4 && dlg.dataset.ttsPhase === 'explore' && mine) {
    press(mine); dlg.dataset.ttsWait = 0; dlg.dataset.ttsPhase = 'mine';
    return {status: 'voice-tab'};
  }
  return {status: 'voice-waiting'};
""", name=name)


class StepRunner(QObject):
    """Chạy ``script()`` trên trang TTS mỗi ``retry_ms`` tới khi trạng thái thuộc ``done``."""

    progress = Signal(str)
    # (trạng thái cuối, dữ liệu kèm theo). "failed": hết lượt; "left-page": rời trang TTS.
    finished = Signal(str, dict)

    def __init__(
        self,
        page,
        script: Callable[[], str],
        done: set[str],
        parent: QObject | None = None,
        *,
        retry_ms: int = 700,
        max_attempts: int = 60,
    ) -> None:
        super().__init__(parent)
        self._page = page
        self._script = script
        self._done = done
        self._retry_ms = retry_ms
        self._max_attempts = max_attempts
        self._generation = 0
        self._attempts = 0
        self._last = ""

    def start(self) -> None:
        self._generation += 1
        self._attempts = 0
        self._last = ""
        self._step(self._generation)

    def stop(self) -> None:
        self._generation += 1

    def _finish(self, status: str, data: dict) -> None:
        self._generation += 1
        self.finished.emit(status, data)

    def _step(self, generation: int) -> None:
        if generation != self._generation:
            return
        try:
            on_page = is_tts_url(self._page.url())
        except RuntimeError:  # page deleted
            on_page = False
        if not on_page:
            self._finish("left-page", {})
            return
        self._attempts += 1
        self._page.runJavaScript(
            self._script(), 0, lambda result, current=generation: self._on_result(current, result)
        )

    def _on_result(self, generation: int, result: object) -> None:
        if generation != self._generation:
            return
        try:
            data = json.loads(result)
            status = str(data.pop("status", ""))
        except (TypeError, ValueError, AttributeError):
            data, status = {}, ""
        if status in self._done:
            self._finish(status, data)
            return
        if status != self._last:
            self.progress.emit(status)
        self._last = status
        if self._attempts >= self._max_attempts:
            self._finish("failed", {"last": status})
            return
        QTimer.singleShot(self._retry_ms, lambda current=generation: self._step(current))
