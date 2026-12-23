import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from srt_voice import Part, merge_mp3, parse_srt, plan_parts, split_cues

GOOD = """1
00:00:01,000 --> 00:00:03,500
[whispers] Và điều đáng sợ nhất là...

2
00:00:03,600 --> 00:00:05,000
[long pause]

3
00:00:05,100 --> 00:00:08,000
[warmly] Nhưng đừng vội trách bản thân.
Không ai sinh ra đã hoàn hảo.
"""


def test_parse_valid_subtitle_with_tags():
    cues, errors = parse_srt(GOOD)
    assert errors == []
    assert [c.index for c in cues] == [1, 2, 3]
    assert cues[0].text == "[whispers] Và điều đáng sợ nhất là..."
    assert cues[1].text == "[long pause]"
    # Wrapped lines of one cue become one line: one cue = one line in the editor.
    assert cues[2].text == "[warmly] Nhưng đừng vội trách bản thân. Không ai sinh ra đã hoàn hảo."


def test_parse_accepts_bom_crlf_and_formatting_tags():
    cues, errors = parse_srt("\ufeff" + GOOD.replace("\n", "\r\n").replace("[long pause]", "<i>[long pause]</i>"))
    assert errors == [] and cues[1].text == "[long pause]"


@pytest.mark.parametrize("text, fragment", [
    ("", "trống"),
    ("1\n00:00:01,000 00:00:02,000\nXin chào\n", "thời gian"),
    ("1\n00:00:03,000 --> 00:00:02,000\nXin chào\n", "kết thúc trước"),
    ("1\n00:00:01,000 --> 00:00:02,000\n\n", "không có lời"),
    ("x\n00:00:01,000 --> 00:00:02,000\nXin chào\n", "số thứ tự"),
    ("1\n00:00:01,000 --> 00:00:02,000\nA\n\n3\n00:00:03,000 --> 00:00:04,000\nB\n", "số thứ tự"),
    ("1\n00:00:01,000 --> 00:00:02,000\n[whispers Xin chào\n", "nhãn"),
    ("1\n00:00:01,000 --> 00:00:02,000\nXin chào] bạn\n", "nhãn"),
    ("1\n00:00:01,000 --> 00:00:02,000\n[] Xin chào\n", "nhãn"),
    ("1\n00:00:01,000 --> 00:00:02,000\n[[sad]] Xin chào\n", "nhãn"),
])
def test_parse_reports_format_errors(text, fragment):
    cues, errors = parse_srt(text)
    assert errors and any(fragment in e for e in errors), errors


def test_errors_name_the_cue():
    _, errors = parse_srt(GOOD.replace("[warmly]", "[warmly"))
    assert errors == ["Câu 3: nhãn cảm xúc/hành động hỏng (thiếu [ hoặc ], hoặc nhãn rỗng/lồng nhau): "
                      "\"[warmly Nhưng đừng vội trách bản thân. Không ai sinh ra đã hoàn hảo.\""]


def test_split_keeps_whole_cues_and_breaks_before_the_overflowing_one():
    # The user's example, scaled down: cues 1..3 fill the limit, cue 4 would overflow.
    texts = ["a" * 9, "b" * 9, "c" * 9, "d" * 5, "e" * 9]  # joined with "\n": 9+1+9+1+9 = 29
    assert split_cues(texts, limit=29) == [[0, 1, 2], [3, 4]]
    assert split_cues(texts, limit=1000) == [[0, 1, 2, 3, 4]]
    assert split_cues(texts, limit=28) == [[0, 1], [2, 3, 4]]  # 9+1+9 | 9+1+5+1+9


def test_split_counts_line_breaks_like_elevenlabs():
    assert split_cues(["a" * 5, "b" * 5], limit=10) == [[0], [1]]  # 5 + 1 + 5 = 11
    assert split_cues(["a" * 5, "b" * 4], limit=10) == [[0, 1]]


def test_plan_single_part_uses_the_subtitle_name(tmp_path):
    srt = tmp_path / "video.srt"
    srt.write_text(GOOD, encoding="utf-8")
    parts, final, errors = plan_parts(srt)
    assert errors == [] and final == tmp_path / "video.mp3"
    assert parts == [Part(1, 3, "[whispers] Và điều đáng sợ nhất là...\n[long pause]\n"
                                "[warmly] Nhưng đừng vội trách bản thân. Không ai sinh ra đã hoàn hảo.",
                          tmp_path / "video.mp3")]


def test_plan_many_parts_named_after_their_cues(tmp_path):
    srt = tmp_path / "video.srt"
    srt.write_text(GOOD, encoding="utf-8")
    parts, final, errors = plan_parts(srt, limit=70)
    assert errors == [] and final == tmp_path / "video.mp3"
    assert [(p.first, p.last, p.path.name) for p in parts] == [
        (1, 2, "video_part01_1-2.mp3"), (3, 3, "video_part02_3-3.mp3")]
    assert all(len(p.text) <= 70 for p in parts)


def test_plan_rejects_a_cue_longer_than_the_limit(tmp_path):
    srt = tmp_path / "video.srt"
    srt.write_text(GOOD, encoding="utf-8")
    parts, _, errors = plan_parts(srt, limit=40)
    assert parts == [] and errors == ["Câu 3 dài 69 ký tự, vượt giới hạn 40 của một lần tạo: tách câu này trong file phụ đề."]


def test_plan_reports_unreadable_file(tmp_path):
    bad = tmp_path / "bad.srt"
    bad.write_bytes(b"\xff\xfe\x00broken")
    parts, _, errors = plan_parts(bad)
    assert parts == [] and errors and "UTF-8" in errors[0]


def test_merge_without_ffmpeg_joins_frames_and_drops_later_id3(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    id3 = b"ID3\x04\x00\x00\x00\x00\x00\x05" + b"TAGXX"  # 10-byte header + 5-byte body
    a, b = tmp_path / "a.mp3", tmp_path / "b.mp3"
    a.write_bytes(id3 + b"\xff\xfbAAAA")
    b.write_bytes(id3 + b"\xff\xfbBBBB")
    out = tmp_path / "out.mp3"
    merge_mp3([a, b], out)
    assert out.read_bytes() == id3 + b"\xff\xfbAAAA" + b"\xff\xfbBBBB"


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_merge_with_ffmpeg_keeps_total_duration(tmp_path):
    parts = []
    for i, seconds in enumerate((1, 2)):
        part = tmp_path / f"p{i}.mp3"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
                        "-ar", "44100", "-b:a", "128k", str(part)], check=True)
        parts.append(part)
    out = tmp_path / "out.mp3"
    merge_mp3(parts, out)
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
                           capture_output=True, text=True, check=True)
    assert abs(float(probe.stdout) - 3.0) < 0.15
