"""Danh sách tài khoản ElevenLabs nạp từ config/accounts.json (user, 2026-12-23).

Dạng file: {"accounts": [{"email": "...", "password": "..."}]}. Mã tài khoản lấy
từ email (sha1, 12 ký tự) nên đổi thứ tự hay mật khẩu trong file không làm mất
phiên đăng nhập (profile trình duyệt) của tài khoản.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "accounts.json"
APP_DIR = Path(os.environ.get("APPDATA", Path.home())) / "ElevenLabsTool"


@dataclass(frozen=True)
class Account:
    account_id: str
    email: str
    password: str = field(default="", repr=False)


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
        accounts.append(Account(account_id, email, password if isinstance(password, str) else ""))
    return accounts, problems


def _state_path() -> Path:
    return APP_DIR / "state.json"


def load_last(path: Path | None = None) -> str:
    try:
        value = json.loads((path or _state_path()).read_text(encoding="utf-8")).get("last", "")
    except (OSError, ValueError, AttributeError):
        return ""
    return value if isinstance(value, str) else ""


def save_last(account_id: str, path: Path | None = None) -> None:
    path = path or _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"last": account_id}), encoding="utf-8")
