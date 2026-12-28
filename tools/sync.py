#!/usr/bin/env python3
"""luna-ime WebDAV 双向同步（仅标准库）。

同步范围：shared/、本平台目录（windows/ 或 android/）、本设备
devices/<设备ID>/ 下文件；其他设备仅拉取 devices/<其他设备ID>/stats/*.jsonl。
凭据只从环境变量读取，不写入文件。冲突时保留 .bak 与 .remote 副本，不静默覆盖。
"""
import argparse
import base64
import hashlib
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REMOTE_PREFIX = "luna-ime"
STATE_NAME = ".sync-state.json"
TIMEOUT = 30


class SyncError(RuntimeError):
    pass


class PreconditionFailed(SyncError):
    """远端 ETag 已变化（HTTP 412），应按冲突保留副本后继续其余文件。"""


def is_conflict_error(exc: Exception) -> bool:
    return isinstance(exc, PreconditionFailed) or "412" in str(exc)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_manifest(root: Path, platform: str, device_id: str) -> list:
    """返回待同步文件清单：{rel（posix 远端相对路径）, path, sha, size}。"""
    root = Path(root)
    dirs = [root / "shared", root / platform, root / "devices" / device_id]
    out = []
    for base in dirs:
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*")):
            if not p.is_file():
                continue
            if ".bak." in p.name or ".remote." in p.name or p.name == STATE_NAME:
                continue
            if p.suffix == ".bak":
                continue
            rel = p.relative_to(root).as_posix()
            out.append({"rel": rel, "path": p, "sha": sha256_file(p), "size": p.stat().st_size})
    return out


def load_state(root: Path) -> dict:
    f = Path(root) / STATE_NAME
    if not f.exists():
        return {}
    return json.loads(f.read_text(encoding="utf-8"))


def parse_propfind_entries(xml_text: str, base: str) -> tuple:
    """解析 multistatus，返回 (文件 rel 列表, 目录 rel 列表)。

    base 为远端同步根 URL（如 https://dav.example.com/dav/luna-ime）；
    href 可能为绝对 URL 或路径，只保留同步根路径前缀下的条目。
    """
    hrefs = re.findall(r"<d:href>(.*?)</d:href>", xml_text, re.S)
    base_path = urllib.parse.urlparse(base).path.rstrip("/")
    prefix_p = urllib.parse.quote(base_path, safe="/") + "/"
    bdec = urllib.parse.unquote(base_path) + "/"
    files, dirs = set(), set()
    for raw in hrefs:
        href = raw.strip()
        rel = None
        if href.startswith(prefix_p):
            rel = urllib.parse.unquote(href[len(prefix_p):])
        else:
            dec = urllib.parse.unquote(urllib.parse.urlparse(href).path or href)
            if dec.startswith(bdec):
                rel = dec[len(bdec):]
        if not rel:
            continue
        if rel.endswith("/"):
            if rel.rstrip("/"):
                dirs.add(rel.rstrip("/"))
        else:
            files.add(rel)
    return sorted(files), sorted(dirs)


def parse_propfind(xml_text: str, base: str) -> list:
    """解析 multistatus XML，返回本同步根下的文件 rel 路径（排序）。"""
    return parse_propfind_entries(xml_text, base)[0]


def is_stats_rel(rel: str) -> bool:
    return "/stats/" in rel and rel.endswith(".jsonl")


def is_other_device_stats(rel: str, device_id: str) -> bool:
    parts = rel.split("/")
    return (
        len(parts) >= 4
        and parts[0] == "devices"
        and parts[2] == "stats"
        and parts[1] != device_id
        and rel.endswith(".jsonl")
    )


def merge_remote_manifest(local_manifest: list, remote_rels: list, root: Path) -> list:
    """把远端专有文件并入清单（本地不存在时 path 指向将创建的位置，sha 为 None）。"""
    known = {it["rel"] for it in local_manifest}
    merged = list(local_manifest)
    for rel in remote_rels:
        if rel not in known:
            merged.append(
                {"rel": rel, "path": Path(root) / rel, "sha": None, "size": 0, "remote_only": True}
            )
    return merged


def save_state(root: Path, state: dict) -> None:
    (Path(root) / STATE_NAME).write_text(
        json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8"
    )


def plan_actions(manifest: list, state: dict, remote_etags: dict, device_id: str = "") -> list:
    """纯逻辑计划：remote_etags 为 {rel: etag 或 None}。

    返回 [{rel, action: upload|download|skip|conflict, ...}]。
    action=conflict 时调用方写 .bak/.remote 副本，不覆盖任何一方。
    统计文件在本设备与远端均变化时不判定为冲突，由调用方按 event_id 合并。
    """
    actions = []
    for item in manifest:
        rel = item["rel"]
        if item.get("remote_only"):
            actions.append({"rel": rel, "action": "download", "item": item, "remote_etag": remote_etags.get(rel)})
            continue
        st = state.get(rel, {})
        st_etag, st_sha = st.get("etag"), st.get("sha")
        r_etag = remote_etags.get(rel)
        local_changed = st_sha is None or st_sha != item["sha"]
        remote_changed = r_etag is not None and r_etag != st_etag
        if r_etag is None:
            action = "upload" if local_changed else "skip"
        elif not remote_changed:
            action = "upload" if local_changed else "skip"
        elif not local_changed:
            action = "download"
        elif is_stats_rel(rel):
            action = "merge"
        else:
            action = "conflict"
        actions.append({"rel": rel, "action": action, "item": item, "remote_etag": r_etag})
    return actions


def merge_stats(local_path: Path, remote_bytes: bytes) -> bytes:
    """合并两份 JSONL，按 event_id 去重，按 ts 排序后返回。"""
    seen = {}
    for raw in Path(local_path).read_bytes().splitlines() + remote_bytes.splitlines():
        raw = raw.strip()
        if not raw:
            continue
        ev = json.loads(raw.decode("utf-8"))
        seen[ev["event_id"]] = ev
    lines = [json.dumps(seen[k], ensure_ascii=False, sort_keys=True) for k in sorted(seen, key=lambda e: seen[e].get("ts", 0))]
    return ("\n".join(lines) + "\n").encode("utf-8") if lines else b""


class WebDAVClient:
    def __init__(self, base_url: str, user: str, password: str):
        self.base = base_url.rstrip("/") + "/" + REMOTE_PREFIX
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        self.auth = {"Authorization": f"Basic {token}"}

    def _url(self, rel: str) -> str:
        return self.base + "/" + rel

    def _request(self, method: str, rel: str, data: bytes = None, headers: dict = None):
        h = dict(self.auth)
        if headers:
            h.update(headers)
        req = urllib.request.Request(self._url(rel), data=data, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def mkcol(self, rel: str) -> None:
        status, _, _ = self._request("MKCOL", rel)
        if status not in (201, 405, 301):
            raise SyncError(f"MKCOL {rel} 失败，HTTP {status}")

    def ensure_dirs(self, rel: str) -> None:
        # 先确保同步根目录（luna-ime）存在，否则子目录 MKCOL 会返回 409。
        self.mkcol("")
        parts = Path(rel).parent.parts
        cur = ""
        for part in parts:
            cur = f"{cur}/{part}" if cur else part
            self.mkcol(cur)

    def get_etag(self, rel: str):
        status, headers, _ = self._request("HEAD", rel)
        if status == 404:
            return None
        if status == 200:
            return headers.get("ETag")
        status, headers, _ = self._request("GET", rel)
        if status == 404:
            return None
        if status == 200:
            return headers.get("ETag")
        raise SyncError(f"读取远端 ETag 失败 {rel}，HTTP {status}")

    def download(self, rel: str):
        status, headers, body = self._request("GET", rel)
        if status == 404:
            return None, None
        if status != 200:
            raise SyncError(f"下载 {rel} 失败，HTTP {status}")
        return body, headers.get("ETag")

    def list_remote(self, rel: str = ""):
        """PROPFIND Depth:1 列出同步根下文件，返回 rel 列表；根不存在时返回空。"""
        body = (
            '<?xml version="1.0" encoding="utf-8" ?>'
            '<d:propfind xmlns:d="DAV:">'
            "<d:prop><d:getetag/><d:resourcetype/></d:prop>"
            "</d:propfind>"
        ).encode()
        status, _, data = self._request("PROPFIND", rel or ".", data=body, headers={"Depth": "1"})
        if status == 404:
            return [], []
        if status != 207:
            raise SyncError(f"远端发现失败 PROPFIND {rel or '.'}，HTTP {status}")
        return parse_propfind_entries(data.decode("utf-8", "replace"), self.base)

    def upload(self, rel: str, data: bytes, etag):
        self.ensure_dirs(rel)
        headers = {"If-Match": etag} if etag else {"If-None-Match": "*"}
        status, headers_resp, body = self._request("PUT", rel, data=data, headers=headers)
        if status == 412:
            raise PreconditionFailed(f"上传 {rel} 时远端已变化（ETag 冲突）")
        if status not in (200, 201, 204):
            raise SyncError(f"上传 {rel} 失败，HTTP {status} {body[:200]!r}")
        return headers_resp.get("ETag")


def backup_conflict(local_path: Path, remote_bytes: bytes, ts: str) -> tuple:
    bak = local_path.with_suffix(local_path.suffix + f".bak.{ts}")
    rem = local_path.with_suffix(local_path.suffix + f".remote.{ts}")
    bak.write_bytes(local_path.read_bytes())
    rem.write_bytes(remote_bytes)
    return bak, rem


def run(root: Path, platform: str, device_id: str, client, dry_run: bool) -> int:
    manifest = build_manifest(root, platform, device_id)
    state = load_state(root)
    if client:
        roots = ("shared", platform, "devices")
        prefixes = tuple(r + "/" for r in roots)
        remote_rels = []
        queue, seen_dirs = [""], set()
        while queue:
            cur = queue.pop(0)
            if cur in seen_dirs:
                continue
            seen_dirs.add(cur)
            files, subdirs = client.list_remote(cur)
            for r in files:
                if r.startswith(prefixes):
                    if r.startswith("devices/") and not (
                        r.startswith(f"devices/{device_id}/") or is_other_device_stats(r, device_id)
                    ):
                        continue
                    remote_rels.append(r)
            for d in subdirs:
                in_scope = any(d == r or d.startswith(r + "/") or r.startswith(d + "/") for r in roots)
                if in_scope and d not in seen_dirs and d not in queue:
                    queue.append(d)
        manifest = merge_remote_manifest(manifest, sorted(set(remote_rels)), root)
    remote_etags = {it["rel"]: client.get_etag(it["rel"]) for it in manifest} if client else {}
    actions = plan_actions(manifest, state, remote_etags, device_id)
    ts = time.strftime("%Y%m%d%H%M%S")
    conflicts = 0
    for a in actions:
        rel, item = a["rel"], a["item"]
        print(f"{a['action']:8s} {rel}")
        if dry_run or a["action"] == "skip":
            continue
        if a["action"] == "upload":
            try:
                data = item["path"].read_bytes()
                etag = client.upload(rel, data, a["remote_etag"])
            except SyncError as e:
                if not is_conflict_error(e):
                    raise
                conflicts += 1
                body, _ = client.download(rel)
                if body is not None and item["path"].exists():
                    bak, rem = backup_conflict(item["path"], body, ts)
                    print(f"  上传冲突（412）已保留副本：{bak.name}、{rem.name}，请人工合并后重新同步")
                continue
            state[rel] = {"sha": item["sha"], "etag": etag}
        elif a["action"] == "download":
            body, etag = client.download(rel)
            if body is None:
                continue
            if is_other_device_stats(rel, device_id):
                item["path"].parent.mkdir(parents=True, exist_ok=True)
                item["path"].write_bytes(body)
                state[rel] = {"sha": sha256_bytes(body), "etag": etag}
                continue
            item["path"].parent.mkdir(parents=True, exist_ok=True)
            item["path"].write_bytes(body)
            state[rel] = {"sha": sha256_bytes(body), "etag": etag}
        elif a["action"] == "merge":
            body, _ = client.download(rel)
            if body is None:
                continue
            merged = merge_stats(item["path"], body)
            try:
                if merged != body:
                    etag = client.upload(rel, merged, a["remote_etag"])
                else:
                    etag = a["remote_etag"]
            except SyncError as e:
                if not is_conflict_error(e):
                    raise
                conflicts += 1
                if item["path"].exists():
                    bak, rem = backup_conflict(item["path"], body, ts)
                    print(f"  合并上传冲突（412）已保留副本：{bak.name}、{rem.name}，请人工合并后重新同步")
                continue
            item["path"].write_bytes(merged)
            state[rel] = {"sha": sha256_bytes(merged), "etag": etag}
        elif a["action"] == "conflict":
            conflicts += 1
            body, _ = client.download(rel)
            if body is not None:
                bak, rem = backup_conflict(item["path"], body, ts)
                print(f"  冲突已保留副本：{bak.name}、{rem.name}，请人工合并后重新同步")
    present = {it["rel"] for it in manifest}
    state = {k: v for k, v in state.items() if k in present or k.startswith("devices/")}
    if not dry_run:
        save_state(root, state)
    return 3 if conflicts else 0


def default_device_id() -> str:
    return socket.gethostname().lower().replace(" ", "-") or "device"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="luna-ime WebDAV 同步")
    ap.add_argument("--root", default=".", help="项目根目录")
    ap.add_argument("--platform", choices=["windows", "android"], required=True)
    ap.add_argument("--device-id", default=None)
    ap.add_argument("--remote-url", default=os.environ.get("LUNA_WEBDAV_URL", ""), help="WebDAV 根地址")
    ap.add_argument("--user", default=os.environ.get("LUNA_WEBDAV_USER", ""))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    password = os.environ.get("LUNA_WEBDAV_PASSWORD", "")
    if not args.remote_url or not args.user or not password:
        print("错误：缺少 WebDAV 配置。请设置环境变量 LUNA_WEBDAV_URL、LUNA_WEBDAV_USER、LUNA_WEBDAV_PASSWORD。", file=sys.stderr)
        return 2
    root = Path(args.root)
    device_id = args.device_id or default_device_id()
    client = WebDAVClient(args.remote_url, args.user, password)
    try:
        return run(root, args.platform, device_id, client, args.dry_run)
    except SyncError as e:
        print(f"错误：{e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
