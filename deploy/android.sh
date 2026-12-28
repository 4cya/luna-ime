#!/usr/bin/env bash
# 把 shared/ 推送到 Android /sdcard/rime。android/ 下的片段需手工合并进 trime.yaml。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REMOTE="/sdcard/rime"
adb get-state >/dev/null
adb shell mkdir -p "$REMOTE/scenes"
adb push "$ROOT/shared/custom_phrase.txt" "$REMOTE/custom_phrase.txt"
for f in "$ROOT"/shared/scenes/*.dict.yaml; do
  adb push "$f" "$REMOTE/scenes/$(basename "$f")"
done
echo "已推送。若 installation.yaml 不存在，请在手机端按模板修改 installation_id 与 sync_dir 后重新部署。"
echo "android/trime_snippet.yaml 为片段，需合并进手机 trime.yaml 后重启 Trime 生效。"
