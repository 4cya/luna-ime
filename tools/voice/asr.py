"""统一 ASR 接口与 Provider 实现（仅标准库；sherpa-onnx 为可选依赖）。

接口语义与 openspec voice-input 规格一致：start/feed/stop/cancel、
部分与最终回调（来源 voice）、语言与热词设置、注册表切换。
"""
from dataclasses import dataclass
from pathlib import Path

SOURCE_VOICE = "voice"
LANGUAGES = ("zh", "yue", "en", "zh_en")

MODEL_FILES = {
    "sensevoice": ["model.int8.onnx", "tokens.txt"],
    "paraformer": ["encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt"],
}

DOUBAO_ENV_ENABLED = "LUNA_DOUBAO_ENABLED"
DOUBAO_ENV_API_KEY = "LUNA_DOUBAO_API_KEY"
DOUBAO_ENV_APP_ID = "LUNA_DOUBAO_APP_ID"
DOUBAO_ENV_ACCESS_TOKEN = "LUNA_DOUBAO_ACCESS_TOKEN"


class VoiceError(RuntimeError):
    pass


@dataclass
class RecognitionResult:
    text: str
    source: str = SOURCE_VOICE


class ASRProvider:
    """识别状态机基类：子类只实现 _prepare 与 _transcribe。"""

    name = "base"
    supports_hotwords = False

    def __init__(self):
        self._language = "zh"
        self._hotwords = []
        self._running = False
        self._cancelled = False
        self._on_partial = None
        self._on_final = None
        self._samples = []
        self.skipped_hotwords = False
        self.network_attempts = 0

    @property
    def running(self):
        return self._running

    @property
    def language(self):
        return self._language

    @property
    def hotwords(self):
        return list(self._hotwords)

    def set_language(self, lang):
        if lang not in LANGUAGES:
            raise VoiceError(f"不支持的语言 {lang!r}，可用：{', '.join(LANGUAGES)}")
        self._language = lang

    def set_hotwords(self, words):
        self._hotwords = list(words or [])
        if self._hotwords and not self.supports_hotwords:
            self.skipped_hotwords = True

    def _prepare(self):
        return None

    def _transcribe(self, samples):
        return ""

    def _partial(self, samples):
        return None

    def start(self, lang=None, hotwords=None, on_partial=None, on_final=None):
        if lang is not None:
            self.set_language(lang)
        if hotwords is not None:
            self.set_hotwords(hotwords)
        self._prepare()
        self._samples = []
        self._cancelled = False
        self._on_partial = on_partial
        self._on_final = on_final
        self._running = True

    def feed(self, samples):
        if not self._running or self._cancelled:
            return
        chunk = [float(s) for s in samples]
        self._samples.extend(chunk)
        if self._on_partial is not None:
            text = self._partial(self._samples)
            if text:
                self._on_partial(RecognitionResult(text.strip()))

    def stop(self):
        if not self._running or self._cancelled:
            self._running = False
            return None
        self._running = False
        if not self._samples or not any(self._samples):
            result = RecognitionResult("")
        else:
            result = RecognitionResult((self._transcribe(list(self._samples)) or "").strip())
        if self._on_final is not None:
            self._on_final(result)
        return result

    def cancel(self):
        self._cancelled = True
        self._running = False
        self._samples = []


def _default_engine_factory(model_dir, model):
    if model_dir is None:
        raise VoiceError(
            "缺少本地模型目录：本地识别需要 sherpa_onnx 运行时与模型目录，"
            "请先安装 sherpa-onnx 并指定 SenseVoice/Paraformer 模型目录"
        )
    try:
        import sherpa_onnx
    except ImportError as e:
        raise VoiceError(
            "缺少本地运行时 sherpa_onnx，请先安装：pip install sherpa-onnx"
        ) from e
    base = Path(model_dir)
    if model == "sensevoice":
        recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
            model=str(base / "model.int8.onnx"),
            tokens=str(base / "tokens.txt"),
            num_threads=2,
            provider="cpu",
        )

        class _Engine:
            def decode(self, samples):
                stream = recognizer.create_stream()
                stream.accept_waveform(16000, list(samples))
                recognizer.decode_stream(stream)
                return stream.result.text

        return _Engine()
    if model == "paraformer":
        recognizer = sherpa_onnx.OnlineRecognizer.from_paraformer(
            encoder=str(base / "encoder.int8.onnx"),
            decoder=str(base / "decoder.int8.onnx"),
            joiner=str(base / "joiner.int8.onnx"),
            tokens=str(base / "tokens.txt"),
            num_threads=2,
            provider="cpu",
        )

        class _Engine:
            def decode(self, samples):
                stream = recognizer.create_stream()
                stream.accept_waveform(16000, list(samples))
                tail = [0.0] * 1600
                stream.accept_waveform(16000, tail)
                stream.input_finished()
                text = ""
                while recognizer.is_ready(stream):
                    recognizer.decode_stream(stream)
                    text = stream.result.text
                return text

        return _Engine()
    raise VoiceError(f"未知本地模型 {model!r}，可用：sensevoice、paraformer")


class LocalSherpaProvider(ASRProvider):
    """sherpa-onnx 本地 Provider。engine_factory 可注入假引擎供测试。"""

    def __init__(self, model_dir=None, model="sensevoice", engine_factory=None):
        super().__init__()
        if model not in MODEL_FILES:
            raise VoiceError(f"未知本地模型 {model!r}，可用：sensevoice、paraformer")
        self.name = f"local-{model}"
        self.model = model
        self.model_dir = Path(model_dir) if model_dir else None
        self.supports_hotwords = model == "paraformer"
        self._engine_factory = engine_factory
        self._engine = None

    def _prepare(self):
        if self.model_dir is not None:
            missing = [f for f in MODEL_FILES[self.model] if not (self.model_dir / f).is_file()]
            if missing:
                raise VoiceError(
                    f"本地模型文件缺失（目录 {self.model_dir}）：{', '.join(missing)}"
                )
        if self._engine_factory is not None:
            self._engine = self._engine_factory(self.model_dir, self.model)
            return
        self._engine = _default_engine_factory(self.model_dir, self.model)

    def _transcribe(self, samples):
        if self._engine is None or not hasattr(self._engine, "decode"):
            raise VoiceError("本地识别引擎不可用：未成功初始化 sherpa-onnx")
        return self._engine.decode(list(samples))


class DoubaoProvider(ASRProvider):
    """豆包云端骨架：默认关闭，未启用或凭据缺失时零网络连接。"""

    name = "doubao"
    supports_hotwords = True

    def __init__(self, enabled=None, env=None):
        super().__init__()
        import os

        self._env = dict(env) if env is not None else dict(os.environ)
        if enabled is None:
            enabled = self._env.get(DOUBAO_ENV_ENABLED, "").strip().lower() in ("1", "true", "yes")
        self._enabled = bool(enabled)

    @property
    def enabled(self):
        return self._enabled

    def _prepare(self):
        if not self._enabled:
            raise VoiceError(
                f"云端未启用：请显式设置环境变量 {DOUBAO_ENV_ENABLED}=1 后再使用豆包 ASR"
            )
        has_key = bool(self._env.get(DOUBAO_ENV_API_KEY, "").strip())
        has_legacy = bool(self._env.get(DOUBAO_ENV_APP_ID, "").strip()) and bool(
            self._env.get(DOUBAO_ENV_ACCESS_TOKEN, "").strip()
        )
        if not has_key and not has_legacy:
            raise VoiceError(
                "缺少豆包凭据环境变量：请设置 "
                f"{DOUBAO_ENV_API_KEY}（新版 API Key），或 {DOUBAO_ENV_APP_ID} 与 {DOUBAO_ENV_ACCESS_TOKEN}（旧版）"
            )
        raise VoiceError("豆包流式协议尚未实现：凭据检查已通过本应建连阶段，但未建立任何网络连接")

    def _transcribe(self, samples):
        raise VoiceError("豆包流式协议尚未实现")


class ProviderRegistry:
    def __init__(self):
        self._factories = {}
        self._current = None
        self._current_name = None

    def register(self, name, factory):
        self._factories[name] = factory

    def available(self):
        return sorted(self._factories)

    def create(self, name):
        if name not in self._factories:
            raise VoiceError(
                f"未知 Provider {name!r}，可用：{', '.join(self.available()) or '（空）'}"
            )
        return self._factories[name]()

    def switch(self, name):
        new = self.create(name)
        if self._current is not None:
            self._current.cancel()
        self._current = new
        self._current_name = name
        return new

    @property
    def current(self):
        return self._current

    @property
    def current_name(self):
        return self._current_name


def default_registry(model_dir=None):
    registry = ProviderRegistry()
    registry.register("sensevoice", lambda: LocalSherpaProvider(model_dir, "sensevoice"))
    registry.register("paraformer", lambda: LocalSherpaProvider(model_dir, "paraformer"))
    registry.register("doubao", lambda: DoubaoProvider())
    return registry
