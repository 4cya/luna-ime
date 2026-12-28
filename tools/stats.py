"""统计事件汇总：读取 devices/<设备ID>/stats/*.jsonl，校验字段，按 event_id 去重后按日汇总。"""

import argparse
import json
import re
import sys
from pathlib import Path

SOURCES = ("pinyin", "voice", "phrase", "translation")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class StatsError(Exception):
    pass


def parse_line(line: str, origin: str) -> dict:
    try:
        event = json.loads(line)
    except json.JSONDecodeError as e:
        raise StatsError(f"{origin}: JSON 解析失败: {e}")
    if not isinstance(event, dict):
        raise StatsError(f"{origin}: 事件应为对象")
    for key in ("event_id", "date", "device_id", "ts", "source", "chars", "session_seq", "scene"):
        if key not in event:
            raise StatsError(f"{origin}: 缺少字段 {key}")
    if not isinstance(event["event_id"], str) or not event["event_id"]:
        raise StatsError(f"{origin}: event_id 应为非空字符串")
    if not isinstance(event["date"], str) or not DATE_RE.match(event["date"]):
        raise StatsError(f"{origin}: date 应为 YYYY-MM-DD")
    if not isinstance(event["device_id"], str) or not event["device_id"]:
        raise StatsError(f"{origin}: device_id 应为非空字符串")
    if isinstance(event["ts"], bool) or not isinstance(event["ts"], int) or event["ts"] < 0:
        raise StatsError(f"{origin}: ts 应为非负整数")
    if event["source"] not in SOURCES:
        raise StatsError(f"{origin}: source 应为 {'/'.join(SOURCES)}")
    if isinstance(event["chars"], bool) or not isinstance(event["chars"], int) or event["chars"] < 0:
        raise StatsError(f"{origin}: chars 应为非负整数")
    if isinstance(event["session_seq"], bool) or not isinstance(event["session_seq"], int) or event["session_seq"] < 0:
        raise StatsError(f"{origin}: session_seq 应为非负整数")
    if not isinstance(event["scene"], str):
        raise StatsError(f"{origin}: scene 应为字符串")
    return event


def load_events(root: Path) -> list[dict]:
    stats_dir = root / "devices"
    if not stats_dir.is_dir():
        raise StatsError(f"统计目录不存在: {stats_dir}")
    events = []
    seen = set()
    for path in sorted(stats_dir.glob("*/stats/*.jsonl")):
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            event = parse_line(line, f"{path}:{lineno}")
            if event["event_id"] in seen:
                continue
            seen.add(event["event_id"])
            events.append(event)
    return events


def summarize(events: list[dict]) -> dict:
    days = {}
    for event in events:
        day = days.setdefault(
            event["date"],
            {
                "pinyin": 0,
                "voice": 0,
                "phrase": 0,
                "translation": 0,
                "sessions": set(),
                "devices": set(),
            },
        )
        day[event["source"]] += event["chars"]
        day["sessions"].add((event["device_id"], event["session_seq"]))
        day["devices"].add(event["device_id"])
    return days


def format_table(days: dict) -> str:
    if not days:
        return "无统计数据"
    header = "日期\t拼音\t语音\t短语\t翻译\t总计\t会话\t设备"
    lines = [header]
    for date in sorted(days):
        day = days[date]
        total = day["pinyin"] + day["voice"] + day["phrase"] + day["translation"]
        lines.append(
            f"{date}\t{day['pinyin']}\t{day['voice']}\t{day['phrase']}\t{day['translation']}\t"
            f"{total}\t{len(day['sessions'])}\t{len(day['devices'])}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Luna 输入法按日字数统计")
    parser.add_argument("--root", default=".", help="包含 devices/ 的目录，默认当前目录")
    parser.add_argument("--date", help="只显示指定日期 YYYY-MM-DD")
    args = parser.parse_args(argv)
    try:
        days = summarize(load_events(Path(args.root)))
    except StatsError as e:
        print(f"错误: {e}", file=sys.stderr)
        return 2
    if args.date:
        if not DATE_RE.match(args.date):
            print("错误: --date 应为 YYYY-MM-DD", file=sys.stderr)
            return 2
        days = {k: v for k, v in days.items() if k == args.date}
    print(format_table(days))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
