#!/usr/bin/env bash
# 把 shared/ 推送到 Android Trime 用户目录。android/ 下的片段需手工合并进 trime.yaml。
# Trime 向导选外部存储同步模式时目录为 /sdcard/Documents/rime（MuMu 12 实测）；
# 选旧模式时为 /sdcard/rime，此时需把 REMOTE 改回 /sdcard/rime。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REMOTE="/sdcard/Documents/rime"
adb get-state >/dev/null
adb shell mkdir -p "$REMOTE/scenes" "$REMOTE/lua"
adb push "$ROOT/shared/custom_phrase.txt" "$REMOTE/custom_phrase.txt"
adb push "$ROOT/shared/default.custom.yaml" "$REMOTE/default.custom.yaml"
adb push "$ROOT/shared/rime_frost.custom.yaml" "$REMOTE/rime_frost.custom.yaml"
adb push "$ROOT/shared/lua/luna_scene.lua" "$REMOTE/lua/luna_scene.lua"
for f in "$ROOT"/shared/scenes/*.dict.yaml; do
  adb push "$f" "$REMOTE/scenes/$(basename "$f")"
done
echo "已推送。若 installation.yaml 不存在，请在手机端按模板修改 installation_id 与 sync_dir 后重新部署。"
echo "android/trime_snippet.yaml 为片段，需合并进手机 trime.yaml 后重启 Trime 生效。"
