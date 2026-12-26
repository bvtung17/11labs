"""Phụ đề SRT → từng câu để tạo voice trên ElevenLabs (user, 2026-12-23).

Kiểm tra format (khối số thứ tự / thời gian / lời, nhãn [cảm xúc/hành động]); mỗi câu
một file mp3 đánh số theo câu (``video/1.mp3``) để hậu kỳ.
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
    """(các câu, lỗi). Hai kiểu: SRT chuẩn (số thứ tự + thời gian, câu nhiều dòng gộp làm một)
    hoặc văn bản thường (mỗi dòng một câu). Câu đánh số theo thứ tự trong file, không theo số ghi sẵn."""
    blocks = [b for b in re.split(r"\n\s*\n", content.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").strip())
              if b.strip()]
    if not blocks:
        return [], ["File phụ đề trống."]
    cues: list[Cue] = []
    errors: list[str] = []
    for block in blocks:
        lines = [line.strip() for line in block.split("\n")]
        label = f"Câu {len(cues) + 1}"
        if lines[0].isdigit() and len(lines) > 1:
            lines = lines[1:]  # SRT number: only the order counts
            if not _TIMING.match(lines[0]):
                errors.append(f"{label}: dòng thời gian sai, cần dạng 00:00:01,000 --> 00:00:03,000.")
                continue
        timing = _TIMING.match(lines[0])
        if timing:
            if _ms(*timing.groups()[4:]) < _ms(*timing.groups()[:4]):
                errors.append(f"{label}: thời gian kết thúc trước thời gian bắt đầu.")
            texts = [" ".join(lines[1:])]  # SRT cue: wrapped lines are one sentence
        else:
            texts = lines  # plain text: one sentence per line
        for text in texts:
            text = re.sub(r"\s+", " ", _FORMATTING.sub("", text)).strip()
            text = re.sub(r"\s*\|$", "", text)  # voice files end each sentence with " |": a separator, not speech
            label = f"Câu {len(cues) + 1}"
            if not text:
                errors.append(f"{label}: không có lời.")
            elif not _tags_ok(text):
                errors.append(f"{label}: nhãn cảm xúc/hành động hỏng (thiếu [ hoặc ], hoặc nhãn rỗng/lồng nhau): \"{text}\"")
            cues.append(Cue(len(cues) + 1, text))
    return cues, errors


def plan_parts(srt: Path, limit: int = LIMIT) -> tuple[list[Part], list[str]]:
    """(một đoạn cho mỗi câu, lỗi). Mp3 nằm trong thư mục mới cạnh file phụ đề: video.srt -> video/1.mp3."""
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
    folder = srt.with_suffix("")
    return [Part(c.index, c.text, folder / f"{c.index}.mp3") for c in cues], []
