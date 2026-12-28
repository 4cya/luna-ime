#!/usr/bin/env python3
"""Windows 本地语音服务入口：离线识别 WAV 文件。

用法（仓库根目录）：
  python -m tools.voice.cli --wav sample.wav --model-dir models/sensevoice --lang zh
输出一行 JSON：{"text": "...", "source": "voice"}。
"""
import argparse
import json
import sys
import wave
from pathlib import Path

from .asr import RecognitionResult, VoiceError, default_registry

SAMPLE_RATE = 16000


def read_wav(path):
    with wave.open(str(path), "rb") as wf:
        if wf.getsampwidth() != 2:
            raise VoiceError(f"仅支持 16-bit PCM WAV，实际 sampwidth={wf.getsampwidth()}")
        if wf.getframerate() != SAMPLE_RATE:
            raise VoiceError(f"仅支持 {SAMPLE_RATE} Hz 采样率，实际 {wf.getframerate()} Hz")
        raw = wf.readframes(wf.getnframes())
        channels = wf.getnchannels()
    import array

    data = array.array("h")
    data.frombytes(raw)
    if channels > 1:
        data = data[::channels]
    return [v / 32768.0 for v in data]


def transcribe_file(wav_path, model_dir, provider_name="sensevoice", lang="zh", hotwords=None):
    registry = default_registry(model_dir)
    provider = registry.create(provider_name)
    finals = []
    provider.start(lang=lang, hotwords=hotwords or [], on_final=finals.append)
    provider.feed(read_wav(wav_path))
    result = provider.stop()
    if result is None:
        result = RecognitionResult("")
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description="Luna 本地语音转文字（离线 WAV）")
    ap.add_argument("--wav", required=True, help="输入 WAV 文件路径（16 kHz 单声道 16-bit）")
    ap.add_argument("--model-dir", required=True, help="sherpa-onnx 模型目录")
    ap.add_argument("--provider", default="sensevoice", choices=["sensevoice", "paraformer"])
    ap.add_argument("--lang", default="zh", help="zh / yue / en / zh_en")
    ap.add_argument("--hotword", action="append", default=[], help="热词，可重复")
    args = ap.parse_args(argv)
    try:
        result = transcribe_file(
            Path(args.wav), Path(args.model_dir), args.provider, args.lang, args.hotword or None
        )
    except VoiceError as e:
        print(f"错误：{e}", file=sys.stderr)
        return 2
    print(json.dumps({"text": result.text, "source": result.source}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
