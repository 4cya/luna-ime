#!/usr/bin/env python3
"""luna-ime WebDAV 双向同步（仅标准库）。

同步范围：shared/、本平台目录（windows/ 或 android/）、
devices/<设备ID>/stats/*.jsonl、devices/<设备ID>/userdb-export.txt。
凭据只从环境变量读取，不写入文件。冲突时保留 .bak 与 .remote 副本，不静默覆盖。
"""
import argparse
import base64
import hashlib
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REMOTE_PREFIX = "luna-ime"
STATE_NAME = ".sync-state.json"
TIMEOUT = 30


class SyncError(RuntimeError):
    pass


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


def save_state(root: Path, state: dict) -> None:
    (Path(root) / STATE_NAME).write_text(
        json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8"
    )


def plan_actions(manifest: list, state: dict, remote_etags: dict) -> list:
    """纯逻辑计划：remote_etags 为 {rel: etag 或 None}。

    返回 [{rel, action: upload|download|skip|conflict, ...}]。
    action=conflict 时调用方写 .bak/.remote 副本，不覆盖任何一方。
    """
    actions = []
    for item in manifest:
        rel = item["rel"]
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

    def upload(self, rel: str, data: bytes, etag):
        self.ensure_dirs(rel)
        headers = {"If-Match": etag} if etag else {"If-None-Match": "*"}
        status, headers_resp, body = self._request("PUT", rel, data=data, headers=headers)
        if status == 412:
            raise SyncError(f"上传 {rel} 时远端已变化（ETag 冲突）")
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
    remote_etags = {it["rel"]: client.get_etag(it["rel"]) for it in manifest} if client else {}
    actions = plan_actions(manifest, state, remote_etags)
    ts = time.strftime("%Y%m%d%H%M%S")
    conflicts = 0
    for a in actions:
        rel, item = a["rel"], a["item"]
        print(f"{a['action']:8s} {rel}")
        if dry_run or a["action"] == "skip":
            continue
        if a["action"] == "upload":
            data = item["path"].read_bytes()
            etag = client.upload(rel, data, a["remote_etag"])
            state[rel] = {"sha": item["sha"], "etag": etag}
        elif a["action"] == "download":
            body, etag = client.download(rel)
            if body is None:
                continue
            is_stats = "/stats/" in rel and rel.endswith(".jsonl")
            if is_stats and item["path"].exists():
                body = merge_stats(item["path"], body)
                etag = client.upload(rel, body, a["remote_etag"])
                item["path"].write_bytes(body)
                state[rel] = {"sha": sha256_bytes(body), "etag": etag}
                continue
            item["path"].parent.mkdir(parents=True, exist_ok=True)
            item["path"].write_bytes(body)
            state[rel] = {"sha": sha256_bytes(body), "etag": etag}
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
