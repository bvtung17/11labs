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
    ("1\n00:00:01,000 --> 00:00:02,000\n[whispers Xin chào\n", "nhãn"),
    ("1\n00:00:01,000 --> 00:00:02,000\nXin chào] bạn\n", "nhãn"),
    ("1\n00:00:01,000 --> 00:00:02,000\n[] Xin chào\n", "nhãn"),
    ("1\n00:00:01,000 --> 00:00:02,000\n[[sad]] Xin chào\n", "nhãn"),
])
def test_parse_reports_format_errors(text, fragment):
    cues, errors = parse_srt(text)
    assert errors and any(fragment in e for e in errors), errors


# The user's file (2026-12-23): one sentence per line, blank lines between, no numbers or timings.
PLAIN = ("[curious] Có bao giờ bạn tự hỏi...\r\n\r\n[thoughtful] Mỗi sáng thức dậy.\r\n\r\n"
         "[short pause]\r\n\r\nĐôi khi, vấn đề không nằm ở việc bạn chưa đủ cố gắng.")


def test_parse_plain_lines_numbered_by_order():
    cues, errors = parse_srt(PLAIN)
    assert errors == []
    assert [(c.index, c.text) for c in cues] == [
        (1, "[curious] Có bao giờ bạn tự hỏi..."), (2, "[thoughtful] Mỗi sáng thức dậy."),
        (3, "[short pause]"), (4, "Đôi khi, vấn đề không nằm ở việc bạn chưa đủ cố gắng.")]


def test_parse_plain_lines_without_blank_lines_are_separate_cues():
    cues, errors = parse_srt("[sighs] Một.\nHai.\n\nBa.\n")
    assert errors == [] and [(c.index, c.text) for c in cues] == [(1, "[sighs] Một."), (2, "Hai."), (3, "Ba.")]


def test_srt_numbers_are_not_checked_only_the_order_counts():
    cues, errors = parse_srt("5\n00:00:01,000 --> 00:00:02,000\nA\n\n9\n00:00:03,000 --> 00:00:04,000\nB\n")
    assert errors == [] and [(c.index, c.text) for c in cues] == [(1, "A"), (2, "B")]


def test_plain_line_with_a_broken_tag_is_named_by_its_order():
    _, errors = parse_srt(PLAIN.replace("[short pause]", "[short pause"))
    assert errors and errors[0].startswith("Câu 3: nhãn")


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


def test_voice_file_with_bar_separators():
    # The user's voice file (02-VOICE-*.txt, 2026-12-26): one sentence per line ending in " |",
    # last line without it. The bar is a separator, not something to read aloud.
    cues, errors = parse_srt("Mẹ bạn đã ra khỏi rạp phim. |\nBốn mươi giây sau, bà chạy ngược vào. |\nY hệt cách mẹ làm.\n")
    assert errors == []
    assert [c.text for c in cues] == ["Mẹ bạn đã ra khỏi rạp phim.", "Bốn mươi giây sau, bà chạy ngược vào.",
                                      "Y hệt cách mẹ làm."]


def test_plan_accepts_txt_and_names_folder_after_it(tmp_path):
    txt = tmp_path / "02-VOICE-suat-chieu-cuoi.txt"
    txt.write_text("Câu một. |\nCâu hai.", encoding="utf-8")
    parts, errors = plan_parts(txt)
    assert errors == [] and [p.path for p in parts] == [
        tmp_path / "02-VOICE-suat-chieu-cuoi" / "1.mp3", tmp_path / "02-VOICE-suat-chieu-cuoi" / "2.mp3"]
    assert parts[0].text == "Câu một."
