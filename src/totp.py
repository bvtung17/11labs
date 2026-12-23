"""Mã OTP 6 số từ secret 2FA (TOTP, RFC 6238) — cùng mã 2fa.live / app authenticator cho ra.

Tính ngay trong app (user, 2026-12-23) để secret không bị gửi cho website ngoài.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import struct
import time


def normalize_secret(secret: str) -> str:
    return "".join(secret.split()).upper().rstrip("=")


def totp(secret: str, now: float | None = None, *, step: int = 30, digits: int = 6) -> str:
    """ValueError nếu secret không phải base32."""
    clean = normalize_secret(secret)
    try:
        key = base64.b32decode(clean + "=" * (-len(clean) % 8))
    except (binascii.Error, ValueError) as error:
        raise ValueError("Secret 2FA không hợp lệ (phải là chuỗi base32).") from error
    if not key:
        raise ValueError("Secret 2FA trống.")
    counter = int((time.time() if now is None else now) // step)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(code % 10**digits).zfill(digits)
