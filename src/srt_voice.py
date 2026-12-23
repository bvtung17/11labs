"""Phụ đề SRT → từng câu để tạo voice trên ElevenLabs (user, 2026-12-23).

Kiểm tra format (khối số thứ tự / thời gian / lời, nhãn [cảm xúc/hành động]); mỗi câu
một file mp3 đánh số theo câu (``video_001.mp3``) để hậu kỳ.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

# The user's cap per generation (a free account has 10,000 credits).
LIMIT = 10000

_TIME = r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})"
_TIMING = re.compile(rf"^{_TIME}\s*-->\s*{_TIME}(?:\s.*)?$")
_FORMATTING = re.compile(r"</?[a-zA-Z][^>]*>")  # <i>, <b>, <font ...>: not read aloud
_TAGS = re.compile(r"\[[^\[\]]*\]")


@dataclass(frozen=True)
class Cue:
    index: int
    text: str


@dataclass(frozen=True)
class Part:
    index: int  # cue number in the subtitle file
    text: str
    path: Path


def _ms(h: str, m: str, s: str, ms: str) -> int:
    return ((int(h) * 60 + int(m)) * 60 + int(s)) * 1000 + int(ms)


def _tags_ok(text: str) -> bool:
    tags = _TAGS.findall(text)
    rest = _TAGS.sub("", text)
    return "[" not in rest and "]" not in rest and all(tag[1:-1].strip() for tag in tags)


def parse_srt(content: str) -> tuple[list[Cue], list[str]]:
    """(các câu, lỗi). Câu nhiều dòng gộp thành một dòng; có lỗi thì không nên tạo voice."""
    blocks = [b for b in re.split(r"\n\s*\n", content.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").strip())
              if b.strip()]
    if not blocks:
        return [], ["File phụ đề trống."]
    cues: list[Cue] = []
    errors: list[str] = []
    for number, block in enumerate(blocks, 1):
        lines = [line.strip() for line in block.split("\n")]
        label = f"Câu {number}"
        if not lines[0].isdigit() or int(lines[0]) != number:
            errors.append(f"{label}: số thứ tự phải là {number}, đang là \"{lines[0]}\".")
            continue
        timing = _TIMING.match(lines[1]) if len(lines) > 1 else None
        if not timing:
            errors.append(f"{label}: dòng thời gian sai, cần dạng 00:00:01,000 --> 00:00:03,000.")
            continue
        if _ms(*timing.groups()[4:]) < _ms(*timing.groups()[:4]):
            errors.append(f"{label}: thời gian kết thúc trước thời gian bắt đầu.")
        text = " ".join(_FORMATTING.sub("", line).strip() for line in lines[2:])
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            errors.append(f"{label}: không có lời.")
        elif not _tags_ok(text):
            errors.append(f"{label}: nhãn cảm xúc/hành động hỏng (thiếu [ hoặc ], hoặc nhãn rỗng/lồng nhau): \"{text}\"")
        cues.append(Cue(number, text))
    return cues, errors


def plan_parts(srt: Path, limit: int = LIMIT) -> tuple[list[Part], list[str]]:
    """(một đoạn cho mỗi câu, lỗi). Mp3 nằm cạnh file phụ đề, số câu đệm 0 để sắp đúng thứ tự."""
    try:
        content = srt.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        return [], ["File phụ đề không phải UTF-8: lưu lại file dạng UTF-8 rồi chọn lại."]
    except OSError as error:
        return [], [f"Không đọc được file phụ đề: {error}"]
    cues, errors = parse_srt(content)
    errors += [f"Câu {c.index} dài {len(c.text)} ký tự, vượt giới hạn {limit} của một lần tạo: tách câu này trong file phụ đề."
               for c in cues if len(c.text) > limit]
    if errors:
        return [], errors
    width = max(3, len(str(len(cues))))
    return [Part(c.index, c.text, srt.with_name(f"{srt.stem}_{c.index:0{width}d}.mp3")) for c in cues], []
