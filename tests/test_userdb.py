#!/usr/bin/env python3
"""用户词频文本工具测试：三列解析、非法行报错、幂等合并、无回退自检。"""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("userdb", ROOT / "tools" / "userdb.py")
userdb = importlib.util.module_from_spec(spec)
sys.modules["userdb"] = userdb
spec.loader.exec_module(userdb)


class ParseTest(unittest.TestCase):
    def test_valid_three_columns(self):
        entries = userdb.parse_export("中国\tzhong'guo\t12\n# 注释\n\n北京\tbei'jing\t3\n")
        self.assertEqual(entries[("zhong'guo", "中国")], 12)
        self.assertEqual(entries[("bei'jing", "北京")], 3)
        self.assertEqual(len(entries), 2)

    def test_bad_count_reports_line(self):
        with self.assertRaises(userdb.UserdbError) as cm:
            userdb.parse_export("中国\tzhong'guo\t12\n北京\tbei'jing\t1.5\n")
        self.assertIn("第 2 行", str(cm.exception))

    def test_bad_columns_reports_line(self):
        with self.assertRaises(userdb.UserdbError) as cm:
            userdb.parse_export("中国 zhongguo 12\n")
        self.assertIn("第 1 行", str(cm.exception))

    def test_bad_code_reports_line(self):
        with self.assertRaises(userdb.UserdbError) as cm:
            userdb.parse_export("中国\tzhong1guo\t12\n")
        self.assertIn("第 1 行", str(cm.exception))


class MergeTest(unittest.TestCase):
    def test_max_merge_and_idempotent(self):
        a = userdb.parse_export("中国\tzhong'guo\t12\n")
        b = userdb.parse_export("中国\tzhong'guo\t20\n美国\tmei'guo\t5\n")
        once = userdb.merge_entries(a, b)
        twice = userdb.merge_entries(once, b)
        thrice = userdb.merge_entries(twice, a)
        self.assertEqual(once, twice)
        self.assertEqual(twice, thrice)
        self.assertEqual(once[("zhong'guo", "中国")], 20)
        self.assertEqual(once[("mei'guo", "美国")], 5)

    def test_no_regression_detection(self):
        before = {("zhong'guo", "中国"): 20}
        bad = {("zhong'guo", "中国"): 12}
        self.assertEqual(
            userdb.check_no_regression(before, bad, list(before.keys())),
            [("zhong'guo", "中国")],
        )

    def test_main_writes_merged_file(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "a.txt").write_text("中国\tzhong'guo\t12\n", encoding="utf-8")
            (td / "b.txt").write_text("中国\tzhong'guo\t20\n", encoding="utf-8")
            out = td / "userdb-export.txt"
            self.assertEqual(userdb.main([str(td / "a.txt"), str(td / "b.txt"), "--out", str(out)]), 0)
            text = out.read_text(encoding="utf-8")
            self.assertIn("中国\tzhong'guo\t20", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
