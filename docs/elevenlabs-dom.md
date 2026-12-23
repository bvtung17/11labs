# ElevenLabs sign-in DOM (đo 2026-12-23, `tools/probe_signin.py --dump`, QtWebEngine 6.12)

URL: `https://elevenlabs.io/app/sign-in` (không redirect). Form JS-render, **một bước**.
Trang render **hai bản** form (bố cục responsive) — luôn lọc phần tử đang hiển thị.

| Phần tử | Selector |
|---|---|
| Email | `input[data-testid="sign-in-email-input"]` (`name=email`, `type=email`, `autocomplete=email`) |
| Mật khẩu | `input[data-testid="sign-in-password-input"]` (`name=password`, `type=password`, `autocomplete=current-password`) |
| Nút đăng nhập | `button[data-testid="sign-in-submit-button"]` (text "Sign in") |

**Bẫy:** nút "Sign in with Google" / "Sign in with Apple" cũng là `type="submit"` →
không được chọn nút theo `type=submit` như script ChatGPT; chỉ dùng `data-testid`.

Captcha: **hCaptcha invisible luôn được nạp** — iframe `newassets.hcaptcha.com/...#frame=checkbox-invisible`
và `...#frame=challenge` (ẩn). Chỉ khi iframe `frame=challenge` **hiển thị** mới là cần người dùng giải.
Có iframe Stripe (bỏ qua).

Link khác: `/app/sign-in/forgot-password`, `/app/sign-up`, `/app/sso`.

Sau đăng nhập (chạy thật 2026-12-23): `/app` → `/app/sign-in?redirect=%2Fapp` → sau khi đăng nhập về
`/app/home` (điều hướng SPA). Nhận biết đã đăng nhập theo path `/app/...` ngoài `/app/sign-in*`,
`/app/sign-up*`, `/app/sso*`; riêng `/app` trần chưa tính (có thể còn redirect).

Tài khoản bật 2FA: sau mật khẩu, trang hỏi mã authenticator (6 số). Có `totp_secret` trong
config → app tự tính mã (TOTP RFC 6238, `src/totp.py`) và điền + bấm một lần; không có →
`verification-required`, người dùng tự nhập. Chạy thật 2026-12-23: bước 2FA **cùng URL**
`/app/sign-in`, form email/mật khẩu **vẫn nằm trong DOM**, tiêu đề "2FA Required", 6 ô dạng
input-otp (3 - 3), nút "Confirm Code" bị disable tới khi đủ 6 số. App nhận một ô
(`autocomplete=one-time-code` / name chứa otp|code / `maxlength=6`) hoặc ≥4 ô `maxlength=1`,
hoặc chữ authenticator / two-factor / verification code.

Phiên đăng nhập giữ qua lần tắt/mở app (đóng app bình thường; cookie trong profile của tài khoản).

## Trang Text to Speech (đo 2026-12-23, `tools/probe_tts*.py`, profile bản sao)

URL `https://elevenlabs.io/app/speech-synthesis/text-to-speech`. Panel Settings bên phải chỉ hiện khi cửa
sổ đủ rộng (~1900 px); hẹp hơn thì gập sau nút "Settings". Menu là Radix: mở bằng **pointerdown**
(`el.click()` không mở). Mỗi `runJavaScript` phải bọc `{ }`/IIFE: `const` toàn cục còn lại giữa các lần chạy.

| Phần tử | Selector / cách dùng |
|---|---|
| Giọng | `button[data-testid=tts-voice-selector]` → dialog "Select a voice" |
| Model | `button[data-testid=tts-model-selector]` ("Eleven v4") — app chỉ đọc, báo nếu khác |
| Stability / Similarity | `span[role=slider][aria-label=Stability|Similarity]`, `aria-valuenow` 0–1; phím ArrowLeft/Right = 0.01, PageUp/Down = 0.1; React cập nhật trễ → gửi từng phím |
| Ngôn ngữ | `button[role=combobox][aria-label="Language override"]` → `[role=listbox] [role=option][aria-label=<tên>]`; "Auto (Recommended)" không có aria-label. 129 ngôn ngữ (`tts_setup.LANGUAGES`) |
| Audio effects | nút "Audio effects" (gập); mở ra chỉ có "Add effect" = tắt. Effect đã thêm nằm giữa "Audio effects" và "Output Format" |

Dialog chọn giọng **nhớ trạng thái giữa các lần mở** (tab, lọc ngôn ngữ, ô tìm, lọc giá):
- Lọc ngôn ngữ: nút "Select Language" (đã lọc thì hiện tên ngôn ngữ + "Clear languages") → option có text = tên.
- Tab `[role=tab]` "Explore" (Voice Library) / "My voices" (21 giọng mặc định; lọc Vietnamese → rỗng).
- Ô tìm `input[placeholder^="Start typing"]`.
- Lọc giá: mục "Custom rates" → nút **`button[aria-pressed]` "Exclude"** (toggle, `true` = đang lọc). Header
  và chevron của mục cũng hiện chữ "Exclude" khi bật — không bấm chúng.
- Mỗi dòng giọng: nút "Use" `aria-label="Select <Tên - mô tả>"`; danh sách tải theo đợt (8 rồi 30 dòng).
- Không có nút "Auto-select voice" riêng: app hiểu Auto-select = không đổi giọng.
- Free plan (docs ElevenLabs): dùng được giọng Voice Library trừ giọng có hệ số giá / hạn chế.
