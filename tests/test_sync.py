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


class RemoteDiscoverTest(unittest.TestCase):
    def test_parse_propfind_extracts_files(self):
        xml = (
            '<d:multistatus xmlns:d="DAV:">'
            '<d:response><d:href>/dav/luna-ime/shared/</d:href></d:response>'
            '<d:response><d:href>/dav/luna-ime/shared/custom_phrase.txt</d:href></d:response>'
            '<d:response><d:href>/dav/luna-ime/shared/scenes/scene_chat.dict.yaml</d:href></d:response>'
            '<d:response><d:href>/other/outside.txt</d:href></d:response>'
            "</d:multistatus>"
        )
        got = sync.parse_propfind(xml, "https://dav.example.com/dav/luna-ime")
        self.assertEqual(
            got,
            ["shared/custom_phrase.txt", "shared/scenes/scene_chat.dict.yaml"],
        )

    def test_remote_only_plans_download(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            local = [item("shared/a.txt", "s1")]
            merged = sync.merge_remote_manifest(
                local, ["shared/a.txt", "shared/new.txt"], root
            )
            acts = sync.plan_actions(
                merged, {}, {"shared/a.txt": None, "shared/new.txt": "e9"}
            )
            by_rel = {a["rel"]: a["action"] for a in acts}
            self.assertEqual(by_rel["shared/new.txt"], "download")
            self.assertEqual(by_rel["shared/a.txt"], "upload")


class EnsureDirsTest(unittest.TestCase):
    def test_creates_parent_root_first(self):
        client = sync.WebDAVClient.__new__(sync.WebDAVClient)
        calls = []
        client.mkcol = lambda rel: calls.append(rel)
        client.ensure_dirs("shared/scenes/a.yaml")
        self.assertEqual(calls, ["", "shared", "shared/scenes"])


class FakeWebDAV:
    """内存 WebDAV 替身：模拟 Depth:1 列举、ETag 与条件写入。"""

    def __init__(self, store=None, etags=None):
        self.store = dict(store or {})
        self.etags = dict(etags or {})
        self.uploads = []
        self._counter = 100

    def list_remote(self, rel=""):
        cur = "" if rel in ("", ".") else rel
        files, dirs = [], set()
        for path in self.store:
            parent = path.rsplit("/", 1)[0] if "/" in path else ""
            if parent == cur:
                files.append(path)
            if cur and path.startswith(cur + "/"):
                rest = path[len(cur) + 1:]
                if "/" in rest:
                    dirs.add(cur + "/" + rest.split("/", 1)[0])
            elif not cur and "/" in path:
                dirs.add(path.split("/", 1)[0])
        return sorted(files), sorted(dirs)

    def get_etag(self, rel):
        return self.etags.get(rel)

    def download(self, rel):
        if rel not in self.store:
            return None, None
        return self.store[rel], self.etags.get(rel)

    def upload(self, rel, data, etag):
        current = self.etags.get(rel)
        if etag is None and rel in self.store:
            raise sync.PreconditionFailed(f"上传 {rel} 时远端已存在（412）")
        if etag is not None and current != etag:
            raise sync.PreconditionFailed(f"上传 {rel} 时远端已变化（412）")
        self._counter += 1
        new_etag = f"e{self._counter}"
        self.store[rel] = data
        self.etags[rel] = new_etag
        self.uploads.append(rel)
        return new_etag


def write_file(root: Path, rel: str, data) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        p.write_bytes(data)
    else:
        p.write_text(data, encoding="utf-8")
    return p


class RunIntegrationTest(unittest.TestCase):
    def test_downloads_remote_only_files(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_file(root, "shared/existing.txt", "hello")
            (root / sync.STATE_NAME).write_text(
                json.dumps(
                    {
                        "shared/existing.txt": {
                            "sha": sync.sha256_bytes(b"hello"),
                            "etag": "e1",
                        }
                    }
                ),
                encoding="utf-8",
            )
            fake = FakeWebDAV(
                store={
                    "shared/existing.txt": b"hello",
                    "shared/new.txt": b"new-content",
                    "shared/scenes/scene.txt": b"scene",
                },
                etags={"shared/existing.txt": "e1", "shared/new.txt": "e2", "shared/scenes/scene.txt": "e3"},
            )
            code = sync.run(root, "windows", "win-home", fake, dry_run=False)
            self.assertEqual(code, 0)
            self.assertEqual((root / "shared/new.txt").read_text(encoding="utf-8"), "new-content")
            self.assertEqual((root / "shared/scenes/scene.txt").read_text(encoding="utf-8"), "scene")

    def test_other_device_stats_download_only(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            remote_bytes = b'{"event_id":"x","ts":1,"chars":5}\n'
            rel = "devices/phone-01/stats/2026-12-28.jsonl"
            fake = FakeWebDAV(store={rel: remote_bytes}, etags={rel: "e9"})
            code = sync.run(root, "windows", "win-home", fake, dry_run=False)
            self.assertEqual(code, 0)
            self.assertEqual((root / rel).read_bytes(), remote_bytes)
            self.assertNotIn(rel, fake.uploads)
            self.assertEqual(fake.store[rel], remote_bytes)

    def test_stats_merge_both_changed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rel = "devices/win-home/stats/2026-12-28.jsonl"
            base = b'{"event_id":"a","ts":1,"chars":3}\n'
            local = base + b'{"event_id":"b","ts":2,"chars":4}\n'
            remote_now = base + b'{"event_id":"c","ts":3,"chars":5}\n'
            write_file(root, rel, local)
            (root / sync.STATE_NAME).write_text(
                json.dumps({rel: {"sha": sync.sha256_bytes(base), "etag": "e1"}}),
                encoding="utf-8",
            )
            fake = FakeWebDAV(store={rel: remote_now}, etags={rel: "e2"})
            code = sync.run(root, "windows", "win-home", fake, dry_run=False)
            self.assertEqual(code, 0)
            local_ids = [json.loads(x)["event_id"] for x in (root / rel).read_text(encoding="utf-8").splitlines()]
            remote_ids = [json.loads(x)["event_id"] for x in fake.store[rel].decode("utf-8").splitlines()]
            self.assertEqual(local_ids, ["a", "b", "c"])
            self.assertEqual(remote_ids, ["a", "b", "c"])

    def test_upload_412_keeps_copies_and_continues(self):
        class Flaky412(FakeWebDAV):
            def __init__(self, *a, **kw):
                super().__init__(*a, **kw)
                self.failed = False

            def upload(self, rel, data, etag):
                if rel == "shared/a.txt" and not self.failed:
                    self.failed = True
                    raise sync.PreconditionFailed("上传 shared/a.txt 时远端已变化（412）")
                return super().upload(rel, data, etag)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_file(root, "shared/a.txt", "local-a")
            write_file(root, "shared/b.txt", "local-b")
            old_sha = sync.sha256_bytes(b"old-a")
            (root / sync.STATE_NAME).write_text(
                json.dumps({"shared/a.txt": {"sha": old_sha, "etag": "e1"}}),
                encoding="utf-8",
            )
            fake = Flaky412(
                store={"shared/a.txt": b"remote-a"},
                etags={"shared/a.txt": "e1"},
            )
            code = sync.run(root, "windows", "win-home", fake, dry_run=False)
            self.assertEqual(code, 3)
            self.assertEqual((root / "shared/a.txt").read_text(encoding="utf-8"), "local-a")
            self.assertEqual(fake.store.get("shared/b.txt"), b"local-b")
            names = [p.name for p in (root / "shared").iterdir()]
            self.assertTrue(any(".bak." in n for n in names), names)
            self.assertTrue(any(".remote." in n for n in names), names)


if __name__ == "__main__":
    unittest.main(verbosity=2)
