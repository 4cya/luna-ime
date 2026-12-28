import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("sync", ROOT / "tools" / "sync.py")
sync = importlib.util.module_from_spec(spec)
sys.modules["sync"] = sync
spec.loader.exec_module(sync)


def item(rel, sha):
    return {"rel": rel, "path": Path(rel), "sha": sha, "size": 1}


class PlanTest(unittest.TestCase):
    def test_new_file_uploads(self):
        acts = sync.plan_actions([item("shared/a.txt", "s1")], {}, {"shared/a.txt": None})
        self.assertEqual(acts[0]["action"], "upload")

    def test_unchanged_skips(self):
        m = [item("shared/a.txt", "s1")]
        st = {"shared/a.txt": {"sha": "s1", "etag": "e1"}}
        acts = sync.plan_actions(m, st, {"shared/a.txt": "e1"})
        self.assertEqual(acts[0]["action"], "skip")

    def test_local_change_uploads(self):
        m = [item("shared/a.txt", "s2")]
        st = {"shared/a.txt": {"sha": "s1", "etag": "e1"}}
        acts = sync.plan_actions(m, st, {"shared/a.txt": "e1"})
        self.assertEqual(acts[0]["action"], "upload")

    def test_remote_change_downloads(self):
        m = [item("shared/a.txt", "s1")]
        st = {"shared/a.txt": {"sha": "s1", "etag": "e1"}}
        acts = sync.plan_actions(m, st, {"shared/a.txt": "e2"})
        self.assertEqual(acts[0]["action"], "download")

    def test_both_changed_conflicts(self):
        m = [item("shared/a.txt", "s2")]
        st = {"shared/a.txt": {"sha": "s1", "etag": "e1"}}
        acts = sync.plan_actions(m, st, {"shared/a.txt": "e2"})
        self.assertEqual(acts[0]["action"], "conflict")


class ManifestTest(unittest.TestCase):
    def test_manifest_scoping(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for rel in [
                "shared/custom_phrase.txt",
                "windows/weasel.custom.yaml",
                "android/trime_snippet.yaml",
                "devices/win-home/stats/2026-12-28.jsonl",
                "devices/phone-01/stats/2026-12-28.jsonl",
                "shared/x.txt.bak.20261228000000",
            ]:
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("x", encoding="utf-8")
            rels = {m["rel"] for m in sync.build_manifest(root, "windows", "win-home")}
            self.assertIn("shared/custom_phrase.txt", rels)
            self.assertIn("windows/weasel.custom.yaml", rels)
            self.assertIn("devices/win-home/stats/2026-12-28.jsonl", rels)
            self.assertNotIn("android/trime_snippet.yaml", rels)
            self.assertNotIn("devices/phone-01/stats/2026-12-28.jsonl", rels)
            self.assertFalse(any(".bak." in r for r in rels))


class StatsMergeTest(unittest.TestCase):
    def test_dedupe_by_event_id(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "d.jsonl"
            p.write_text(
                '{"event_id":"a","ts":1,"chars":3}\n{"event_id":"b","ts":2,"chars":4}\n',
                encoding="utf-8",
            )
            remote = b'{"event_id":"b","ts":2,"chars":4}\n{"event_id":"c","ts":3,"chars":5}\n'
            merged = sync.merge_stats(p, remote).decode("utf-8")
            ids = [json.loads(x)["event_id"] for x in merged.splitlines()]
            self.assertEqual(ids, ["a", "b", "c"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
