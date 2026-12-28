import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def write_events(base: Path, device: str, day: str, events: list[dict]) -> Path:
    path = base / "devices" / device / "stats" / f"{day}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n", encoding="utf-8")
    return path


def event(eid: str, date: str, device: str, source: str, chars: int, seq: int) -> dict:
    event_ts = 1798400000
    return {
        "event_id": eid,
        "date": date,
        "device_id": device,
        "ts": event_ts,
        "source": source,
        "chars": chars,
        "session_seq": seq,
        "scene": "default",
    }


class StatsTest(unittest.TestCase):
    def test_dedupe_and_sum_by_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_events(
                base,
                "win-home",
                "2026-12-28",
                [
                    event("e1", "2026-12-28", "win-home", "pinyin", 5, 1),
                    event("e2", "2026-12-28", "win-home", "voice", 8, 1),
                ],
            )
            write_events(
                base,
                "phone-01",
                "2026-12-28",
                [
                    event("e2", "2026-12-28", "phone-01", "voice", 8, 3),
                    event("e3", "2026-12-28", "phone-01", "pinyin", 4, 3),
                ],
            )
            out = subprocess.run(
                [sys.executable, "-I", str(ROOT / "tools" / "stats.py"), "--root", str(base)],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("2026-12-28\t9\t8\t0\t0\t17\t2\t2", out.stdout)

    def test_invalid_line_reports_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            path = write_events(base, "win-home", "2026-12-28", [event("e1", "2026-12-28", "win-home", "pinyin", 5, 1)])
            with path.open("a", encoding="utf-8") as f:
                f.write('{"event_id":"e9","date":"2026-12-28"}\n')
            out = subprocess.run(
                [sys.executable, "-I", str(ROOT / "tools" / "stats.py"), "--root", str(base)],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(out.returncode, 2)
            self.assertIn(f"{path}:2", out.stderr)
            self.assertIn("缺少字段", out.stderr)

    def test_date_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_events(base, "win-home", "2026-12-28", [event("e1", "2026-12-28", "win-home", "pinyin", 5, 1)])
            write_events(base, "win-home", "2026-12-29", [event("e2", "2026-12-29", "win-home", "voice", 6, 2)])
            out = subprocess.run(
                [sys.executable, "-I", str(ROOT / "tools" / "stats.py"), "--root", str(base), "--date", "2026-12-29"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(out.returncode, 0)
            self.assertIn("2026-12-29\t0\t6", out.stdout)
            self.assertNotIn("2026-12-28", out.stdout)


if __name__ == "__main__":
    unittest.main()
