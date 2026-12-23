# Nhúng ElevenLabs Web + tự đăng nhập theo danh sách tài khoản — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** App desktop mới (`d:\Code\11labs`) nhúng `https://elevenlabs.io/app` và tự đăng nhập bằng một tài khoản chọn từ danh sách tài khoản đã cấu hình.

**Architecture:** Port nguyên mẫu ChatGPT Web của Cinemax Studio, chỉ lấy phần nhúng + đăng nhập: mỗi tài khoản một `QWebEngineProfile` lưu cookie trên đĩa, danh sách email/mật khẩu nạp từ file config `config/accounts.json` (quyết định của user 2026-12-23), một script JS chạy lặp (mỗi 1.2 s, tối đa 20 lần) trả về trạng thái JSON (`submitted-*` / `authenticated` / `verification-required` / `missing-*`). Không port bridge auto (gửi prompt, tải file) — chưa có yêu cầu.

**Tech Stack:** Python 3.11+, PySide6 (QtWebEngine), pytest. Không thêm dependency nào khác.

**Spec:** yêu cầu của user trong hội thoại 2026-12-23 + phần "Bối cảnh đã đọc" bên dưới.

## Bối cảnh đã đọc

### Flow nhúng ChatGPT trong `D:\Code\Bilibili-High-Quality-Downloader` (tab "Biên tập bản dịch")

| Thành phần | File nguồn | Vai trò | Port sang |
|---|---|---|---|
| Profile theo tài khoản | `src/web_srt_translation_widget.py:1174-1183` `_profile_by_key` | `QWebEngineProfile(name)` + `setPersistentStoragePath` + `setCachePath` + `ForcePersistentCookies`, thư mục `%APPDATA%\…\web_srt_profiles\<key>` | `src/browser.py` |
| Trang + popup | `web_srt_translation_widget.py:442-489` `BrowserPage` | `createWindow` mở popup cùng profile (OAuth Google/Apple) | `src/browser.py` |
| Script đăng nhập | `web_srt_translation_widget.py:206-319` `chatgpt_login_script` | Mỗi lần chạy làm 1 bước: thấy composer → `authenticated`; thấy OTP/captcha → `verification-required`; điền mật khẩu/email bằng native setter + `input/change/blur`; bấm submit một lần (đánh dấu `data-cinemax-auto-submitted`) | `src/elevenlabs_login.py` |
| Vòng lặp autofill | `src/chatgpt_login_autofill.py` `ChatGptLoginAutofill` | `loadFinished` → nếu host thuộc login hosts → chạy script, retry `1200 ms`, tối đa `20` lần, chống chạy chồng bằng `_generation` | `src/elevenlabs_login.py` |
| Danh sách tài khoản | `src/chatgpt_accounts.py` | `account_id` ổn định → credential target + profile key | `src/accounts.py` |
| Lưu bí mật | `src/credential_store.py:263-341` `read_credential`/`write_credential` | ctypes `CredReadW/CredWriteW/CredDeleteW`, generic, persist local machine | `src/credential_store.py` (copy nguyên 2 hàm + struct) |
| UI tài khoản | `src/chatgpt_accounts_dialog.py`, `src/chatgpt_login_window.py` | Bảng email/mật khẩu, nút "Kết nối" mở cửa sổ đăng nhập trên profile của tài khoản | `src/accounts_dialog.py`, `src/main_window.py` |

Bridge auto (`chatgpt_web_bridge.py`, 6.9k dòng) không port: chỉ cần khi có flow gửi việc cho ElevenLabs.

### ElevenLabs web (đọc 2026-12-23)

- Trang sign-in: `https://elevenlabs.io/app/sign-in` (không redirect). Nút "Log in" trên homepage trỏ tới đó hoặc `/app`.
- Form có nhãn Email + Password + nút "Sign in", có vẻ **một bước** (email và mật khẩu cùng trang) — chưa xác nhận.
- Đăng nhập khác: Google, Apple, SSO (`/app/sso`). Link phụ: `/app/sign-in/forgot-password`, `/app/sign-up`.
- **Form do JS render**: HTML thô chỉ ~565 ký tự → thuộc tính input (name/type/autocomplete), captcha, URL sau đăng nhập **chưa xác định**. Task 1 đo những thứ này trước khi viết selector.

## Global Constraints

- Windows only; chạy từ source: `.venv\Scripts\python.exe src\main.py`.
- `requirements.txt` chỉ có `PySide6` và `pytest`.
- Danh sách tài khoản: `config/accounts.json` (cạnh `src/`), dạng `{"accounts": [{"email": "...", "password": "..."}]}`. File này nằm trong `.gitignore`; repo chỉ có `config/accounts.example.json`. Không bao giờ log mật khẩu.
- Dữ liệu app: `%APPDATA%\ElevenLabsTool\` — `profiles\<account_id>\{storage,cache}`, `state.json` (tài khoản chọn lần cuối). `account_id` = 12 ký tự đầu sha1 của email đã `strip().casefold()` → ổn định khi đổi thứ tự/mật khẩu trong config.
- UI text tiếng Việt, theo giọng của Cinemax Studio.
- `src/` phẳng, import ngang hàng bằng tên trần; test tự chèn `src/` vào `sys.path` (giống repo nguồn, không `conftest.py`).
- Retry đăng nhập: `LOGIN_RETRY_MS = 1200`, `LOGIN_MAX_ATTEMPTS = 20` (giữ như ChatGPT).
- App không bao giờ tự giải captcha / OTP: trả `verification-required` và để người dùng làm trên trang.

## Review Focus

1. **Captcha / "verify you are human" trên sign-in** → trạng thái `verification-required`, dừng autofill, thông báo người dùng tự xử lý; không bấm submit lặp. (Test: fixture `signin_captcha.html` — Task 3.)
2. **Sai mật khẩu** → ElevenLabs hiện lỗi, form vẫn còn; script không được submit lại vô hạn — `data-auto-submitted` chặn, sau 20 lần → `failed`. (Test: `test_wrong_password_submits_once` — Task 3.)
3. **Tài khoản không có mật khẩu (đăng nhập Google)** → `missing-password`, không điền gì; người dùng bấm Google trên trang, popup mở cùng profile. (Test: `test_missing_password_status` — Task 3.)
4. **Đổi tài khoản khi trang đang đăng nhập dở** → generation tăng, kết quả JS của tài khoản cũ bị bỏ; trang mới dùng profile của tài khoản mới, cookie không lẫn. (Test: `test_profile_dirs_isolated` — Task 2; `test_stale_generation_ignored` — Task 3.)
5. **`config/accounts.json` hỏng / thiếu / dòng thiếu email / email trùng** → app vẫn mở, báo lỗi rõ trên thanh trạng thái, bỏ dòng hỏng, giữ dòng đầu khi trùng; không ghi đè file. (Test: `test_load_problems` — Task 2.)

---

### Task 1: Scaffold + DOM probe ElevenLabs (HITL)

Mục đích: dựng app tối thiểu mở `https://elevenlabs.io/app/sign-in` trong QtWebEngine và đo DOM thật, vì fetch không thấy form.

**Files:**
- Create: `requirements.txt`, `.gitignore` (`.venv/`, `__pycache__/`, `.pytest_cache/`), `pytest.ini` (`testpaths = tests`)
- Create: `tools/probe_signin.py`
- Create: `docs/elevenlabs-dom.md` (kết quả đo)

**Interfaces:**
- Produces: `docs/elevenlabs-dom.md` ghi: selector email, selector password, selector nút submit, một hay hai bước, marker captcha (iframe src hCaptcha/Turnstile/reCAPTCHA), danh sách host khi bấm Google/Apple, URL path sau đăng nhập, một marker DOM chỉ có khi đã đăng nhập.

- [ ] **Step 1:** `git init`; `python -m venv .venv`; `.venv\Scripts\pip install -r requirements.txt`.
- [ ] **Step 2:** Viết `tools/probe_signin.py`: QApplication + QWebEngineView + profile lưu đĩa ở `%APPDATA%\ElevenLabsTool\profiles\probe`, mở sign-in; sau `loadFinished` + 3 s chạy JS trả JSON mọi `input` (name, type, id, autocomplete, placeholder, data-testid), mọi `button` (text, type), mọi `iframe[src]`; in ra stdout. In thêm `url()` mỗi lần `urlChanged`.
- [ ] **Step 3:** Chạy `.venv\Scripts\python.exe tools\probe_signin.py`. Người dùng đăng nhập tay một tài khoản thật trong cửa sổ, rồi đăng xuất.
Expected: stdout có input email/password; log URL có path sau đăng nhập (vd `/app/home`).
- [ ] **Step 4:** Ghi kết quả vào `docs/elevenlabs-dom.md`. Nếu form **hai bước** (email → Continue → password), ghi rõ — Task 3 xử lý cả hai trường hợp nhưng fixture phải khớp thực tế.
- [ ] **Step 5:** Commit `chore: scaffold + elevenlabs sign-in DOM probe`.

### Task 2: Nạp danh sách tài khoản từ config + profile

**Files:**
- Create: `config/accounts.example.json`; thêm `config/accounts.json` vào `.gitignore`
- Create: `src/accounts.py`
- Create: `src/browser.py`
- Test: `tests/test_accounts.py`

**Interfaces:**
- Produces (`accounts.py`):
  - `CONFIG_PATH: Path` = `<project>/config/accounts.json`; `APP_DIR: Path` = `%APPDATA%\ElevenLabsTool`
  - `@dataclass(frozen=True) class Account: account_id: str; email: str; password: str = ""` (`repr` không in mật khẩu)
  - `load_accounts(path: Path = CONFIG_PATH) -> tuple[list[Account], list[str]]` — (tài khoản hợp lệ theo thứ tự file, danh sách lỗi tiếng Việt). File thiếu → `([], ["Chưa có config/accounts.json …"])`; JSON hỏng → `([], ["… không đọc được: <lỗi>"])`; dòng thiếu email → bỏ + báo; email trùng (casefold) → giữ dòng đầu + báo.
  - `load_last(path=APP_DIR / "state.json") -> str`, `save_last(account_id: str, path=...) -> None`
- Produces (`browser.py`):
  - `profile_for(account_id: str, parent) -> QWebEngineProfile` — tên `ElevenLabs_<id>`, storage/cache dưới `APP_DIR / "profiles" / account_id`, `ForcePersistentCookies`; cache theo id trong dict module
  - `class BrowserPage(QWebEnginePage)` — port `createWindow` popup cùng profile (bỏ file chooser / `popup_opened`)

- [ ] **Step 1: Test thất bại** — `tests/test_accounts.py` (`tmp_path`):
  - `test_load_valid`: 2 tài khoản → đúng thứ tự, email, mật khẩu, không lỗi.
  - `test_account_id_stable`: `" A@B.c "` và `"a@b.c"` cho cùng `account_id`; khác email → khác id.
  - `test_load_problems`: file thiếu / `"{oops"` / dòng không email / email trùng → kết quả như Interfaces, file không bị đổi.
  - `test_repr_hides_password`: `"secret" not in repr(account)`.
  - `test_last_roundtrip`: `save_last("x")` → `load_last() == "x"`; file thiếu → `""`.
  - `test_profile_dirs_isolated`: `profile_for("a").persistentStoragePath() != profile_for("b").persistentStoragePath()` (cần `QApplication` offscreen: `QT_QPA_PLATFORM=offscreen`).
- [ ] **Step 2:** `.venv\Scripts\pytest tests\test_accounts.py -v` → FAIL (module chưa có).
- [ ] **Step 3:** Implement theo Interfaces.
- [ ] **Step 4:** `pytest tests\test_accounts.py -v` → PASS.
- [ ] **Step 5:** Commit `feat: load accounts from config + per-account profile`.

### Task 3: Script + vòng lặp tự đăng nhập ElevenLabs

**Files:**
- Create: `src/elevenlabs_login.py`
- Create: `tests/fixtures/signin.html`, `tests/fixtures/signin_captcha.html`, `tests/fixtures/app_home.html` — HTML tĩnh dựng theo selector trong `docs/elevenlabs-dom.md`
- Test: `tests/test_elevenlabs_login.py`

**Interfaces:**
- Consumes: selector từ `docs/elevenlabs-dom.md` (Task 1).
- Produces:
  - `SIGNIN_URL = "https://elevenlabs.io/app/sign-in"`, `APP_URL = "https://elevenlabs.io/app"`
  - `LOGIN_RETRY_MS = 1200`, `LOGIN_MAX_ATTEMPTS = 20`
  - `login_script(email: str, password: str) -> str` — trả JSON `{"status": ...}`
  - `class LoginAutofill(QObject)`: `__init__(page, credentials: Callable[[], tuple[str, str]], parent=None, *, retry_ms=LOGIN_RETRY_MS, max_attempts=LOGIN_MAX_ATTEMPTS)`, `start()`, `stop()`, `state: str`, signal `status_changed(str)` — port 1:1 `ChatGptLoginAutofill`

Quy tắc của script (theo thứ tự, mỗi lần chạy một bước — khác ChatGPT ở chỗ nhận biết đăng nhập bằng URL, vì không có composer):
1. `location.pathname` bắt đầu `/app` và không thuộc `/app/sign-in`, `/app/sign-up`, `/app/sso`, `/app/sign-in/forgot-password` → `authenticated` (thêm marker DOM từ Task 1 nếu path chưa đủ).
2. Có iframe hCaptcha/Turnstile/reCAPTCHA hiển thị, input OTP, hoặc text "verify you are human" → `verification-required`.
3. Có password input: không có mật khẩu → `missing-password`; có → điền email (nếu ô email cùng trang và trống) + mật khẩu, bấm nút "Sign in" **một lần** (`data-auto-submitted="password"`) → `submitted-password`; đã bấm → `waiting-password`.
4. Chỉ có email input (form hai bước): điền, bấm Continue một lần → `submitted-username`; không có email → `missing-username`.
5. Còn lại → `no-form`.

Vòng lặp chỉ chạy khi host là `elevenlabs.io` và path thuộc nhóm sign-in (bước 1 ngược lại).

- [ ] **Step 1: Test thất bại** — `tests/test_elevenlabs_login.py`, QtWebEngine offscreen, nạp fixture bằng `page.setHtml(html, QUrl("https://elevenlabs.io/app/sign-in"))` rồi `runJavaScript(login_script(...))` chờ bằng `QEventLoop`:
  - `test_fills_and_submits_once`: `signin.html` → lần 1 `submitted-password`, ô email/password có giá trị, nút click 1 lần (fixture đếm `window.clicks`); lần 2 `waiting-password`, `clicks == 1`.
  - `test_wrong_password_submits_once`: chạy 5 lần → `clicks == 1`.
  - `test_missing_password_status`: `login_script("a@b.c", "")` → `missing-password`, ô password trống.
  - `test_captcha_is_verification`: `signin_captcha.html` → `verification-required`, `clicks == 0`.
  - `test_app_path_is_authenticated`: `app_home.html` với base URL `https://elevenlabs.io/app/home` → `authenticated`.
  - `test_stale_generation_ignored`: `LoginAutofill` với page giả (có `url()`, `runJavaScript(script, cb)` lưu cb); gọi `start()`, rồi `stop()`, rồi gọi cb cũ với `{"status":"authenticated"}` → `state == ""`, không emit.
  - `test_gives_up_after_max_attempts`: page giả luôn trả `no-form`, `max_attempts=3`, `retry_ms=0` → `state == "failed"`.
- [ ] **Step 2:** `pytest tests\test_elevenlabs_login.py -v` → FAIL.
- [ ] **Step 3:** Implement. Lấy nguyên các helper JS `visible`, `firstVisible`, `normalizedText`, `setValue` (native setter + `input/change/blur`), `submitOnce` từ `chatgpt_login_script`; nhãn nút: `['sign in','log in','continue','next','đăng nhập','tiếp tục']`.
- [ ] **Step 4:** `pytest tests\test_elevenlabs_login.py -v` → PASS.
- [ ] **Step 5:** Commit `feat: elevenlabs login autofill`.

### Task 4: Cửa sổ chính — nhúng web + chọn tài khoản + đăng nhập

**Files:**
- Create: `src/main_window.py`, `src/main.py`
- Test: `tests/test_main_window.py`

**Interfaces:**
- Consumes: `load_accounts`, `load_last`, `save_last`, `Account` (Task 2); `profile_for`, `BrowserPage` (Task 2); `LoginAutofill`, `SIGNIN_URL`, `APP_URL` (Task 3).
- Produces: `MainWindow(QMainWindow)`, `__init__(config_path: Path = CONFIG_PATH, *, start_url: str | None = None)`: thanh trên = `QComboBox` tài khoản (hiển thị email) + nút "Đăng nhập", "Tải lại trang", "Nạp lại config" + `QLabel` trạng thái; dưới = `QWebEngineView`. Thuộc tính `combo`, `status_label`, `page`, `autofill`, `accounts`.

Hành vi `MainWindow`:
- Mở app: `load_accounts()`; lỗi config → hiện ở label; chọn tài khoản `load_last()` nếu còn, không thì tài khoản đầu; mở `APP_URL` trên profile của tài khoản đó. Cookie còn → vào thẳng app, không cần autofill.
- Đổi tài khoản trong combo: `autofill.stop()`, tạo `BrowserPage(profile_for(id))` mới cho view, gắn `LoginAutofill` mới với `credentials=lambda: (acc.email, acc.password)`, `save_last(id)`, mở `APP_URL`. Page cũ `deleteLater()`.
- Nút "Đăng nhập": `setUrl(SIGNIN_URL)` (autofill tự chạy ở `loadFinished`).
- Nút "Nạp lại config": đọc lại file, giữ tài khoản đang chọn nếu còn.
- `status_changed` → label trạng thái.
- Danh sách rỗng → label "Chưa có tài khoản trong config/accounts.json", vẫn mở `SIGNIN_URL` để đăng nhập tay.

- [ ] **Step 1: Test thất bại** — `tests/test_main_window.py` (offscreen, `start_url="about:blank"` để không ra mạng, `APP_DIR` trỏ `tmp_path`):
  - `test_combo_lists_config_accounts`: config 2 tài khoản → combo có 2 email đúng thứ tự.
  - `test_switch_account_changes_profile`: chọn mục 2 → `page.profile()` là profile của tài khoản 2, `load_last()` = id tài khoản 2.
  - `test_config_problem_shown`: config hỏng → `status_label` chứa thông báo lỗi.
- [ ] **Step 2:** `pytest tests\test_main_window.py -v` → FAIL.
- [ ] **Step 3:** Implement `MainWindow`, `main.py`.
- [ ] **Step 4:** `pytest -v` → toàn bộ PASS.
- [ ] **Step 5: Kiểm tra thật (HITL)** — `.venv\Scripts\python.exe src\main.py`: điền 2 tài khoản thật vào `config/accounts.json` → chọn tài khoản 1 → "Đăng nhập" → trạng thái chạy `đã gửi mật khẩu…` → `đã đăng nhập`, trang vào `/app/...`. Đóng mở lại app → vẫn đăng nhập (cookie). Chọn tài khoản 2 → trang sign-in riêng, tự đăng nhập, tài khoản 1 không bị đăng xuất. Nếu có captcha: trạng thái báo cần xác minh, giải tay xong thì vào app.
- [ ] **Step 6:** Commit `feat: main window embedding elevenlabs with account picker`.

---

## Self-review

- Bước user yêu cầu → task: đọc flow ChatGPT (Bối cảnh), đọc ElevenLabs (Bối cảnh + Task 1 đo DOM), nhúng web (Task 2 profile/page + Task 4 view), đăng nhập theo list tài khoản (Task 2 list + Task 3 autofill + Task 4 chọn tài khoản).
- Bỏ qua có chủ đích: bridge auto gửi việc cho ElevenLabs, xoay vòng tài khoản, nghỉ-khi-bị-chặn, proxy, popup sửa tài khoản trong app (user chọn sửa file config), Credential Manager (mật khẩu nằm trong config theo quyết định của user).
