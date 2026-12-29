import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.windows_ui import (
    chinese_english_enabled,
    format_phrases,
    format_scene_entries,
    format_schema_list,
    format_weasel_style,
    normalize_color,
    parse_phrases,
    parse_preset_color_schemes,
    parse_scene_entries,
    parse_schema_list,
    read_scene_state,
    read_weasel_style,
    set_chinese_english,
    stats_rows,
    validate_phrase,
)

PRESET_YAML = """preset_color_schemes:
  luna:
    name: "明月／Luna"
    back_color: 0xffffff
    hilited_candidate_back_color: 0x000000
  ink:
    name: "墨池／Ink"
    back_color: 0xffffff
style:
  color_scheme: default
"""

FROST_ON = """patch:
  switches:
    - name: ascii_mode
      states: [ 中文, 英文 ]
    - name: chinese_english
      reset: 1
      states: [ 翻译关, 翻译开 ]
    - name: mars
      reset: 0
      states: [ 地, 煋 ]
"""


class ParsePresetTest(unittest.TestCase):
    def test_parses_schemes_and_stops_at_next_section(self):
        schemes = parse_preset_color_schemes(PRESET_YAML)
        self.assertEqual([s["key"] for s in schemes], ["luna", "ink"])
        self.assertEqual(schemes[0]["name"], "明月／Luna")
        self.assertEqual(schemes[0]["back_color"], "0xffffff")

    def test_normalize_color(self):
        self.assertEqual(normalize_color("0xffffff"), "#FFFFFF")
        self.assertEqual(normalize_color("#abc123"), "#ABC123")
        self.assertEqual(normalize_color("garbage"), "#FFFFFF")


class WeaselStyleTest(unittest.TestCase):
    def test_roundtrip_through_yaml_file(self):
        style = {
            "color_scheme": "luna",
            "font_face": "Microsoft YaHei",
            "font_point": 16,
            "horizontal": True,
            "inline_preedit": True,
            "preedit_type": "composition",
        }
        text = format_weasel_style(style)
        self.assertIn("patch:", text)
        self.assertIn("color_scheme: luna", text)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "weasel.custom.yaml"
            path.write_text(text, encoding="utf-8")
            got = read_weasel_style(path)
        self.assertEqual(got, style)

    def test_missing_file_returns_defaults(self):
        got = read_weasel_style(Path("does-not-exist.yaml"))
        self.assertEqual(got["color_scheme"], "default")
        self.assertFalse(got["horizontal"])


class PhraseTest(unittest.TestCase):
    def test_parse_and_format_roundtrip(self):
        rows = parse_phrases("# comment\n示例邮箱\tshiliyouxiang\t99\n")
        self.assertEqual(rows, [{"text": "示例邮箱", "code": "shiliyouxiang", "weight": "99"}])
        out = format_phrases(rows)
        self.assertIn("示例邮箱\tshiliyouxiang\t99\n", out)
        self.assertEqual(parse_phrases(out), rows)

    def test_bad_row_raises(self):
        with self.assertRaises(ValueError):
            parse_phrases("only-one-column\n")

    def test_validate_rejects_bad_code_and_negative_weight(self):
        with self.assertRaises(ValueError):
            validate_phrase({"text": "x", "code": "ABC", "weight": "1"})
        with self.assertRaises(ValueError):
            validate_phrase({"text": "x", "code": "abc", "weight": "-1"})
        with self.assertRaises(ValueError):
            validate_phrase({"text": "", "code": "abc", "weight": "1"})


class SceneEntriesTest(unittest.TestCase):
    HEADER = '---\nname: scene_work\nversion: "0.1"\nsort: by_weight\ncolumns:\n  - text\n  - code\n  - weight\n...\n'

    def test_parse_body_only(self):
        text = self.HEADER + "# note\n项目进度\txiangmu\t99\n"
        self.assertEqual(
            parse_scene_entries(text),
            [{"text": "项目进度", "code": "xiangmu", "weight": "99"}],
        )

    def test_format_preserves_header_with_crlf(self):
        header = self.HEADER.replace("\n", "\r\n")
        out = format_scene_entries(header, [{"text": "项目进度", "code": "xiangmu", "weight": "99"}])
        self.assertIn("项目进度\txiangmu\t99\n", out)
        self.assertIn("name: scene_work", out)

    def test_missing_separator_raises(self):
        with self.assertRaises(ValueError):
            format_scene_entries("name: x\n", [])


class SchemaListTest(unittest.TestCase):
    def test_parse_and_format(self):
        text = "patch:\n  schema_list:\n    - schema: rime_frost\n    - {schema: luna_pinyin}\n"
        self.assertEqual(parse_schema_list(text), ["rime_frost", "luna_pinyin"])
        self.assertEqual(parse_schema_list(format_schema_list(["rime_frost"])), ["rime_frost"])


class ChineseEnglishTest(unittest.TestCase):
    def test_enabled_reads_own_reset_only(self):
        self.assertTrue(chinese_english_enabled(FROST_ON))
        self.assertTrue(chinese_english_enabled(FROST_ON.replace("name: chinese_english\n      reset: 1", "name: chinese_english\n      reset: 1")))

    def test_disabled_when_reset_zero(self):
        self.assertFalse(chinese_english_enabled(FROST_ON.replace("reset: 1", "reset: 0")))

    def test_next_switch_reset_not_misread(self):
        text = (
            "    - name: chinese_english\n"
            "      states: [ 翻译关, 翻译开 ]\n"
            "    - name: mars\n"
            "      reset: 1\n"
        )
        self.assertFalse(chinese_english_enabled(text))

    def test_set_existing_and_insert_missing(self):
        off = set_chinese_english(FROST_ON, False)
        self.assertIn("name: chinese_english\n      reset: 0\n", off)
        self.assertFalse(chinese_english_enabled(off))
        no_reset = FROST_ON.replace("      reset: 1\n", "")
        on = set_chinese_english(no_reset, True)
        self.assertTrue(chinese_english_enabled(on))
        # mars 的 reset 未被误改
        self.assertIn("name: mars\n      reset: 0\n", on)


class SceneStateTest(unittest.TestCase):
    def test_read_scene_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "luna_scene.txt"
            self.assertEqual(read_scene_state(path), "default")
            path.write_text("work\n", encoding="utf-8")
            self.assertEqual(read_scene_state(path), "work")
            path.write_text("bogus\n", encoding="utf-8")
            self.assertEqual(read_scene_state(path), "default")


class StatsRowsTest(unittest.TestCase):
    def _write(self, base: Path, device: str, day: str, events: list[dict]) -> None:
        path = base / "devices" / device / "stats" / f"{day}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n", encoding="utf-8")

    def _event(self, eid, source, chars):
        return {
            "event_id": eid, "date": "2026-12-28", "device_id": "win-home",
            "ts": 1798400000, "source": source, "chars": chars,
            "session_seq": 1, "scene": "default",
        }

    def test_rows_dedupe_and_date_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self._write(base, "win-home", "2026-12-28",
                        [self._event("e1", "pinyin", 5), self._event("e2", "voice", 8)])
            self._write(base, "phone-01", "2026-12-28", [self._event("e2", "voice", 8)])
            rows = stats_rows(base)
            self.assertEqual(rows, [("2026-12-28", 5, 8, 0, 0, 13, 1, 1)])
            self.assertEqual(stats_rows(base, "2026-12-29"), [])

    def test_bad_date_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self._write(base, "win-home", "2026-12-28", [self._event("e1", "pinyin", 5)])
            with self.assertRaises(Exception):
                stats_rows(base, "2026/12/28")


if __name__ == "__main__":
    unittest.main()
