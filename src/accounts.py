"""Danh sách tài khoản ElevenLabs nạp từ config/accounts.json (user, 2026-12-23).

Dạng file: {"accounts": [{"email": "...", "password": "...", "totp_secret": "..."}]}
(totp_secret: secret 2FA base32, bỏ trống nếu không bật 2FA). Mã tài khoản lấy
từ email (sha1, 12 ký tự) nên đổi thứ tự hay mật khẩu trong file không làm mất
phiên đăng nhập (profile trình duyệt) của tài khoản.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from totp import normalize_secret, totp

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "accounts.json"
APP_DIR = Path(os.environ.get("APPDATA", Path.home())) / "ElevenLabsTool"


@dataclass(frozen=True)
class Account:
    account_id: str
    email: str
    password: str = field(default="", repr=False)
    totp_secret: str = field(default="", repr=False)


def account_id_for(email: str) -> str:
    return hashlib.sha1(email.strip().casefold().encode("utf-8")).hexdigest()[:12]


def load_accounts(path: Path = CONFIG_PATH) -> tuple[list[Account], list[str]]:
    """(tài khoản hợp lệ theo thứ tự file, các lỗi để báo người dùng). Không ghi file."""
    if not path.is_file():
        return [], [f"Chưa có {path.name} ({path}). Tạo theo mẫu config/accounts.example.json."]
    try:
        rows = json.loads(path.read_text(encoding="utf-8-sig")).get("accounts", [])
        if not isinstance(rows, list):
            raise ValueError('"accounts" phải là danh sách')
    except (ValueError, AttributeError) as error:
        return [], [f"{path.name} không đọc được: {error}"]
    accounts: list[Account] = []
    problems: list[str] = []
    seen: set[str] = set()
    for number, row in enumerate(rows, 1):
        email = row.get("email") if isinstance(row, dict) else None
        if not isinstance(email, str) or not email.strip():
            problems.append(f"Dòng {number} trong {path.name} thiếu email, bỏ qua.")
            continue
        email = email.strip()
        account_id = account_id_for(email)
        if account_id in seen:
            problems.append(f"{email} có hai lần trong {path.name}, dùng dòng đầu.")
            continue
        seen.add(account_id)
        password = row.get("password")
        secret = row.get("totp_secret")
        secret = normalize_secret(secret) if isinstance(secret, str) else ""
        if secret:
            try:
                totp(secret)
            except ValueError as error:
                problems.append(f"{email}: {error} Bỏ qua secret 2FA.")
                secret = ""
        accounts.append(
            Account(account_id, email, password if isinstance(password, str) else "", secret)
        )
    return accounts, problems


def save_accounts(accounts: Sequence[Account], path: Path = CONFIG_PATH) -> None:
    """Ghi danh sách (màn hình Config). Ghi file tạm rồi thay, để lỗi giữa chừng không mất file cũ."""
    data = {"accounts": [
        {"email": a.email, "password": a.password, "totp_secret": a.totp_secret} for a in accounts
    ]}
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def _state_path() -> Path:
    return APP_DIR / "state.json"


def _load_state(path: Path | None) -> dict:
    try:
        state = json.loads((path or _state_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def _save_state(path: Path | None, **changes: object) -> None:
    """Ghi đè từng khóa, giữ các khóa khác (tài khoản cuối + cấu hình TTS chung một file)."""
    path = path or _state_path()
    state = _load_state(path)
    state.update(changes)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


def load_last(path: Path | None = None) -> str:
    value = _load_state(path).get("last", "")
    return value if isinstance(value, str) else ""


def save_last(account_id: str, path: Path | None = None) -> None:
    _save_state(path, last=account_id)


def load_tts(path: Path | None = None) -> dict:
    """Cấu hình Text to Speech: {"language", "preset", "voice"} ("" voice = Auto-select)."""
    value = _load_state(path).get("tts", {})
    return value if isinstance(value, dict) else {}


def save_tts(config: dict, path: Path | None = None) -> None:
    _save_state(path, tts=config)


def load_voice_cache(language: str, path: Path | None = None) -> dict | None:
    """Danh sách giọng miễn phí đã đọc cho một ngôn ngữ: {"library": [...], "default": [...]}."""
    value = _load_state(path).get("voices", {})
    entry = value.get(language) if isinstance(value, dict) else None
    return entry if isinstance(entry, dict) else None


def save_voice_caches(caches: dict[str, dict], path: Path | None = None) -> None:
    """Ghi danh sách giọng của các ngôn ngữ trong ``caches``, giữ ngôn ngữ khác (một lần ghi file)."""
    cache = _load_state(path).get("voices", {})
    cache = cache if isinstance(cache, dict) else {}
    for language, voices in caches.items():
        cache[language] = {"library": list(voices.get("library", [])), "default": list(voices.get("default", []))}
    _save_state(path, voices=cache)
