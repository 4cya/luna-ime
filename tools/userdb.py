#!/usr/bin/env python3
"""用户词频文本导出工具（仅标准库）。

职责：解析 rime_dict_manager 导出的三列文本（词语<Tab>编码<Tab>次数），
校验后按（编码，词语）键取最大值幂等合并到 devices/<设备ID>/userdb-export.txt，
并可生成可导入 RIME 的合并文本。非法行直接报错，不静默修正。
"""
import argparse
import re
import sys
from pathlib import Path

SYLLABLE = re.compile(r"^[a-z]+$")


class UserdbError(RuntimeError):
    pass


def parse_export(text: str) -> dict:
    """解析三列文本，返回 {(code, word): count}。非法行报错并指出行号。"""
    entries = {}
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 3:
            raise UserdbError(f"第 {lineno} 行列数应为 3，实际 {len(parts)}：{line!r}")
        word, code, count_raw = parts
        code = code.strip().lower()
        syllables = [s for s in code.replace("'", " ").split() if s]
        if not syllables or any(not SYLLABLE.match(s) for s in syllables):
            raise UserdbError(f"第 {lineno} 行编码不是合法全拼：{code!r}")
        if not count_raw.strip().lstrip("-").isdigit() or int(count_raw) < 0:
            raise UserdbError(f"第 {lineno} 行次数不是非负整数：{count_raw!r}")
        count = int(count_raw)
        key = (code.replace(" ", "'"), word)
        if key not in entries or count > entries[key]:
            entries[key] = count
    return entries


def load_entries(path: Path) -> dict:
    return parse_export(path.read_text(encoding="utf-8-sig"))


def merge_entries(base: dict, incoming: dict) -> dict:
    merged = dict(base)
    for key, count in incoming.items():
        if key not in merged or count > merged[key]:
            merged[key] = count
    return merged


def render(entries: dict) -> str:
    lines = [
        "# Luna 用户词频导出（词语<Tab>编码<Tab>次数），合并时按（编码，词语）取最大值"
    ]
    for (code, word), count in sorted(entries.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        lines.append(f"{word}\t{code}\t{count}")
    return "\n".join(lines) + "\n"


def check_no_regression(before: dict, after: dict, probe_words: list) -> list:
    """检查探针词条次数是否回退：after 中任一探针词更低视为回退。"""
    return [w for w in probe_words if after.get(w, -1) < before.get(w, -1)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="用户词频文本合并工具")
    ap.add_argument("inputs", nargs="+", help="导出的三列文本文件（可多个）")
    ap.add_argument("--out", required=True, help="合并输出文件（userdb-export.txt 或导入文本）")
    ap.add_argument("--base", default=None, help="已有合并文件，先加载为基线再合并输入")
    args = ap.parse_args(argv)

    try:
        base = load_entries(Path(args.base)) if args.base and Path(args.base).exists() else {}
        merged = dict(base)
        for name in args.inputs:
            merged = merge_entries(merged, load_entries(Path(name)))
    except (UserdbError, OSError) as e:
        print(f"错误：{e}", file=sys.stderr)
        return 2

    # 回退自检：基线中已有词条的次数在合并后不得降低，否则拒绝写出。
    regressed = check_no_regression(base, merged, list(base.keys()))
    if regressed:
        print(f"错误：合并后已有词条次数回退，拒绝写出：{regressed[:5]}", file=sys.stderr)
        return 3

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(merged), encoding="utf-8")
    print(f"已合并 {len(args.inputs)} 个文件，共 {len(merged)} 条，写入 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
