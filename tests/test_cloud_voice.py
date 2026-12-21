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
    def test_noise_focus_uses_the_selected_endpoint_only(self):
        from agent import voice_focus
        for direct, host in [(True,'generativelanguage.googleapis.com'),(False,'openrouter.ai')]:
            with patch('httpx.AsyncClient') as client:
                response = MagicMock()
                response.json.return_value = {'choices':[{'message':{'content':'{"status":"foreground","text":"salom"}'}}]}
                post = AsyncMock(return_value=response)
                client.return_value.__aenter__.return_value.post = post
                result = asyncio.run(voice_focus.transcribe(b'\0\0'*160, 'uz-UZ', 'test-token', direct=direct))
                self.assertEqual(result, ('foreground','salom'))
                self.assertTrue(post.call_args.args[0].startswith('https://'+host+'/'))
                self.assertEqual(post.await_count, 1)
                self.assertEqual('reasoning' in post.call_args.kwargs['json'], not direct)

    def test_gemini_chat_uses_only_the_direct_google_key(self):
        from agent import llm
        env = dict(LLM_PROVIDER='gemini', GEMINI_API_KEY='test-gemini', OPENROUTER_API_KEY='unused')
        self.assertEqual(self.launcher().missing_keys(dict(env, YANDEX_API_KEY='test-yandex')), [])
        with patch.dict(os.environ, env, clear=True), patch.object(llm, 'AsyncOpenAI') as client:
            chat = llm.OpenAIClient()
            self.assertEqual(chat.provider, 'gemini')
            self.assertTrue(chat.strict_cloud)
            self.assertEqual(client.call_args.kwargs['api_key'], 'test-gemini')
            self.assertEqual(client.call_args.kwargs['base_url'], 'https://generativelanguage.googleapis.com/v1beta/openai/')
            self.assertNotIn('test-gemini',llm.safe_error(Exception('test-gemini')))

    def test_example_profile_selects_yandex_speech_and_only_requires_selected_keys(self):
        module=self.launcher()
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            settings=root/'uzmax_server/.env'; settings.parent.mkdir()
            settings.write_bytes((ROOT/'deploy/cloud/cloud.example.env').read_bytes())
            with patch.dict(os.environ,{},clear=True):
                env=module.build_environment(root)
            self.assertEqual(env['STT_PROVIDER'],'yandex_stream')
            self.assertEqual(env['TTS_PROVIDER'],'yandex')
            self.assertEqual(env['LLM_PROVIDER'],'openrouter')
            env.update(YANDEX_API_KEY='test-yandex',OPENROUTER_API_KEY='test-router')
            self.assertEqual(module.missing_keys(env),[])
            env.pop('YANDEX_API_KEY')
            self.assertEqual(module.missing_keys(env),['YANDEX_API_KEY'])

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

    def test_launcher_uses_selected_openrouter_key_and_preserves_speech_choices(self):
        module=self.launcher()
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            settings=root/'uzmax_server/.env'; settings.parent.mkdir()
            settings.write_text('STT_PROVIDER=yandex_sync\nTTS_PROVIDER=uzvoice\nLLM_PROVIDER=openrouter\n'
                                'OPENROUTER_API_KEY=test-router\nUZVOICE_API_KEY=test-uzvoice\nYANDEX_API_KEY=test-yandex\n')
            with patch.dict(os.environ,{},clear=True):
                env=module.build_environment(root)
            self.assertEqual(env['STT_PROVIDER'],'yandex_sync')
            self.assertEqual(env['TTS_PROVIDER'],'uzvoice')
            self.assertEqual(env['LLM_PROVIDER'],'openrouter')
            self.assertEqual(module.missing_keys(env),[])
            env.pop('OPENROUTER_API_KEY')
            self.assertEqual(module.missing_keys(env),['OPENROUTER_API_KEY'])

    def test_private_configure_prompts_only_for_selected_uzvoice_and_openrouter(self):
        spec=importlib.util.spec_from_file_location('cloud_configure',ROOT/'deploy/cloud/configure.py')
        module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        from dotenv import dotenv_values
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); settings=root/'uzmax_server/.env'; settings.parent.mkdir()
            settings.write_text('STT_PROVIDER=uzvoice\nTTS_PROVIDER=uzvoice\nLLM_PROVIDER=openrouter\nFACE_MIN_SAMPLES=4\n')
            with patch.object(module,'ROOT',root), \
                    patch.object(module.getpass,'getpass',side_effect=['router-private-test','uzvoice-private-test']) as prompt, \
                    patch('builtins.input',return_value='') as plain_input, patch('sys.stdout',io.StringIO()) as output:
                module.main()
            values=dotenv_values(settings)
            self.assertEqual(values.get('OPENROUTER_API_KEY'),'router-private-test')
            self.assertEqual(values.get('UZVOICE_API_KEY'),'uzvoice-private-test')
            self.assertEqual(values['FACE_MIN_SAMPLES'],'4')
            self.assertNotIn('YANDEX_API_KEY',values)
            self.assertNotIn('DEEPSEEK_API_KEY',values)
            plain_input.assert_not_called()
            self.assertEqual(prompt.call_count,2)
            self.assertNotIn('router-private-test',output.getvalue())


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
    async def test_history_character_cap_preserves_current_text_and_complete_tool_turn(self):
        from agent.llm import OpenAIClient
        llm=OpenAIClient.__new__(OpenAIClient)
        messages=[{'role':'system','content':'all medical rules'},
                  {'role':'user','content':'older question'},
                  {'role':'assistant','content':'x'*1500},
                  {'role':'user','content':'latest question ' + 'y'*1200},
                  {'role':'assistant','content':None,'tool_calls':[{'id':'tool-1'}]},
                  {'role':'tool','tool_call_id':'tool-1','content':'room 101'}]
        with patch.dict(os.environ,{'OPENROUTER_HISTORY_TURNS':'4','OPENROUTER_HISTORY_CHARS':'1000'}):
            sent=llm._openrouter_messages(messages)
        self.assertEqual(sent,[messages[0],*messages[3:]])
        self.assertEqual(sent[1]['content'],messages[3]['content'])

    async def test_openrouter_history_keeps_system_latest_turn_and_tool_integrity(self):
        from agent.llm import OpenAIClient
        with patch.dict(os.environ, {'UZMAX_OFFLINE':'0','ROBOT_BRAIN_URL':'',
                'LLM_PROVIDER':'openrouter','OPENROUTER_API_KEY':'test-openrouter',
                'OPENROUTER_HISTORY_TURNS':'2'}):
            llm=OpenAIClient()
            try:
                messages=[{'role':'system','content':'Keep the medical instructions.'}]
                for i in range(6):
                    messages.extend([{'role':'user','content':f'question-{i}'},
                                     {'role':'assistant','content':f'answer-{i}'}])
                messages.append({'role':'user','content':'my current question'})
                saved=[dict(item) for item in messages]
                call=SimpleNamespace(id='call-1',function=SimpleNamespace(name='lookup',arguments='{}'))
                create=AsyncMock(side_effect=[
                    SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=None,tool_calls=[call]))]),
                    SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='Ready.',tool_calls=[]))]),
                ])
                llm.client.chat.completions.create=create
                executor=AsyncMock(return_value={'room':'101'})
                reply=''.join([part async for part in llm.get_response_stream(messages,tools=[{'type':'function'}],tool_executor=executor)])
                sent=create.call_args_list[0].kwargs['messages']
                self.assertNotIn('question-0',[m.get('content') for m in sent if isinstance(m,dict)])
                self.assertEqual(sent[0],saved[0])
                self.assertEqual([m['content'] for m in sent if isinstance(m,dict) and m.get('role')=='user'],
                                 ['question-5','my current question'])
                self.assertEqual(messages,saved)
                self.assertIn('"room": "101"',create.call_args.kwargs['messages'][-1]['content'])
                self.assertEqual(reply,'Ready.')
                executor.assert_awaited_once_with('lookup',{})
            finally:
                await llm.aclose()

    async def test_openrouter_economy_options_disable_reasoning_and_bound_output(self):
        from agent.llm import OpenAIClient
        with patch.dict(os.environ, {'UZMAX_OFFLINE':'0','ROBOT_BRAIN_URL':'',
                'LLM_PROVIDER':'openrouter','OPENROUTER_API_KEY':'test-openrouter',
                'OPENROUTER_MODEL':'qwen/qwen3.7-flash','OPENROUTER_MAX_TOKENS':'256',
                'OPENROUTER_REASONING':'false'}):
            llm=OpenAIClient()
            try:
                options=llm._request_options()
                self.assertEqual(options['max_tokens'],256)
                self.assertEqual(options.get('extra_body',{}).get('reasoning'),{'enabled':False})
                self.assertEqual(llm.model,'qwen/qwen3.7-flash')
            finally:
                await llm.aclose()

    async def test_explicit_openai_selection_uses_its_own_key(self):
        from agent.llm import OpenAIClient
        with patch.dict(os.environ, {'UZMAX_OFFLINE':'0','ROBOT_BRAIN_URL':'',
                'UZMAX_CLOUD_PROVIDER':'yandex-deepseek','LLM_PROVIDER':'openai',
                'OPENAI_API_KEY':'test-openai','DEEPSEEK_API_KEY':'unused-deepseek'}):
            llm=OpenAIClient()
        try:
            self.assertEqual(llm.provider,'openai')
            self.assertEqual(llm.client.api_key,'test-openai')
        finally:
            await llm.aclose()

    async def test_provider_error_log_redacts_configured_openrouter_key(self):
        from agent.llm import safe_error
        with patch.dict(os.environ, {'OPENROUTER_API_KEY':'test-private-router-key'}):
            result=safe_error(RuntimeError('request failed with test-private-router-key'))
        self.assertNotIn('test-private-router-key',result)
        self.assertIn('request failed',result)

    async def test_selected_openrouter_without_key_never_falls_back_to_deepseek(self):
        from agent.llm import OpenAIClient
        with patch.dict(os.environ, {'UZMAX_OFFLINE':'0','ROBOT_BRAIN_URL':'',
                'UZMAX_CLOUD_PROVIDER':'yandex-deepseek','LLM_PROVIDER':'openrouter',
                'OPENROUTER_API_KEY':'','DEEPSEEK_API_KEY':'unused-old-key'}):
            llm=OpenAIClient()
        try:
            self.assertEqual(llm.provider,'openrouter')
            self.assertIsNone(llm.client)
            with self.assertRaisesRegex(RuntimeError,'OpenRouter'):
                async for _ in llm.get_response_stream([{'role':'user','content':'Salom'}]):
                    pass
        finally:
            await llm.aclose()

    async def test_explicit_openrouter_selection_does_not_use_saved_deepseek_key(self):
        from agent.llm import OpenAIClient
        with patch.dict(os.environ, {'UZMAX_OFFLINE':'0','UZMAX_CLOUD_PROVIDER':'yandex-deepseek',
                'ROBOT_BRAIN_URL':'','LLM_PROVIDER':'openrouter','OPENROUTER_API_KEY':'test-openrouter',
                'OPENROUTER_MODEL':'openrouter/free','DEEPSEEK_API_KEY':'old-deepseek'}):
            llm=OpenAIClient()
        try:
            self.assertEqual(llm.provider,'openrouter')
            self.assertEqual(llm.model,'openrouter/free')
            self.assertEqual(llm.client.api_key,'test-openrouter')
            self.assertEqual(str(llm.client.base_url),'https://openrouter.ai/api/v1/')
            options=llm._request_options()
            self.assertLessEqual(options['max_tokens'],1024)
            self.assertNotIn('thinking',options.get('extra_body',{}))
            self.assertFalse(llm.yandex_available)
        finally:
            await llm.aclose()

    async def test_cloud_profile_uses_deepseek_without_other_cloud_fallbacks(self):
        from agent.llm import OpenAIClient
        with patch.dict(os.environ, {"UZMAX_OFFLINE": "0", "UZMAX_CLOUD_PROVIDER": "yandex-deepseek",
                "ROBOT_BRAIN_URL": "", "LLM_PROVIDER":"deepseek", "DEEPSEEK_API_KEY": "test-deepseek", "YANDEX_API_KEY": "test-yandex",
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
                                    "ROBOT_BRAIN_URL": "", "LLM_PROVIDER":"deepseek", "DEEPSEEK_API_KEY": "test-deepseek"}):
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
