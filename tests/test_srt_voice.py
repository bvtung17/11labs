import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from srt_voice import Part, parse_srt, plan_parts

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


def test_plan_one_mp3_per_cue_in_a_folder_named_after_the_subtitle(tmp_path):
    srt = tmp_path / "video.srt"
    srt.write_text(GOOD, encoding="utf-8")
    parts, errors = plan_parts(srt)
    assert errors == []
    folder = tmp_path / "video"  # new folder next to the subtitle, files 1.mp3, 2.mp3, ...
    assert parts == [
        Part(1, "[whispers] Và điều đáng sợ nhất là...", folder / "1.mp3"),
        Part(2, "[long pause]", folder / "2.mp3"),
        Part(3, "[warmly] Nhưng đừng vội trách bản thân. Không ai sinh ra đã hoàn hảo.", folder / "3.mp3"),
    ]
    assert not folder.exists()  # only checking: the folder is made when voicing starts


def test_plan_rejects_a_cue_longer_than_one_generation(tmp_path):
    srt = tmp_path / "video.srt"
    srt.write_text(GOOD, encoding="utf-8")
    parts, errors = plan_parts(srt, limit=40)
    assert parts == [] and errors == ["Câu 3 dài 69 ký tự, vượt giới hạn 40 của một lần tạo: tách câu này trong file phụ đề."]


def test_plan_reports_unreadable_file(tmp_path):
    bad = tmp_path / "bad.srt"
    bad.write_bytes(b"\xff\xfe\x00broken")
    parts, errors = plan_parts(bad)
    assert parts == [] and errors and "UTF-8" in errors[0]
