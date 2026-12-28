"""Luna 统一 ASR 接口（第二阶段）。前端只依赖本包，不直接调用具体识别库。"""
from .asr import (
    ASRProvider,
    DoubaoProvider,
    LocalSherpaProvider,
    ProviderRegistry,
    RecognitionResult,
    VoiceError,
    default_registry,
)

__all__ = [
    "ASRProvider",
    "DoubaoProvider",
    "LocalSherpaProvider",
    "ProviderRegistry",
    "RecognitionResult",
    "VoiceError",
    "default_registry",
]
