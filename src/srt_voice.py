"""Phụ đề SRT → các đoạn văn bản để tạo voice trên ElevenLabs (user, 2026-12-23).

Kiểm tra format (khối số thứ tự / thời gian / lời, nhãn [cảm xúc/hành động]), chia
thành đoạn <= LIMIT ký tự theo nguyên câu phụ đề, đặt tên file mp3, ghép mp3.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

# The user's cap per generation; the page counts a line break as 1 character.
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
    first: int  # cue numbers covered
    last: int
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


def split_cues(texts: list[str], limit: int = LIMIT) -> list[list[int]]:
    """Nhóm chỉ số câu liên tiếp, mỗi nhóm nối bằng "\\n" dài <= limit; không cắt giữa câu."""
    groups: list[list[int]] = []
    size = 0
    for i, text in enumerate(texts):
        if groups and size + 1 + len(text) <= limit:
            groups[-1].append(i)
            size += 1 + len(text)
        else:
            groups.append([i])
            size = len(text)
    return groups


def plan_parts(srt: Path, limit: int = LIMIT) -> tuple[list[Part], Path, list[str]]:
    """(các đoạn cần tạo, file mp3 cuối, lỗi). Mp3 nằm cạnh file phụ đề."""
    final = srt.with_suffix(".mp3")
    try:
        content = srt.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        return [], final, ["File phụ đề không phải UTF-8: lưu lại file dạng UTF-8 rồi chọn lại."]
    except OSError as error:
        return [], final, [f"Không đọc được file phụ đề: {error}"]
    cues, errors = parse_srt(content)
    errors += [f"Câu {c.index} dài {len(c.text)} ký tự, vượt giới hạn {limit} của một lần tạo: tách câu này trong file phụ đề."
               for c in cues if len(c.text) > limit]
    if errors:
        return [], final, errors
    groups = split_cues([c.text for c in cues], limit)
    parts = []
    for n, group in enumerate(groups, 1):
        first, last = cues[group[0]].index, cues[group[-1]].index
        path = final if len(groups) == 1 else srt.with_name(f"{srt.stem}_part{n:02d}_{first}-{last}.mp3")
        parts.append(Part(first, last, "\n".join(cues[i].text for i in group), path))
    return parts, final, []


def _id3_size(data: bytes) -> int:
    if data[:3] != b"ID3" or len(data) < 10:
        return 0
    body = (data[6] << 21) | (data[7] << 14) | (data[8] << 7) | data[9]
    return 10 + body + (10 if data[5] & 0x10 else 0)


def merge_mp3(parts: list[Path], out: Path) -> None:
    """Ghép mp3 cùng định dạng: ffmpeg (sửa thời lượng) nếu có, không thì nối frame."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as listing:
            for part in parts:
                listing.write("file '" + str(part.resolve()).replace("'", "'\\''") + "'\n")
        try:
            subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", listing.name,
                            "-c", "copy", str(out)], check=True, capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        finally:
            Path(listing.name).unlink(missing_ok=True)
        return
    with open(out, "wb") as target:
        for n, part in enumerate(parts):
            data = part.read_bytes()
            target.write(data if n == 0 else data[_id3_size(data):])
