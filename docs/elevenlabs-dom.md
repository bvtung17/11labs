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
