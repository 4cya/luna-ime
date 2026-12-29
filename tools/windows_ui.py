#!/usr/bin/env python3
"""Luna Windows 设置界面（Tkinter 简陋版）。

运行（仓库根目录）：python tools/windows_ui.py
仅使用标准库；数据源均为本仓库文件与 %APPDATA%\\Rime 本地配置，不写凭据文件。
外观/方案/短语/场景保存后需点击「部署配置」并在小狼毫托盘重新部署。
"""
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

if getattr(sys, "frozen", False):
    ROOT = Path(os.environ.get("APPDATA", "")) / "Rime"
else:
    ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

from tools import stats as stats_mod

SCENES = ("default", "chat", "work", "code")
PHRASE_HEADER = (
    "# Rime table\n"
    "# coding: utf-8\n"
    "#@/db_name\tcustom_phrase.txt\n"
    "#@/db_type\ttabledb\n"
    "#\n"
    "# 自定义短语：文本<Tab>编码<Tab>权重，改动后重新部署生效。\n"
)
CODE_RE = re.compile(r"^[a-z']+$")


# ---------- 纯逻辑（无 Tk 依赖，可单测） ----------

def rime_dir() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "Rime"


def repo_windows_patch() -> Path:
    return ROOT / "windows" / "weasel.custom.yaml"


def live_weasel_patch() -> Path:
    return rime_dir() / "weasel.custom.yaml"


def normalize_color(value: str) -> str:
    digits = re.sub(r"[^0-9a-fA-F]", "", value or "")[-6:]
    return "#" + digits.upper() if len(digits) == 6 else "#FFFFFF"


def parse_preset_color_schemes(text: str) -> list[dict]:
    schemes = []
    current = None
    in_preset = False
    for line in text.splitlines():
        if re.match(r"^preset_color_schemes:\s*$", line):
            in_preset = True
            continue
        if in_preset and line and not line[0].isspace():
            break
        if not in_preset:
            continue
        m = re.match(r"^  ([A-Za-z0-9_]+):\s*$", line)
        if m:
            current = {"key": m.group(1), "name": m.group(1)}
            schemes.append(current)
            continue
        m = re.match(r"^    ([A-Za-z0-9_]+):\s*(.*?)\s*$", line)
        if m and current is not None:
            key, value = m.group(1), m.group(2).strip().strip('"')
            current[key] = value
    return schemes


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def read_weasel_style(path: Path) -> dict:
    style = {
        "color_scheme": "default",
        "font_face": "Microsoft YaHei",
        "font_point": 14,
        "horizontal": False,
        "inline_preedit": False,
        "preedit_type": "composition",
    }
    if not path.is_file():
        return style
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s+(color_scheme|font_face|preedit_type):\s*(.+?)\s*$", line)
        if m:
            style[m.group(1)] = _unquote(m.group(2))
            continue
        m = re.match(r"^\s+(font_point):\s*(\d+)\s*$", line)
        if m:
            style[m.group(1)] = int(m.group(2))
            continue
        m = re.match(r"^\s+(horizontal|inline_preedit):\s*(true|false)\s*$", line)
        if m:
            style[m.group(1)] = m.group(2) == "true"
    return style


def format_weasel_style(style: dict) -> str:
    def yn(v) -> str:
        return "true" if v else "false"

    return (
        "# Luna 设置界面生成：Windows 外观补丁，保存后重新部署生效。\n"
        "patch:\n"
        "  style:\n"
        f"    color_scheme: {_unquote(str(style['color_scheme']))}\n"
        f"    font_face: \"{_unquote(str(style['font_face']))}\"\n"
        f"    font_point: {int(style['font_point'])}\n"
        f"    horizontal: {yn(style['horizontal'])}\n"
        f"    inline_preedit: {yn(style['inline_preedit'])}\n"
        f"    preedit_type: {_unquote(str(style['preedit_type']))}\n"
    )


def write_weasel_style(style: dict, paths) -> None:
    text = format_weasel_style(style)
    for path in paths:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


def parse_schema_list(text: str) -> list[str]:
    out = []
    for name in re.findall(r"(?:-\s*schema:|-\s*\{\s*schema:)\s*([A-Za-z0-9_]+)", text):
        if name not in out:
            out.append(name)
    return out


def format_schema_list(schemas: list[str]) -> str:
    lines = ["patch:", "  schema_list:"]
    lines += [f"    - schema: {s}" for s in schemas]
    return "\n".join(lines) + "\n"


def parse_phrases(text: str) -> list[dict]:
    rows = []
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 3:
            raise ValueError(f"短语行格式错误（应为三列 Tab）：{line!r}")
        rows.append({"text": parts[0], "code": parts[1], "weight": parts[2]})
    return rows


def validate_phrase(row: dict) -> None:
    if not row["text"].strip():
        raise ValueError("文本不能为空。")
    if not CODE_RE.match(row["code"].strip()):
        raise ValueError("编码只能包含小写字母与单引号。")
    try:
        weight = int(str(row["weight"]).strip())
    except ValueError:
        raise ValueError("权重必须为整数。")
    if weight < 0:
        raise ValueError("权重不能为负数。")


def format_phrases(rows: list[dict]) -> str:
    lines = [PHRASE_HEADER]
    for row in rows:
        validate_phrase(row)
        lines.append(f"{row['text']}\t{row['code']}\t{int(str(row['weight']).strip())}\n")
    return "".join(lines)


def parse_scene_entries(text: str) -> list[dict]:
    rows = []
    in_body = False
    for raw in text.splitlines():
        line = raw.rstrip("\r")
        if line == "...":
            in_body = True
            continue
        if not in_body or not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) == 3:
            rows.append({"text": parts[0], "code": parts[1], "weight": parts[2]})
    return rows


def format_scene_entries(header_text: str, rows: list[dict]) -> str:
    lines = header_text.splitlines(keepends=True)
    sep = next((i for i, line in enumerate(lines) if line.rstrip("\r\n") == "..."), None)
    if sep is None:
        raise ValueError("场景词库缺少 ... 分隔行。")
    for row in rows:
        validate_phrase(row)
    head = "".join(lines[: sep + 1]) + "# 示例条目请按需增删：文本<Tab>全拼编码<Tab>权重\n"
    body = "".join(
        f"{r['text']}\t{r['code']}\t{int(str(r['weight']).strip())}\n" for r in rows
    )
    return head + body


def chinese_english_enabled(text: str) -> bool:
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if re.search(r"name:\s*chinese_english", line)), None)
    if start is None:
        return False
    for line in lines[start + 1 : start + 6]:
        if re.search(r"-\s*name:", line):
            break
        m = re.match(r"\s*reset:\s*(\d+)\s*$", line)
        if m:
            return m.group(1) == "1"
    return False


def set_chinese_english(text: str, enabled: bool) -> str:
    lines = text.splitlines(keepends=True)
    start = None
    for i, line in enumerate(lines):
        if re.search(r"name:\s*chinese_english", line):
            start = i
            break
    if start is None:
        raise ValueError("rime_frost.custom.yaml 中未找到 chinese_english 开关。")
    value = "1" if enabled else "0"
    indent = None
    for j in range(start + 1, min(start + 7, len(lines))):
        m = re.match(r"^(\s*)reset:\s*\d+\s*$", lines[j])
        if m:
            lines[j] = f"{m.group(1)}reset: {value}\n"
            return "".join(lines)
        m = re.match(r"^(\s*)states:", lines[j])
        if m:
            indent = m.group(1)
            lines.insert(j, f"{indent}reset: {value}\n")
            return "".join(lines)
    raise ValueError("chinese_english 开关块格式异常。")


def read_scene_state(path: Path) -> str:
    if path.is_file():
        text = path.read_text(encoding="utf-8").strip()
        if text in SCENES:
            return text
    return "default"


def stats_rows(root: Path, date: str = ""):
    days = stats_mod.summarize(stats_mod.load_events(Path(root)))
    if date:
        if not stats_mod.DATE_RE.match(date):
            raise stats_mod.StatsError("--date 应为 YYYY-MM-DD")
        days = {k: v for k, v in days.items() if k == date}
    rows = []
    for day_date in sorted(days):
        day = days[day_date]
        total = day["pinyin"] + day["voice"] + day["phrase"] + day["translation"]
        rows.append(
            (day_date, day["pinyin"], day["voice"], day["phrase"],
             day["translation"], total, len(day["sessions"]), len(day["devices"]))
        )
    return rows


def weasel_deployer() -> Path | None:
    bases = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Rime",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Rime",
    ]
    for base in bases:
        for exe in sorted(base.glob("weasel-*/WeaselDeployer.exe")):
            return exe
    return None


def load_color_schemes() -> list[dict]:
    candidates = [rime_dir() / "build" / "weasel.yaml"]
    pf = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Rime"
    candidates += sorted(pf.glob("weasel-*/data/weasel.yaml"))
    for path in candidates:
        if path.is_file():
            schemes = parse_preset_color_schemes(path.read_text(encoding="utf-8", errors="ignore"))
            if schemes:
                return schemes
    return [{"key": "default", "name": "default"}]


# ---------- Tk 界面 ----------

FONT = "Microsoft YaHei UI"
FONT_BRAND = "Georgia"

INK = "#13232B"
INK_SOFT = "#1D323C"
PAPER = "#F3F6F6"
SURFACE = "#FFFFFF"
LINE = "#E1E8E8"
TEXT = "#15262C"
MUTED = "#688087"
ACCENT = "#256E65"
ACCENT_HOVER = "#1D5C54"
ACCENT_SOFT = "#DCEEEB"
MOON = "#E7C98F"

PAGES = [
    ("overview", "概览", "输入法环境与当前状态"),
    ("appearance", "外观", "候选窗配色、字体与显示方式"),
    ("schema", "方案与短语", "启用的输入方案、候选译文与自定义短语"),
    ("scene", "场景", "当前场景与场景词库"),
    ("stats", "统计", "按日汇总的输入字数"),
    ("sync", "同步", "通过 WebDAV 同步配置与统计"),
    ("voice", "语音", "本地 SenseVoice 离线识别"),
    ("log", "日志", "操作与后台任务记录"),
]


def apply_style(root: tk.Tk) -> None:
    root.configure(bg=SURFACE)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=SURFACE, foreground=TEXT, font=(FONT, 10))
    style.configure("TFrame", background=SURFACE)
    style.configure("TLabel", background=SURFACE, foreground=TEXT, font=(FONT, 10))
    style.configure("Muted.TLabel", background=SURFACE, foreground=MUTED, font=(FONT, 9))
    style.configure("Section.TLabel", background=SURFACE, foreground=TEXT, font=(FONT, 11, "bold"))
    style.configure(
        "TButton",
        background="#EDF3F2",
        foreground=TEXT,
        bordercolor=LINE,
        lightcolor="#EDF3F2",
        darkcolor="#EDF3F2",
        relief="flat",
        borderwidth=0,
        padding=(14, 7),
        font=(FONT, 10),
    )
    style.map(
        "TButton",
        background=[("active", "#E0EAE8"), ("disabled", "#F2F5F5")],
        foreground=[("disabled", MUTED)],
    )
    style.configure(
        "Primary.TButton",
        background=ACCENT,
        foreground="#FFFFFF",
        bordercolor=ACCENT,
        lightcolor=ACCENT,
        darkcolor=ACCENT,
    )
    style.map(
        "Primary.TButton",
        background=[("active", ACCENT_HOVER), ("disabled", "#A8C4C0")],
        foreground=[("disabled", "#F2F7F6")],
    )
    style.configure(
        "Quiet.TButton",
        background=SURFACE,
        foreground=ACCENT,
        bordercolor=SURFACE,
        lightcolor=SURFACE,
        darkcolor=SURFACE,
    )
    style.map("Quiet.TButton", background=[("active", ACCENT_SOFT)])
    style.configure(
        "TEntry",
        fieldbackground="#F8FAFA",
        foreground=TEXT,
        bordercolor=LINE,
        lightcolor=LINE,
        darkcolor=LINE,
        padding=6,
    )
    style.map("TEntry", bordercolor=[("focus", ACCENT)])
    style.configure(
        "TCombobox",
        fieldbackground="#F8FAFA",
        background="#F8FAFA",
        foreground=TEXT,
        bordercolor=LINE,
        lightcolor=LINE,
        darkcolor=LINE,
        arrowcolor=MUTED,
        padding=5,
    )
    style.map("TCombobox", fieldbackground=[("readonly", "#F8FAFA")], bordercolor=[("focus", ACCENT)])
    style.configure(
        "TSpinbox",
        fieldbackground="#F8FAFA",
        foreground=TEXT,
        bordercolor=LINE,
        lightcolor=LINE,
        darkcolor=LINE,
        arrowcolor=MUTED,
        padding=5,
    )
    style.configure(
        "TCheckbutton",
        background=SURFACE,
        foreground=TEXT,
        font=(FONT, 10),
        indicatorcolor="#F8FAFA",
        indicatorforeground=ACCENT,
        bordercolor=LINE,
    )
    style.map(
        "TCheckbutton",
        background=[("active", SURFACE)],
        indicatorcolor=[("selected", ACCENT)],
    )
    style.configure(
        "TRadiobutton",
        background=SURFACE,
        foreground=TEXT,
        font=(FONT, 10),
        indicatorcolor="#F8FAFA",
        indicatorforeground=ACCENT,
    )
    style.map("TRadiobutton", background=[("active", SURFACE)], indicatorcolor=[("selected", ACCENT)])
    style.configure("TSeparator", background=LINE)
    style.configure(
        "Treeview",
        background=SURFACE,
        fieldbackground=SURFACE,
        foreground=TEXT,
        bordercolor=LINE,
        lightcolor=LINE,
        darkcolor=LINE,
        rowheight=30,
        font=(FONT, 10),
    )
    style.map("Treeview", background=[("selected", ACCENT_SOFT)], foreground=[("selected", TEXT)])
    style.configure(
        "Treeview.Heading",
        background="#F4F7F7",
        foreground=MUTED,
        relief="flat",
        borderwidth=0,
        font=(FONT, 9, "bold"),
        padding=(8, 6),
    )
    style.map("Treeview.Heading", background=[("active", "#EAF1F0")])


class LunaUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Luna 输入法设置（Windows）")
        root.geometry("1120x720")
        root.minsize(940, 620)
        apply_style(root)
        self.log_queue: queue.Queue = queue.Queue()
        self.schemes = load_color_schemes()
        self.scheme_by_key = {s["key"]: s for s in self.schemes}
        self.pages: dict[str, tk.Frame] = {}
        self.nav_items: dict[str, dict] = {}
        self.current_page = ""
        self.status = tk.StringVar(value="就绪")

        self._build_sidebar()
        self._build_content()
        self._build_overview()
        self._build_appearance()
        self._build_schema_phrases()
        self._build_scene()
        self._build_stats()
        self._build_sync()
        self._build_voice()
        self._build_log_tab()
        self._select_page("overview")
        self.root.after(150, self._poll_log)

    def _build_sidebar(self) -> None:
        self.sidebar = tk.Frame(self.root, bg=INK, width=224)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        brand = tk.Frame(self.sidebar, bg=INK)
        brand.pack(fill="x", padx=22, pady=(24, 6))
        mark = tk.Canvas(brand, width=30, height=30, bg=INK, highlightthickness=0)
        mark.pack(side="left")
        mark.create_oval(4, 3, 26, 27, fill=MOON, outline="")
        mark.create_oval(12, 1, 31, 22, fill=INK, outline="")
        name_box = tk.Frame(brand, bg=INK)
        name_box.pack(side="left", padx=(10, 0))
        tk.Label(name_box, text="Luna", bg=INK, fg="#F4F7F5", font=(FONT_BRAND, 20, "bold")).pack(anchor="w")
        tk.Label(name_box, text="中文输入法", bg=INK, fg="#8AA2A8", font=(FONT, 8)).pack(anchor="w")

        tk.Frame(self.sidebar, bg=INK).pack(fill="x", pady=8)

        def nav_group(label: str, keys: list[str]) -> None:
            tk.Label(
                self.sidebar, text=label, bg=INK, fg="#789196", font=(FONT, 8), anchor="w"
            ).pack(fill="x", padx=24, pady=(10, 4))
            for key in keys:
                title = next(p[1] for p in PAGES if p[0] == key)
                row = tk.Frame(self.sidebar, bg=INK, cursor="hand2")
                row.pack(fill="x", padx=12, pady=1)
                bar = tk.Frame(row, bg=INK, width=3, height=22)
                bar.pack(side="left", padx=(0, 12), pady=8)
                lbl = tk.Label(row, text=title, bg=INK, fg="#B7C7CA", font=(FONT, 10), anchor="w")
                lbl.pack(side="left", fill="x", expand=True, pady=8)
                self.nav_items[key] = {"row": row, "bar": bar, "label": lbl}
                for widget in (row, lbl):
                    widget.bind("<Button-1>", lambda _e, k=key: self._select_page(k))
                    widget.bind("<Enter>", lambda _e, k=key: self._nav_hover(k, True))
                    widget.bind("<Leave>", lambda _e, k=key: self._nav_hover(k, False))

        nav_group("设置", ["overview", "appearance", "schema", "scene"])
        nav_group("运行", ["stats", "sync", "voice", "log"])

        footer = tk.Frame(self.sidebar, bg=INK)
        footer.pack(side="bottom", fill="x", padx=22, pady=(10, 16))
        tk.Frame(footer, bg="#27404A", height=1).pack(fill="x", pady=(0, 12))
        status_row = tk.Frame(footer, bg=INK)
        status_row.pack(fill="x")
        dot = tk.Canvas(status_row, width=10, height=10, bg=INK, highlightthickness=0)
        dot.pack(side="left", pady=3)
        dot.create_oval(2, 2, 8, 8, fill="#79C7B5", outline="")
        tk.Label(
            status_row, textvariable=self.status, bg=INK, fg="#9FB3B7", font=(FONT, 8),
            wraplength=160, justify="left", anchor="w"
        ).pack(side="left", padx=8)
        tk.Label(footer, text="v0.1 · getluna.cc", bg=INK, fg="#567078", font=(FONT, 8)).pack(
            anchor="w", pady=(10, 0)
        )

    def _nav_hover(self, key: str, entering: bool) -> None:
        if key == self.current_page:
            return
        item = self.nav_items[key]
        bg = INK_SOFT if entering else INK
        fg = "#DCE8E8" if entering else "#B7C7CA"
        item["row"].configure(bg=bg)
        item["label"].configure(bg=bg, fg=fg)

    def _build_content(self) -> None:
        self.content = tk.Frame(self.root, bg=SURFACE)
        self.content.pack(side="left", fill="both", expand=True)
        header = tk.Frame(self.content, bg=SURFACE)
        header.pack(fill="x", padx=30, pady=(22, 14))
        titles = tk.Frame(header, bg=SURFACE)
        titles.pack(side="left")
        self.page_title = tk.StringVar()
        self.page_subtitle = tk.StringVar()
        tk.Label(titles, textvariable=self.page_title, bg=SURFACE, fg=TEXT, font=(FONT, 20, "bold")).pack(anchor="w")
        tk.Label(titles, textvariable=self.page_subtitle, bg=SURFACE, fg=MUTED, font=(FONT, 9)).pack(anchor="w", pady=(3, 0))
        actions = tk.Frame(header, bg=SURFACE)
        actions.pack(side="right", anchor="e")
        ttk.Button(actions, text="部署到小狼毫", style="Primary.TButton", command=self.deploy).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="重新部署", command=self.redeploy).pack(side="left")
        tk.Frame(self.content, bg=LINE, height=1).pack(fill="x")
        self.page_host = tk.Frame(self.content, bg=SURFACE)
        self.page_host.pack(fill="both", expand=True)

    def _new_page(self, key: str) -> tk.Frame:
        page = tk.Frame(self.page_host, bg=SURFACE)
        self.pages[key] = page
        return page

    def _select_page(self, key: str) -> None:
        if key == self.current_page:
            return
        if self.current_page:
            old = self.nav_items[self.current_page]
            old["row"].configure(bg=INK)
            old["bar"].configure(bg=INK)
            old["label"].configure(bg=INK, fg="#B7C7CA")
            self.pages[self.current_page].pack_forget()
        item = self.nav_items[key]
        item["row"].configure(bg=INK_SOFT)
        item["bar"].configure(bg=MOON)
        item["label"].configure(bg=INK_SOFT, fg="#F0F5F4")
        meta = next(p for p in PAGES if p[0] == key)
        self.page_title.set(meta[1])
        self.page_subtitle.set(meta[2])
        self.pages[key].pack(fill="both", expand=True, padx=30, pady=20)
        self.current_page = key

    # --- 日志与后台任务 ---
    def log(self, text: str) -> None:
        self.log_queue.put(text)

    def _poll_log(self) -> None:
        try:
            while True:
                line = self.log_queue.get_nowait()
                self.status.set(line.strip().splitlines()[-1] if line.strip() else "")
                self.log_text.insert("end", line if line.endswith("\n") else line + "\n")
                self.log_text.see("end")
        except queue.Empty:
            pass
        self.root.after(150, self._poll_log)

    def run_bg(self, title: str, fn) -> None:
        self.log(f"{title}…\n")

        def worker():
            try:
                out = fn()
                self.log_queue.put(f"{title}完成。\n{out}\n")
            except Exception as e:  # 界面层统一报错
                self.log_queue.put(f"{title}失败：{e}\n")

        threading.Thread(target=worker, daemon=True).start()

    def _run_powershell(self, args) -> str:
        exe = shutil.which("pwsh") or shutil.which("powershell") or "powershell"
        proc = subprocess.run(
            [exe, "-NoProfile", "-ExecutionPolicy", "Bypass", *args],
            cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
        )
        return (proc.stdout or "") + (proc.stderr or "") + (f"退出码 {proc.returncode}\n" if proc.returncode else "")

    def deploy(self) -> None:
        self.run_bg("部署配置", lambda: self._run_powershell(["-File", str(ROOT / "deploy" / "windows.ps1")]))

    def redeploy(self) -> None:
        def fn():
            exe = weasel_deployer()
            if exe is None:
                return "未找到 WeaselDeployer.exe。请在小狼毫托盘菜单手动重新部署。"
            proc = subprocess.run([str(exe), "/deploy"], cwd=str(exe.parent), capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=120)
            return (proc.stdout or "") + (proc.stderr or "") + "\n若构建时间未更新，请在托盘菜单手动重新部署。"

        self.run_bg("重新部署", fn)

    # --- 概览 ---
    def _build_overview(self) -> None:
        page = self._new_page("overview")
        ttk.Label(page, text="环境", style="Section.TLabel").pack(anchor="w", pady=(0, 10))
        self.overview_vars: dict[str, tk.StringVar] = {}
        rows = [
            ("repo", "仓库根目录"),
            ("rime", "Rime 数据目录"),
            ("deployer", "WeaselDeployer"),
            ("schema", "当前方案文件"),
            ("scene", "场景状态文件"),
            ("webdav", "WebDAV 凭据"),
            ("voice", "本地语音模型"),
        ]
        table = tk.Frame(page, bg=SURFACE)
        table.pack(fill="x")
        for key, label in rows:
            var = tk.StringVar()
            self.overview_vars[key] = var
            row = tk.Frame(table, bg=SURFACE)
            row.pack(fill="x")
            tk.Label(row, text=label, bg=SURFACE, fg=MUTED, font=(FONT, 9), width=16, anchor="w").pack(
                side="left", pady=9
            )
            tk.Label(row, textvariable=var, bg=SURFACE, fg=TEXT, font=(FONT, 10), anchor="w", justify="left").pack(
                side="left", pady=9, padx=(8, 0)
            )
            tk.Frame(table, bg=LINE, height=1).pack(fill="x")
        action_row = ttk.Frame(page)
        action_row.pack(anchor="w", pady=(18, 0))
        ttk.Button(action_row, text="刷新状态", command=self._refresh_overview).pack(side="left")
        ttk.Button(action_row, text="打开 Rime 目录", style="Quiet.TButton",
                   command=lambda: os.startfile(str(rime_dir()))).pack(side="left", padx=(8, 0))
        ttk.Label(
            page,
            text="外观、方案、短语与场景修改后保存到仓库，点击右上角「部署到小狼毫」复制配置，再点「重新部署」使候选窗生效。",
            style="Muted.TLabel", wraplength=760, justify="left",
        ).pack(anchor="w", pady=(22, 0))
        self._refresh_overview()

    def _refresh_overview(self) -> None:
        rd = rime_dir()
        deployer = weasel_deployer()
        model = ROOT / "models" / "sensevoice"
        webdav_parts = []
        for env, name in (("LUNA_WEBDAV_URL", "地址"), ("LUNA_WEBDAV_USER", "用户"), ("LUNA_WEBDAV_PASSWORD", "密码")):
            webdav_parts.append(f"{name}{'已设置' if os.environ.get(env) else '未设置'}")
        self.overview_vars["repo"].set(str(ROOT))
        self.overview_vars["rime"].set(f"{rd}  ·  {'存在' if rd.is_dir() else '未找到'}")
        self.overview_vars["deployer"].set(str(deployer) if deployer else "未找到")
        self.overview_vars["schema"].set("default.custom.yaml 存在" if (rd / "default.custom.yaml").is_file() else "default.custom.yaml 缺失")
        scene_text = f"{rd / 'luna_scene.txt'}  ·  {'存在' if (rd / 'luna_scene.txt').is_file() else '未设置'}"
        self.overview_vars["scene"].set(scene_text)
        self.overview_vars["webdav"].set("  ·  ".join(webdav_parts))
        self.overview_vars["voice"].set(f"{model}  ·  {'就绪' if (model / 'model.int8.onnx').is_file() else '未放置'}")
        if hasattr(self, "page_title") and self.current_page == "overview":
            self.status.set("就绪")

    # --- 外观 ---
    def _build_appearance(self) -> None:
        page = self._new_page("appearance")
        init_path = live_weasel_patch() if live_weasel_patch().is_file() else repo_windows_patch()
        style = read_weasel_style(init_path)
        self.var_scheme = tk.StringVar(value=style["color_scheme"])
        self.var_font = tk.StringVar(value=str(style["font_face"]))
        self.var_point = tk.IntVar(value=int(style["font_point"]))
        self.var_horizontal = tk.BooleanVar(value=bool(style["horizontal"]))
        self.var_inline = tk.BooleanVar(value=bool(style["inline_preedit"]))
        self.var_preedit = tk.StringVar(value=str(style["preedit_type"]))

        keys = [s["key"] for s in self.schemes]
        if style["color_scheme"] not in keys:
            keys.append(style["color_scheme"])
        ttk.Label(page, text="配色方案").grid(row=0, column=0, sticky="w", pady=4)
        self.combo_scheme = ttk.Combobox(page, textvariable=self.var_scheme, values=keys, width=28)
        self.combo_scheme.grid(row=0, column=1, sticky="w")
        self.combo_scheme.bind("<<ComboboxSelected>>", lambda _e: self._preview_scheme())
        ttk.Label(page, text="字体").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(page, textvariable=self.var_font, width=32).grid(row=1, column=1, sticky="w")
        ttk.Label(page, text="字号").grid(row=2, column=0, sticky="w", pady=4)
        ttk.Spinbox(page, from_=8, to=28, textvariable=self.var_point, width=10).grid(row=2, column=1, sticky="w")
        ttk.Checkbutton(page, text="横排候选窗", variable=self.var_horizontal).grid(row=3, column=1, sticky="w")
        ttk.Checkbutton(page, text="内嵌预编辑", variable=self.var_inline).grid(row=4, column=1, sticky="w")
        ttk.Label(page, text="预编辑类型").grid(row=5, column=0, sticky="w", pady=4)
        ttk.Combobox(page, textvariable=self.var_preedit, values=["composition", "preedit"], width=20).grid(row=5, column=1, sticky="w")

        self.preview = tk.Canvas(page, width=420, height=110, highlightthickness=1, highlightbackground="#999999")
        self.preview.grid(row=6, column=1, sticky="w", pady=10)
        ttk.Button(page, text="保存外观设置", command=self._save_appearance).grid(row=7, column=1, sticky="w")
        ttk.Label(page, text="保存写入仓库 windows/weasel.custom.yaml；点击右上角「部署到小狼毫」并「重新部署」生效。").grid(row=8, column=1, sticky="w", pady=6)
        self._preview_scheme()

    def _preview_scheme(self) -> None:
        scheme = self.scheme_by_key.get(self.var_scheme.get(), {})
        back = normalize_color(scheme.get("back_color", "#FFFFFF"))
        text_c = normalize_color(scheme.get("text_color", "#000000"))
        hilited_back = normalize_color(scheme.get("hilited_candidate_back_color", scheme.get("hilited_back_color", back)))
        hilited_text = normalize_color(scheme.get("hilited_candidate_text_color", text_c))
        c = self.preview
        c.delete("all")
        c.create_rectangle(0, 0, 420, 110, fill=back, outline="")
        c.create_rectangle(12, 30, 170, 78, fill=hilited_back, outline="")
        c.create_text(34, 54, text="你好", fill=hilited_text, font=(self.var_font.get() or "Microsoft YaHei", 14))
        c.create_text(250, 54, text=f"{self.var_scheme.get()} 预览", fill=text_c, font=(self.var_font.get() or "Microsoft YaHei", 11))

    def _save_appearance(self) -> None:
        style = {
            "color_scheme": self.var_scheme.get().strip() or "default",
            "font_face": self.var_font.get().strip() or "Microsoft YaHei",
            "font_point": int(self.var_point.get()),
            "horizontal": self.var_horizontal.get(),
            "inline_preedit": self.var_inline.get(),
            "preedit_type": self.var_preedit.get().strip() or "composition",
        }
        write_weasel_style(style, [repo_windows_patch()])
        self.log("外观设置已保存。\n")
        messagebox.showinfo("已保存", "外观设置已写入仓库 windows/weasel.custom.yaml。请点「部署配置」，再点「重新部署」。")

    # --- 方案与短语 ---
    def _build_schema_phrases(self) -> None:
        page = self._new_page("schema")
        ttk.Label(page, text="启用方案（顺序即优先级）").pack(anchor="w")
        self.schema_list = tk.Listbox(page, height=4, width=32, bg="#F8FAFA", fg=TEXT, relief="flat",
                                       highlightthickness=1, highlightbackground=LINE, highlightcolor=ACCENT,
                                       selectbackground=ACCENT_SOFT, selectforeground=TEXT, font=(FONT, 10),
                                       activestyle="none", borderwidth=0)
        self.schema_list.pack(anchor="w", pady=4)
        avail = sorted({p.name[: -len(".schema.yaml")] for p in rime_dir().glob("*.schema.yaml")})
        if "rime_frost" in avail:
            avail.remove("rime_frost")
            avail.insert(0, "rime_frost")
        self.var_avail = tk.StringVar(value=avail[0] if avail else "rime_frost")
        row = ttk.Frame(page)
        row.pack(anchor="w")
        ttk.Combobox(row, textvariable=self.var_avail, values=avail, width=30).pack(side="left")
        ttk.Button(row, text="添加", command=self._schema_add).pack(side="left", padx=4)
        ttk.Button(row, text="删除选中", command=self._schema_remove).pack(side="left", padx=4)
        ttk.Button(row, text="保存方案列表", command=self._schema_save).pack(side="left", padx=4)
        self.var_gloss = tk.BooleanVar()
        ttk.Checkbutton(page, text="候选译文默认开启（chinese_english）", variable=self.var_gloss).pack(anchor="w", pady=6)
        ttk.Button(page, text="保存译文开关", command=self._save_gloss).pack(anchor="w")
        self._load_schema_page()

        ttk.Separator(page).pack(fill="x", pady=10)
        ttk.Label(page, text="自定义短语").pack(anchor="w")
        cols = ("text", "code", "weight")
        self.phrase_tree = ttk.Treeview(page, columns=cols, show="headings", height=5)
        for col, title, width in (("text", "文本", 220), ("code", "编码", 220), ("weight", "权重", 80)):
            self.phrase_tree.heading(col, text=title)
            self.phrase_tree.column(col, width=width, minwidth=60, stretch=(col != "weight"))
        self.phrase_tree.pack(fill="x", pady=4)
        self.phrase_tree.bind("<<TreeviewSelect>>", self._phrase_selected)
        form = ttk.Frame(page)
        form.pack(anchor="w")
        self.var_p_text, self.var_p_code, self.var_p_weight = tk.StringVar(), tk.StringVar(), tk.StringVar(value="99")
        for label, var, width in (("文本", self.var_p_text, 16), ("编码", self.var_p_code, 14), ("权重", self.var_p_weight, 5)):
            ttk.Label(form, text=label).pack(side="left", padx=(0, 4))
            ttk.Entry(form, textvariable=var, width=width).pack(side="left", padx=(0, 8))
        ttk.Button(form, text="新增/更新", command=self._phrase_upsert).pack(side="left", padx=(0, 6))
        ttk.Button(form, text="删除选中", command=self._phrase_delete).pack(side="left", padx=(0, 6))
        ttk.Button(form, text="保存短语", command=self._phrase_save).pack(side="left")
        self._load_phrases()

    def _load_schema_page(self) -> None:
        path = ROOT / "shared" / "default.custom.yaml"
        schemas = parse_schema_list(path.read_text(encoding="utf-8")) if path.is_file() else ["rime_frost"]
        self.schema_list.delete(0, "end")
        for s in schemas:
            self.schema_list.insert("end", s)
        frost = ROOT / "shared" / "rime_frost.custom.yaml"
        self.var_gloss.set(chinese_english_enabled(frost.read_text(encoding="utf-8")) if frost.is_file() else False)

    def _schema_add(self) -> None:
        name = self.var_avail.get().strip()
        if name and name not in self.schema_list.get(0, "end"):
            self.schema_list.insert("end", name)

    def _schema_remove(self) -> None:
        for idx in reversed(self.schema_list.curselection()):
            self.schema_list.delete(idx)

    def _schema_save(self) -> None:
        schemas = list(self.schema_list.get(0, "end"))
        if not schemas:
            messagebox.showerror("错误", "至少保留一个方案。")
            return
        text = format_schema_list(schemas)
        (ROOT / "shared" / "default.custom.yaml").write_text(text, encoding="utf-8", newline="\n")
        self.log("方案列表已保存。\n")

    def _save_gloss(self) -> None:
        path = ROOT / "shared" / "rime_frost.custom.yaml"
        text = set_chinese_english(path.read_text(encoding="utf-8"), self.var_gloss.get())
        path.write_text(text, encoding="utf-8", newline="\n")
        self.log("候选译文开关已保存。\n")

    def _load_phrases(self) -> None:
        for item in self.phrase_tree.get_children():
            self.phrase_tree.delete(item)
        path = ROOT / "shared" / "custom_phrase.txt"
        try:
            rows = parse_phrases(path.read_text(encoding="utf-8")) if path.is_file() else []
        except ValueError as e:
            messagebox.showerror("短语解析错误", str(e))
            return
        for r in rows:
            self.phrase_tree.insert("", "end", values=(r["text"], r["code"], r["weight"]))

    def _phrase_rows(self) -> list[dict]:
        return [{"text": v[0], "code": v[1], "weight": v[2]} for v in
                (self.phrase_tree.item(i, "values") for i in self.phrase_tree.get_children())]

    def _phrase_selected(self, _event=None) -> None:
        sel = self.phrase_tree.selection()
        if sel:
            v = self.phrase_tree.item(sel[0], "values")
            self.var_p_text.set(v[0]); self.var_p_code.set(v[1]); self.var_p_weight.set(v[2])

    def _phrase_upsert(self) -> None:
        row = {"text": self.var_p_text.get().strip(), "code": self.var_p_code.get().strip(), "weight": self.var_p_weight.get().strip()}
        try:
            validate_phrase(row)
        except ValueError as e:
            messagebox.showerror("输入错误", str(e)); return
        sel = self.phrase_tree.selection()
        if sel:
            self.phrase_tree.item(sel[0], values=(row["text"], row["code"], row["weight"]))
        else:
            self.phrase_tree.insert("", "end", values=(row["text"], row["code"], row["weight"]))

    def _phrase_delete(self) -> None:
        for item in self.phrase_tree.selection():
            self.phrase_tree.delete(item)

    def _phrase_save(self) -> None:
        rows = [{"text": v[0], "code": v[1], "weight": v[2]} for v in
                (self.phrase_tree.item(i, "values") for i in self.phrase_tree.get_children())]
        try:
            text = format_phrases(rows)
        except ValueError as e:
            messagebox.showerror("输入错误", str(e)); return
        (ROOT / "shared" / "custom_phrase.txt").write_text(text, encoding="utf-8", newline="\n")
        self.log("短语已保存到 shared/custom_phrase.txt。\n")

    # --- 场景 ---
    def _build_scene(self) -> None:
        page = self._new_page("scene")
        self.var_scene = tk.StringVar(value=read_scene_state(rime_dir() / "luna_scene.txt"))
        ttk.Label(page, text="当前场景（写入本机 luna_scene.txt，Lua 翻译器读取）").pack(anchor="w")
        for scene in SCENES:
            ttk.Radiobutton(page, text=scene, variable=self.var_scene, value=scene,
                            command=self._save_scene).pack(anchor="w")
        ttk.Label(page, text="场景词条（仓库 shared/scenes/，保存后部署生效）").pack(anchor="w", pady=(12, 4))
        self.var_scene_file = tk.StringVar(value="work")
        row = ttk.Frame(page); row.pack(anchor="w")
        ttk.Combobox(row, textvariable=self.var_scene_file, values=["chat", "work", "code"], width=16).pack(side="left")
        ttk.Button(row, text="加载词条", command=self._load_scene_entries).pack(side="left", padx=4)
        self.scene_tree = ttk.Treeview(page, columns=("text", "code", "weight"), show="headings", height=6)
        for col, title, width in (("text", "文本", 220), ("code", "编码", 220), ("weight", "权重", 80)):
            self.scene_tree.heading(col, text=title)
            self.scene_tree.column(col, width=width, minwidth=60, stretch=(col != "weight"))
        self.scene_tree.pack(fill="x", pady=4)
        form = ttk.Frame(page); form.pack(anchor="w")
        self.var_s_text, self.var_s_code, self.var_s_weight = tk.StringVar(), tk.StringVar(), tk.StringVar(value="99")
        for label, var, width in (("文本", self.var_s_text, 16), ("编码", self.var_s_code, 14), ("权重", self.var_s_weight, 5)):
            ttk.Label(form, text=label).pack(side="left", padx=(0, 4))
            ttk.Entry(form, textvariable=var, width=width).pack(side="left", padx=(0, 8))
        ttk.Button(form, text="新增", command=self._scene_add_entry).pack(side="left", padx=(0, 6))
        ttk.Button(form, text="保存场景词库", command=self._scene_save).pack(side="left")
        self._load_scene_entries()

    def _scene_path(self) -> Path:
        return ROOT / "shared" / "scenes" / f"scene_{self.var_scene_file.get()}.dict.yaml"

    def _save_scene(self) -> None:
        path = rime_dir() / "luna_scene.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.var_scene.get() + "\n", encoding="utf-8")
        self.log(f"场景已切换为 {self.var_scene.get()}。\n")

    def _load_scene_entries(self) -> None:
        for item in self.scene_tree.get_children():
            self.scene_tree.delete(item)
        path = self._scene_path()
        if path.is_file():
            for r in parse_scene_entries(path.read_text(encoding="utf-8")):
                self.scene_tree.insert("", "end", values=(r["text"], r["code"], r["weight"]))

    def _scene_add_entry(self) -> None:
        row = {"text": self.var_s_text.get().strip(), "code": self.var_s_code.get().strip(), "weight": self.var_s_weight.get().strip()}
        try:
            validate_phrase(row)
        except ValueError as e:
            messagebox.showerror("输入错误", str(e)); return
        self.scene_tree.insert("", "end", values=(row["text"], row["code"], row["weight"]))

    def _scene_save(self) -> None:
        path = self._scene_path()
        rows = [{"text": v[0], "code": v[1], "weight": v[2]} for v in
                (self.scene_tree.item(i, "values") for i in self.scene_tree.get_children())]
        try:
            text = format_scene_entries(path.read_text(encoding="utf-8"), rows)
        except (ValueError, FileNotFoundError) as e:
            messagebox.showerror("保存失败", str(e)); return
        path.write_text(text, encoding="utf-8", newline="\n")
        self.log(f"场景词库已保存：{path.name}\n")

    # --- 统计 ---
    def _build_stats(self) -> None:
        page = self._new_page("stats")
        row = ttk.Frame(page); row.pack(anchor="w")
        self.var_date = tk.StringVar()
        ttk.Label(row, text="日期（留空为全部）").pack(side="left")
        ttk.Entry(row, textvariable=self.var_date, width=14).pack(side="left", padx=4)
        ttk.Button(row, text="刷新汇总", command=self._refresh_stats).pack(side="left", padx=4)
        self.stats_label = tk.StringVar(value="")
        ttk.Label(page, textvariable=self.stats_label).pack(anchor="w", pady=6)
        cols = ("date", "pinyin", "voice", "phrase", "translation", "total", "sessions", "devices")
        titles = ("日期", "拼音", "语音", "短语", "翻译", "总计", "会话", "设备")
        self.stats_tree = ttk.Treeview(page, columns=cols, show="headings", height=12)
        widths = (108, 68, 68, 68, 68, 76, 68, 68)
        for col, title, width in zip(cols, titles, widths):
            self.stats_tree.heading(col, text=title)
            self.stats_tree.column(col, width=width, minwidth=50, anchor="w" if col == "date" else "center")
        self.stats_tree.pack(fill="both", expand=True)
        self._refresh_stats()

    def _refresh_stats(self) -> None:
        for item in self.stats_tree.get_children():
            self.stats_tree.delete(item)
        try:
            rows = stats_rows(ROOT, self.var_date.get().strip())
        except Exception as e:
            messagebox.showerror("统计错误", str(e))
            self.stats_label.set("")
            return
        for r in rows:
            self.stats_tree.insert("", "end", values=r)
        if rows:
            totals = [sum(r[i] for r in rows) for i in range(1, 6)]
            self.stats_label.set(f"合计：拼音 {totals[0]}，语音 {totals[1]}，短语 {totals[2]}，翻译 {totals[3]}，总计 {totals[4]}（{len(rows)} 天）")
        else:
            self.stats_label.set("暂无统计数据（devices/*/stats/*.jsonl 为空）。")

    # --- 同步 ---
    def _build_sync(self) -> None:
        page = self._new_page("sync")
        self.var_url = tk.StringVar(value=os.environ.get("LUNA_WEBDAV_URL", ""))
        self.var_user = tk.StringVar(value=os.environ.get("LUNA_WEBDAV_USER", ""))
        self.var_password = tk.StringVar(value=os.environ.get("LUNA_WEBDAV_PASSWORD", ""))
        self.var_device = tk.StringVar(value="win-home")
        self.var_dry = tk.BooleanVar(value=True)
        fields = [("WebDAV 地址", self.var_url, False), ("用户名", self.var_user, False),
                  ("密码（仅本次运行，不落盘）", self.var_password, True), ("设备 ID", self.var_device, False)]
        for i, (label, var, secret) in enumerate(fields):
            ttk.Label(page, text=label).grid(row=i, column=0, sticky="w", pady=4)
            ttk.Entry(page, textvariable=var, width=56, show="*" if secret else "").grid(row=i, column=1, sticky="w")
        ttk.Checkbutton(page, text="只演练（dry-run）", variable=self.var_dry).grid(row=4, column=1, sticky="w", pady=4)
        ttk.Button(page, text="执行同步", command=self._run_sync).grid(row=5, column=1, sticky="w", pady=8)
        ttk.Label(page, text="凭据取自上方输入或环境变量 LUNA_WEBDAV_*，只传给子进程，不写入文件。").grid(row=6, column=1, sticky="w")

    def _run_sync(self) -> None:
        url, user, password, device = (self.var_url.get().strip(), self.var_user.get().strip(),
                                       self.var_password.get(), self.var_device.get().strip() or "win-home")
        if not url or not user or not password:
            messagebox.showerror("缺少配置", "请填写 WebDAV 地址、用户名、密码，或设置环境变量。")
            return

        def fn():
            import contextlib
            import io
            from tools import sync as sync_mod
            os.environ["LUNA_WEBDAV_URL"], os.environ["LUNA_WEBDAV_USER"], os.environ["LUNA_WEBDAV_PASSWORD"] = url, user, password
            argv = ["--root", str(ROOT), "--platform", "windows", "--device-id", device,
                    "--remote-url", url, "--user", user]
            if self.var_dry.get():
                argv.append("--dry-run")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                try:
                    code = sync_mod.main(argv)
                except SystemExit as e:
                    code = e.code if isinstance(e.code, int) else 1
            return buf.getvalue() + f"退出码 {code}\n"

        self.run_bg("WebDAV 同步", fn)

    # --- 语音 ---
    def _build_voice(self) -> None:
        page = self._new_page("voice")
        self.var_model = tk.StringVar(value=str(ROOT / "models" / "sensevoice"))
        self.var_provider = tk.StringVar(value="sensevoice")
        self.var_lang = tk.StringVar(value="zh")
        self.var_wav = tk.StringVar()
        fields = [("模型目录", self.var_model), ("WAV 文件（16kHz 单声道）", self.var_wav)]
        for i, (label, var) in enumerate(fields):
            ttk.Label(page, text=label).grid(row=i, column=0, sticky="w", pady=4)
            ttk.Entry(page, textvariable=var, width=60).grid(row=i, column=1, sticky="w")
        ttk.Button(page, text="选择 WAV", command=self._pick_wav).grid(row=1, column=2, padx=4)
        ttk.Label(page, text="Provider").grid(row=2, column=0, sticky="w")
        ttk.Combobox(page, textvariable=self.var_provider, values=["sensevoice", "paraformer"], width=18).grid(row=2, column=1, sticky="w")
        ttk.Label(page, text="语言").grid(row=3, column=0, sticky="w")
        ttk.Combobox(page, textvariable=self.var_lang, values=["zh", "yue", "en", "zh_en"], width=18).grid(row=3, column=1, sticky="w")
        ttk.Button(page, text="识别所选 WAV", command=self._run_voice).grid(row=4, column=1, sticky="w", pady=10)
        ttk.Label(page, text="当前为文件识别验证页；Windows 常驻录音服务后续接入。").grid(row=5, column=1, sticky="w")

    def _pick_wav(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("WAV 音频", "*.wav"), ("全部文件", "*.*")])
        if path:
            self.var_wav.set(path)

    def _run_voice(self) -> None:
        wav, model_dir = self.var_wav.get().strip(), self.var_model.get().strip()
        if not wav or not model_dir:
            messagebox.showerror("缺少输入", "请选择 WAV 文件并填写模型目录。")
            return

        def fn():
            from tools.voice.cli import transcribe_file
            result = transcribe_file(Path(wav), Path(model_dir), self.var_provider.get(),
                                     self.var_lang.get(), None)
            return f"识别结果：{result.text}\n来源：{result.source}\n"

        self.run_bg("语音识别", fn)

    # --- 日志 ---
    def _build_log_tab(self) -> None:
        page = self._new_page("log")
        self.log_text = scrolledtext.ScrolledText(
            page, wrap="word", bg="#F7FAFA", fg=TEXT, relief="flat", borderwidth=0,
            highlightthickness=1, highlightbackground=LINE, highlightcolor=ACCENT,
            font=("Consolas", 9), insertbackground=ACCENT, padx=12, pady=10,
        )
        self.log_text.pack(fill="both", expand=True)


def main() -> int:
    # 启动时若在 tools/ 下以模块方式运行也可直接打开窗口；无显示环境时导入测试不受影响。
    root = tk.Tk()
    LunaUI(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
