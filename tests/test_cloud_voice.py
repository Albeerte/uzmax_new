"""API voice profile: configuration isolation and real provider contracts."""
import asyncio
import importlib.util
import io
import os
from pathlib import Path
import queue
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "uzmax_server"))


class CloudLaunchTests(unittest.TestCase):
    def launcher(self):
        spec = importlib.util.spec_from_file_location("cloud_launch", ROOT / "deploy/cloud/run.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_cloud_launch_overrides_saved_offline_mode_without_changing_env_file(self):
        module = self.launcher()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            settings = root / "uzmax_server/.env"
            settings.parent.mkdir()
            saved = "UZMAX_OFFLINE=1\nUZMAX_VOICE_BACKEND=fotima\nSTT_PROVIDER=whisper\nDEEPSEEK_API_KEY=test-deepseek\nYANDEX_API_KEY=test-yandex\n"
            settings.write_text(saved)
            with patch.dict(os.environ, {"UZMAX_OFFLINE": "1", "ROBOT_BRAIN_URL": "http://old-brain"}):
                env = module.build_environment(root)
            self.assertEqual(env["UZMAX_OFFLINE"], "0")
            self.assertEqual(env["UZMAX_VOICE_BACKEND"], "cloud")
            self.assertEqual(env["STT_PROVIDER"], "yandex_stream")
            self.assertEqual(env["UZMAX_CLOUD_PROVIDER"], "yandex-deepseek")
            self.assertEqual(env["UZMAX_PORT"], "1324")
            self.assertEqual(env["ROBOT_BRAIN_URL"], "")
            self.assertEqual(settings.read_text(), saved)
            self.assertEqual(module.missing_keys(env), [])

    def test_missing_key_check_does_not_echo_secrets(self):
        module = self.launcher()
        self.assertEqual(module.missing_keys({"DEEPSEEK_API_KEY": "YOUR_KEY", "YANDEX_API_KEY": ""}),
                         ["YANDEX_API_KEY", "DEEPSEEK_API_KEY"])

    def test_cloud_launch_preserves_explicit_uzvoice_stt(self):
        module=self.launcher()
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); path=root/'uzmax_server/.env'; path.parent.mkdir()
            path.write_text('STT_PROVIDER=uzvoice\nUZVOICE_API_KEY=test-uzvoice\n')
            env=module.build_environment(root)
            self.assertEqual(env['STT_PROVIDER'],'uzvoice')
            self.assertEqual(env['UZVOICE_API_KEY'],'test-uzvoice')
        self.assertEqual(module.missing_keys({'YANDEX_API_KEY':'test-yandex','DEEPSEEK_API_KEY':'test-deepseek','STT_PROVIDER':'uzvoice'}),['UZVOICE_API_KEY'])

    def test_private_configuration_preserves_other_settings(self):
        spec = importlib.util.spec_from_file_location("cloud_configure", ROOT / "deploy/cloud/configure.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        from dotenv import dotenv_values
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            settings = root / "uzmax_server/.env"
            settings.parent.mkdir()
            settings.write_text("FACE_MIN_SAMPLES=4\nDEEPSEEK_API_KEY=old-key\n")
            output = io.StringIO()
            with patch.object(module, "ROOT", root), patch.object(module.getpass, "getpass", side_effect=["new-yandex-key", "new-deepseek-key"]), \
                    patch("builtins.input", return_value="folder"), patch("sys.stdout", output):
                module.main()
            saved = dotenv_values(settings, encoding="utf-8-sig")
            self.assertEqual(saved["FACE_MIN_SAMPLES"], "4")
            self.assertEqual(saved["YANDEX_API_KEY"], "new-yandex-key")
            self.assertEqual(saved["DEEPSEEK_API_KEY"], "new-deepseek-key")
            self.assertNotIn("new-yandex-key", output.getvalue())
            self.assertNotIn("new-deepseek-key", output.getvalue())
            if os.name != "nt":
                self.assertEqual(settings.stat().st_mode & 0o777, 0o600)

    def test_uzvoice_stt_and_fotima_tts_launch_without_yandex_key(self):
        module = self.launcher()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            settings = root / 'uzmax_server/.env'
            settings.parent.mkdir()
            settings.write_text('STT_PROVIDER=uzvoice\nTTS_PROVIDER=uzvoice\n'
                                'UZVOICE_API_KEY=test-uzvoice\nDEEPSEEK_API_KEY=test-deepseek\n')
            with patch.dict(os.environ, {}, clear=True):
                env = module.build_environment(root)
            self.assertEqual(env['TTS_PROVIDER'], 'uzvoice')
            self.assertEqual(module.missing_keys(env), [])
            env.pop('UZVOICE_API_KEY')
            self.assertEqual(module.missing_keys(env), ['UZVOICE_API_KEY'])


class CloudSpeechTests(unittest.TestCase):
    def test_yandex_service_key_does_not_send_folder_id(self):
        from agent.speech_to_text import YandexSpeechRecognizer
        with patch.object(YandexSpeechRecognizer, "_create_stub", return_value=None):
            recognizer = YandexSpeechRecognizer("old-folder", "test-yandex")
        response = MagicMock(status_code=200)
        response.json.return_value = {"result": "Assalomu alaykum"}
        with patch("agent.speech_to_text.requests.post", return_value=response) as request:
            self.assertEqual(recognizer.recognize_short(b"\0" * 16000, 16000, "uz-UZ"), "Assalomu alaykum")
        self.assertNotIn("folderId", request.call_args.kwargs["params"])
        self.assertEqual(request.call_args.kwargs["params"]["lang"], "uz-UZ")
        self.assertEqual(request.call_args.kwargs["headers"]["Authorization"], "Api-Key test-yandex")

    def test_tts_failure_has_deadline_error_and_always_ends_audio(self):
        from agent.text_to_speech import YandexStreamingSynthesizer
        with patch.object(YandexStreamingSynthesizer, "_create_stub", return_value=MagicMock()):
            synthesizer = YandexStreamingSynthesizer("folder", "test-yandex")
        synthesizer.stub.StreamSynthesis.side_effect = RuntimeError("network unavailable")
        text, audio = queue.Queue(), queue.Queue()
        text.put("Salom")
        text.put(None)
        synthesizer.synthesize_streaming(text, audio, voice="yulduz")
        self.assertGreater(synthesizer.stub.StreamSynthesis.call_args.kwargs["timeout"], 0)
        self.assertIn("network unavailable", synthesizer.last_error)
        self.assertIsNone(audio.get_nowait())
        self.assertTrue(audio.empty())


class DeepSeekTests(unittest.IsolatedAsyncioTestCase):
    async def test_cloud_profile_uses_deepseek_without_other_cloud_fallbacks(self):
        from agent.llm import OpenAIClient
        with patch.dict(os.environ, {"UZMAX_OFFLINE": "0", "UZMAX_CLOUD_PROVIDER": "yandex-deepseek",
                "ROBOT_BRAIN_URL": "", "DEEPSEEK_API_KEY": "test-deepseek", "YANDEX_API_KEY": "test-yandex",
                "YANDEX_CATALOG_ID": "folder", "OPENAI_API_KEY": "old-openai", "GEMINI_API_KEY": "old-gemini"}):
            llm = OpenAIClient()
        try:
            self.assertEqual(llm.provider, "deepseek")
            self.assertFalse(llm.yandex_available)
            self.assertIsNone(llm.transcription_client)
            self.assertIsNone(llm.gemini_client)
            self.assertLessEqual(getattr(llm.client.timeout, "read", llm.client.timeout), 45)
            create = AsyncMock(return_value=SimpleNamespace(choices=[SimpleNamespace(
                message=SimpleNamespace(content='{"first_name":"Jamshid","last_name":"Xarilov","is_confident":true}')
            )]))
            llm.client.chat.completions.create = create
            name = await llm.extract_person_name("Jamshid Xarilov")
            self.assertEqual(name["first_name"], "Jamshid")
            self.assertEqual(create.call_args.kwargs["extra_body"]["thinking"]["type"], "disabled")
        finally:
            await llm.aclose()

    async def test_tool_rounds_use_non_thinking_and_keep_queue_results(self):
        from agent.llm import OpenAIClient
        with patch.dict(os.environ, {"UZMAX_OFFLINE": "0", "UZMAX_CLOUD_PROVIDER": "yandex-deepseek",
                                    "ROBOT_BRAIN_URL": "", "DEEPSEEK_API_KEY": "test-deepseek"}):
            llm = OpenAIClient()
        try:
            call = SimpleNamespace(id="queue-call", function=SimpleNamespace(name="join_queue", arguments='{"doctor_id":1}'))
            create = AsyncMock(side_effect=[
                SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=None, tool_calls=[call]))]),
                SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="Navbatga yozildingiz.", tool_calls=[]))]),
            ])
            llm.client.chat.completions.create = create
            executor = AsyncMock(return_value={"ok": True, "queue_number": 3})
            reply = "".join([part async for part in llm.get_response_stream(
                [{"role": "user", "content": "Navbatga yozing"}], tools=[{"type": "function"}], tool_executor=executor)])
            self.assertEqual(reply, "Navbatga yozildingiz.")
            executor.assert_awaited_once_with("join_queue", {"doctor_id": 1})
            self.assertTrue(all(item.kwargs["extra_body"]["thinking"]["type"] == "disabled" for item in create.call_args_list))
            self.assertIn('"queue_number": 3', create.call_args.kwargs["messages"][-1]["content"])
        finally:
            await llm.aclose()


if __name__ == "__main__":
    unittest.main()
