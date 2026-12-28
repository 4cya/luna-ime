#!/usr/bin/env python3
"""语音接口测试：状态机、注册表、本地缺失报错、云端默认关闭、空音频。"""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("voice_asr", ROOT / "tools" / "voice" / "asr.py")
asr = importlib.util.module_from_spec(spec)
sys.modules["voice_asr"] = asr
spec.loader.exec_module(asr)


class FakeEngine:
    def decode(self, samples):
        return "你好世界"


def make_local(tmp, model="sensevoice"):
    for name in asr.MODEL_FILES[model]:
        (Path(tmp) / name).write_bytes(b"x")
    return asr.LocalSherpaProvider(tmp, model, engine_factory=lambda d, m: FakeEngine())


class StateMachineTest(unittest.TestCase):
    def test_full_recognition_once_with_voice_source(self):
        with tempfile.TemporaryDirectory() as td:
            provider = make_local(td)
            finals = []
            provider.start(lang="zh", on_final=finals.append)
            provider.feed([0.1, 0.2, 0.3])
            result = provider.stop()
            self.assertEqual(len(finals), 1)
            self.assertEqual(result.text, "你好世界")
            self.assertEqual(result.source, "voice")
            self.assertEqual(finals[0].source, "voice")

    def test_cancel_prevents_final(self):
        with tempfile.TemporaryDirectory() as td:
            provider = make_local(td)
            finals = []
            provider.start(on_final=finals.append)
            provider.feed([0.1])
            provider.cancel()
            self.assertIsNone(provider.stop())
            self.assertEqual(finals, [])

    def test_empty_audio_no_text(self):
        with tempfile.TemporaryDirectory() as td:
            provider = make_local(td)
            provider.start()
            result = provider.stop()
            self.assertIsNotNone(result)
            self.assertEqual(result.text, "")
        with tempfile.TemporaryDirectory() as td:
            provider = make_local(td)
            provider.start()
            provider.feed([0.0, 0.0])
            self.assertEqual(provider.stop().text, "")

    def test_sensevoice_hotwords_skipped_not_error(self):
        with tempfile.TemporaryDirectory() as td:
            provider = make_local(td, "sensevoice")
            provider.start(hotwords=["测试热词"])
            provider.feed([0.1])
            self.assertEqual(provider.stop().text, "你好世界")
            self.assertTrue(provider.skipped_hotwords)


class RegistryTest(unittest.TestCase):
    def test_unknown_name_lists_available(self):
        with tempfile.TemporaryDirectory() as td:
            registry = asr.default_registry(td)
            with self.assertRaises(asr.VoiceError) as cm:
                registry.create("不存在")
            msg = str(cm.exception)
            self.assertIn("sensevoice", msg)
            self.assertIn("doubao", msg)

    def test_switch_cancels_previous(self):
        with tempfile.TemporaryDirectory() as td:
            registry = asr.ProviderRegistry()
            registry.register("a", lambda: make_local(td))
            registry.register("b", lambda: asr.DoubaoProvider(env={}))
            first = registry.switch("a")
            first.start()
            second = registry.switch("b")
            self.assertFalse(first.running)
            self.assertIs(registry.current, second)
            self.assertEqual(registry.current_name, "b")


class LocalMissingTest(unittest.TestCase):
    def test_missing_model_files_errors(self):
        with tempfile.TemporaryDirectory() as td:
            provider = asr.LocalSherpaProvider(td, "sensevoice", engine_factory=lambda d, m: FakeEngine())
            with self.assertRaises(asr.VoiceError) as cm:
                provider.start()
            self.assertIn("缺失", str(cm.exception))

    def test_missing_runtime_errors(self):
        provider = asr.LocalSherpaProvider(None, "sensevoice")
        with self.assertRaises(asr.VoiceError) as cm:
            provider.start()
        self.assertIn("sherpa_onnx", str(cm.exception))


class DoubaoTest(unittest.TestCase):
    def test_disabled_by_default_zero_network(self):
        provider = asr.DoubaoProvider(env={})
        with self.assertRaises(asr.VoiceError) as cm:
            provider.start()
        self.assertIn("未启用", str(cm.exception))
        self.assertEqual(provider.network_attempts, 0)

    def test_enabled_missing_credentials(self):
        provider = asr.DoubaoProvider(env={"LUNA_DOUBAO_ENABLED": "1"})
        with self.assertRaises(asr.VoiceError) as cm:
            provider.start()
        self.assertIn("LUNA_DOUBAO_API_KEY", str(cm.exception))
        self.assertEqual(provider.network_attempts, 0)

    def test_enabled_with_credentials_but_protocol_pending(self):
        provider = asr.DoubaoProvider(
            env={"LUNA_DOUBAO_ENABLED": "1", "LUNA_DOUBAO_API_KEY": "test-key"}
        )
        with self.assertRaises(asr.VoiceError) as cm:
            provider.start()
        self.assertIn("尚未实现", str(cm.exception))
        self.assertEqual(provider.network_attempts, 0)


class RealSenseVoiceTest(unittest.TestCase):
    """可选真模型验收：模型或运行时缺失时跳过，不计失败。"""

    def test_real_zh_wav(self):
        model_dir = ROOT / "models" / "sensevoice"
        wav_path = model_dir / "test_wavs" / "zh.wav"
        if not wav_path.is_file() or not (model_dir / "model.int8.onnx").is_file():
            self.skipTest("缺少 SenseVoice 模型或测试音频（models/sensevoice/test_wavs/zh.wav）")
        try:
            import sherpa_onnx  # noqa: F401
        except ImportError:
            self.skipTest("未安装 sherpa_onnx 运行时")

        import array
        import wave

        with wave.open(str(wav_path), "rb") as wf:
            self.assertEqual(wf.getframerate(), 16000)
            self.assertEqual(wf.getsampwidth(), 2)
            raw = wf.readframes(wf.getnframes())
            channels = wf.getnchannels()
        data = array.array("h")
        data.frombytes(raw)
        if channels > 1:
            data = data[::channels]
        samples = [v / 32768.0 for v in data]

        provider = asr.LocalSherpaProvider(model_dir, "sensevoice")
        finals = []
        provider.start(lang="zh", on_final=finals.append)
        provider.feed(samples)
        result = provider.stop()
        self.assertIsNotNone(result)
        self.assertEqual(result.text, "开饭时间早上九点至下午五点")
        self.assertEqual(result.source, "voice")
        self.assertEqual(len(finals), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
