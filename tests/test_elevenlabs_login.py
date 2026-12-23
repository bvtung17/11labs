import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QObject, QTimer, QUrl, Signal
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])

from elevenlabs_login import LoginAutofill, is_signed_in_url, is_signin_url, login_script

FIXTURES = Path(__file__).parent / "fixtures"
SIGNIN = "https://elevenlabs.io/app/sign-in"


def wait(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def load(fixture: str, url: str = SIGNIN) -> QWebEnginePage:
    page = QWebEnginePage()
    loop = QEventLoop()
    page.loadFinished.connect(loop.quit)
    page.setHtml((FIXTURES / fixture).read_text(encoding="utf-8"), QUrl(url))
    QTimer.singleShot(10000, loop.quit)
    loop.exec()
    return page


def js(page: QWebEnginePage, script: str):
    box = {}
    loop = QEventLoop()
    page.runJavaScript(script, 0, lambda result: (box.setdefault("r", result), loop.quit()))
    QTimer.singleShot(5000, loop.quit)
    loop.exec()
    return box.get("r")


def total_clicks(page) -> int:
    return sum(json.loads(js(page, "JSON.stringify(window.clicks || {})")).values())


def step(page, email="me@x.com", password="pw", **kwargs) -> str:
    before = total_clicks(page)
    status = json.loads(js(page, login_script(email, password, **kwargs)))["status"]
    # The script clicks after 150 ms, but a hidden page clamps timers to ~1 s or more:
    # wait for the click itself, else a short settle so a stray click would show.
    deadline = 5000 if status.startswith("submitted") else 1100
    waited = 0
    while waited < deadline and not (status.startswith("submitted") and total_clicks(page) > before):
        wait(100)
        waited += 100
    return status


def fields(page) -> list:
    return json.loads(js(page, "JSON.stringify([...document.querySelectorAll('input')].map(e => e.value))"))


def clicks(page) -> dict:
    return json.loads(js(page, "JSON.stringify(window.clicks)"))


def test_fills_and_submits_once():
    page = load("signin.html")
    assert step(page) == "submitted-password"
    assert fields(page) == ["", "", "me@x.com", "pw"]  # only the visible copy
    assert clicks(page) == {"google": 0, "signin": 1}
    assert step(page) == "waiting-password"
    assert clicks(page) == {"google": 0, "signin": 1}


def test_wrong_password_submits_once():
    page = load("signin.html")
    for _ in range(5):
        step(page)
    # React may re-render the button after an error: the marker must survive that.
    js(page, "const b = document.createElement('button'); b.type = 'submit';"
             " b.setAttribute('data-testid', 'sign-in-submit-button');"
             " b.onclick = () => window.clicks.signin++;"
             " document.querySelectorAll('[data-testid=sign-in-submit-button]')[1].replaceWith(b)")
    step(page)
    assert clicks(page)["signin"] == 1


def test_missing_password_status():
    page = load("signin.html")
    assert step(page, password="") == "missing-password"
    assert fields(page)[3] == ""
    assert clicks(page) == {"google": 0, "signin": 0}


def test_missing_email_status():
    page = load("signin.html")
    assert step(page, email="") == "missing-username"
    assert clicks(page)["signin"] == 0


def test_hidden_hcaptcha_is_not_verification():
    assert step(load("signin.html")) == "submitted-password"


def test_visible_captcha_is_verification():
    page = load("signin_captcha.html")
    assert step(page) == "verification-required"
    assert clicks(page) == {"google": 0, "signin": 0}


def test_app_path_is_authenticated():
    assert step(load("app_home.html", "https://elevenlabs.io/app/home")) == "authenticated"


def test_url_helpers():
    assert is_signin_url(QUrl("https://elevenlabs.io/app/sign-in"))
    assert is_signin_url(QUrl("https://elevenlabs.io/app/sign-in/?redirect=x"))
    assert not is_signin_url(QUrl("https://elevenlabs.io/app/sign-in/forgot-password"))
    assert not is_signin_url(QUrl("https://evil.com/app/sign-in"))
    assert is_signed_in_url(QUrl("https://elevenlabs.io/app/home"))
    assert not is_signed_in_url(QUrl("https://elevenlabs.io/app/sign-up"))
    assert not is_signed_in_url(QUrl("https://elevenlabs.io/"))


class FakePage(QObject):
    loadFinished = Signal(bool)
    urlChanged = Signal(QUrl)

    def __init__(self, answer: str = "no-form") -> None:
        super().__init__()
        self._url = QUrl(SIGNIN)
        self.answer = answer
        self.callbacks = []

    def url(self):
        return self._url

    def runJavaScript(self, script, world, callback):
        self.callbacks.append(callback)
        if self.answer:
            QTimer.singleShot(0, lambda: callback(json.dumps({"status": self.answer})))


def test_stale_generation_ignored():
    page = FakePage(answer="")
    autofill = LoginAutofill(page, lambda: ("a@b.c", "pw"))
    seen = []
    autofill.status_changed.connect(seen.append)
    autofill.start()
    autofill.stop()
    page.callbacks[0](json.dumps({"status": "authenticated"}))
    assert autofill.state == "" and seen == []


def test_gives_up_after_max_attempts():
    page = FakePage(answer="no-form")
    autofill = LoginAutofill(page, lambda: ("a@b.c", "pw"), retry_ms=0, max_attempts=3)
    autofill.start()
    wait(200)
    assert autofill.state == "failed" and len(page.callbacks) == 3


def test_restarts_on_spa_redirect_to_signin():
    page = FakePage(answer="authenticated")
    page._url = QUrl("https://elevenlabs.io/app")
    autofill = LoginAutofill(page, lambda: ("a@b.c", "pw"))
    page.loadFinished.emit(True)
    assert page.callbacks == []  # not on the sign-in page: nothing runs
    page._url = QUrl(SIGNIN)
    page.urlChanged.emit(page._url)
    wait(50)
    assert len(page.callbacks) == 1 and autofill.state == "authenticated"


def test_script_refuses_other_origin():
    page = load("signin.html", "https://evil.example/app/sign-in")
    assert step(page) == "no-form"
    assert fields(page) == ["", "", "", ""]


def test_no_injection_after_leaving_signin():
    page = FakePage(answer="no-form")
    autofill = LoginAutofill(page, lambda: ("a@b.c", "pw"), retry_ms=0, max_attempts=5)
    autofill.start()
    page._url = QUrl("https://evil.example/login")
    wait(100)
    assert len(page.callbacks) == 1


def test_signed_in_url_ends_loop_without_injection():
    page = FakePage(answer="no-form")
    autofill = LoginAutofill(page, lambda: ("a@b.c", "pw"), retry_ms=0, max_attempts=5)
    autofill.start()
    page._url = QUrl("https://elevenlabs.io/app/home")
    wait(100)
    assert len(page.callbacks) == 1 and autofill.state == "authenticated"


def test_no_resubmit_after_reload():
    page = FakePage(answer="submitted-password")
    page.scripts = []
    original = page.runJavaScript
    page.runJavaScript = lambda s, w, cb: (page.scripts.append(s), original(s, w, cb))
    autofill = LoginAutofill(page, lambda: ("a@b.c", "pw"), retry_ms=10_000)
    autofill.start()
    wait(50)
    page.loadFinished.emit(True)  # ElevenLabs reloaded after a failed login
    wait(50)
    assert "const allowSubmit = true" in page.scripts[0]
    assert "const allowSubmit = false" in page.scripts[-1]
    autofill.allow_submit_again()
    autofill.start()
    assert "const allowSubmit = true" in page.scripts[-1]


def test_disallowed_submit_does_not_click():
    page = load("signin.html")
    status = json.loads(js(page, login_script("me@x.com", "pw", allow_submit=False)))["status"]
    wait(1100)
    assert status == "waiting-password"
    assert clicks(page)["signin"] == 0


def test_authenticator_code_is_verification():
    page = load("signin_2fa.html")
    assert step(page) == "verification-required"
    assert clicks(page)["signin"] == 0


def test_authenticator_text_is_verification():
    assert step(load("signin_2fa_text.html")) == "verification-required"


def test_fills_otp_and_submits_once():
    page = load("signin_2fa.html")
    assert step(page, otp="123456") == "submitted-otp"
    assert fields(page) == ["123456"]
    assert clicks(page)["signin"] == 1
    assert step(page, otp="654321") == "waiting-otp"
    assert clicks(page)["signin"] == 1


def test_fills_otp_digit_boxes():
    page = load("signin_2fa_boxes.html")
    assert step(page, otp="123456") == "submitted-otp"
    assert fields(page) == list("123456")
    assert clicks(page) == {"google": 0, "signin": 1}


def test_otp_not_resubmitted_when_disallowed():
    page = load("signin_2fa.html")
    assert step(page, otp="123456", allow_otp=False) == "waiting-otp"
    assert fields(page) == [""] and clicks(page)["signin"] == 0


def test_otp_ignored_on_password_page():
    page = load("signin.html")
    assert step(page, otp="123456") == "submitted-password"
    assert fields(page) == ["", "", "me@x.com", "pw"]


def test_autofill_passes_fresh_otp_and_blocks_resubmit():
    page = FakePage(answer="submitted-otp")
    page.scripts = []
    original = page.runJavaScript
    page.runJavaScript = lambda s, w, cb: (page.scripts.append(s), original(s, w, cb))
    autofill = LoginAutofill(page, lambda: ("a@b.c", "pw"), otp=lambda: "987654", retry_ms=10_000)
    autofill.start()
    wait(50)
    assert '"987654"' in page.scripts[0] and "const allowOtp = true" in page.scripts[0]
    page.loadFinished.emit(True)
    wait(50)
    assert "const allowOtp = false" in page.scripts[-1]
    autofill.allow_submit_again()
    autofill.start()
    assert "const allowOtp = true" in page.scripts[-1]


def test_real_2fa_step_with_sign_in_form_still_mounted():
    page = load("signin_2fa_real.html")
    assert step(page, otp="123456") == "submitted-otp"
    assert js(page, "document.getElementById('otp').value") == "123456"
    assert clicks(page) == {"google": 0, "signin": 0, "confirm": 1}
    assert fields(page)[1] == ""  # password not typed again


def test_real_2fa_step_without_secret_asks_user():
    page = load("signin_2fa_real.html")
    assert step(page) == "verification-required"
    assert clicks(page)["signin"] == 0
