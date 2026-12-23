"""Profile trình duyệt theo tài khoản + trang có popup (port từ Cinemax Studio)."""
from __future__ import annotations

import re

from PySide6.QtCore import QObject, Qt
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineScript
from PySide6.QtWebEngineWidgets import QWebEngineView

import accounts
from tts_setup import AUTH_HOOK

_profiles: dict[str, QWebEngineProfile] = {}


def profile_for(account_id: str, parent: QObject) -> QWebEngineProfile:
    """Cookie và storage riêng của một tài khoản, lưu trên đĩa giữa các lần mở app."""
    profile = _profiles.get(account_id)
    if profile is None:
        root = accounts.APP_DIR / "profiles" / account_id
        profile = QWebEngineProfile(f"ElevenLabs_{account_id}", parent)
        profile.setPersistentStoragePath(str(root / "storage"))
        profile.setCachePath(str(root / "cache"))
        profile.setPersistentCookiesPolicy(QWebEngineProfile.ForcePersistentCookies)
        # Google refuses OAuth in "embedded" browsers: look like plain Chrome.
        profile.setHttpUserAgent(re.sub(r"\s*QtWebEngine/\S+", "", profile.httpUserAgent()))
        hook = QWebEngineScript()  # lets voice_preload_script call the API like the page does
        hook.setName("xi-auth")
        hook.setSourceCode(AUTH_HOOK)
        hook.setInjectionPoint(QWebEngineScript.DocumentCreation)
        hook.setWorldId(QWebEngineScript.MainWorld)
        profile.scripts().insert(hook)
        _profiles[account_id] = profile
    return profile


class BrowserPage(QWebEnginePage):
    """Popup đăng nhập (Google/Apple) mở thành cửa sổ thật, cùng profile."""

    def __init__(self, profile: QWebEngineProfile, parent=None) -> None:
        super().__init__(profile, parent)
        self.popups: list[QWebEngineView] = []

    def createWindow(self, _window_type):  # type: ignore[override]
        popup = QWebEngineView()
        popup.setAttribute(Qt.WA_DeleteOnClose)
        popup_page = BrowserPage(self.profile(), popup)
        popup.setPage(popup_page)
        popup.setWindowTitle("Đăng nhập ElevenLabs")
        popup.resize(920, 760)
        popup.show()
        self.popups.append(popup)
        popup.destroyed.connect(lambda: self.popups.remove(popup) if popup in self.popups else None)
        return popup_page
