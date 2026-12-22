import base64
import asyncio
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "uzmax_server"))
original_cwd = Path.cwd()
import main as server
os.chdir(original_cwd)


class OfflineChat:
    async def extract_person_name(self, text, *, requested="both"):
        raise RuntimeError("Cloud unavailable in regression test")

    async def get_response_stream(self, *args, **kwargs):
        raise RuntimeError("Cloud unavailable in regression test")
        yield ""


class SilentTTS:
    def __init__(self, synthesizer, speed, sample_rate, loop, audio_queue, voice):
        self.audio_queue = audio_queue

    def start(self):
        pass

    def feed(self, text):
        pass

    async def finish(self):
        await self.audio_queue.put(None)

    def cancel(self):
        self.audio_queue.put_nowait(None)


class PatientCheckInTests(unittest.TestCase):
    def setUp(self):
        self.voice_env = patch.dict(os.environ, {'TTS_PROVIDER':'yandex'})
        self.voice_env.start()
        self.addCleanup(self.voice_env.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        faces = root / "register_faces"
        faces.mkdir()
        self.store = server.FaceVectorStore(str(root / "vectors"))
        self.addCleanup(self.store.client.close)
        patches = {
            "REGISTER_FACES_DIR": faces,
            "REGISTER_FACES_JSON": faces / "registry.json",
            "DOCTOR_QUEUE_FILE": root / "queue.json",
            "IMAGES_DIR": root / "images",
            "SIMPLE_FACE_MODE": True,
            "face_store": self.store,
            "OpenAIClient": OfflineChat,
            "YandexSpeechRecognizer": lambda **kwargs: None,
            "YandexStreamingSynthesizer": lambda **kwargs: None,
            "TtsStreamingSession": SilentTTS,
        }
        for name, value in patches.items():
            patcher = patch.object(server, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(server.app)
        self.addCleanup(self.client.close)
        self.person = self.store.register([1.0, 0.0, 0.0], "Xarilov", "Jamshid")

    def read_response(self, ws):
        events = []
        while True:
            event = ws.receive_json()
            events.append(event)
            if event["type"] == "ready_to_listen":
                break
        return next(event["text"] for event in events if event["type"] == "llm_done"), events

    def test_invalid_openrouter_economy_settings_do_not_overwrite_private_configuration(self):
        for key,value in [('OPENROUTER_MAX_TOKENS','0'),('OPENROUTER_MAX_TOKENS','abc'),
                          ('OPENROUTER_HISTORY_TURNS','0'),('OPENROUTER_REASONING','sometimes')]:
            with self.subTest(key=key,value=value), \
                    patch.object(server,'read_env_values',return_value=dict(server.SETTINGS_DEFAULTS)), \
                    patch.object(server,'write_env_values') as write:
                result=asyncio.run(server.save_settings({'settings':{key:value}}))
                self.assertEqual(result.status_code,400)
                write.assert_not_called()

    def test_fotima_audio_reaches_chat_with_native_sample_rate(self):
        spoken = []
        class FotimaTTS(SilentTTS):
            sample_rate = 22050
            def feed(self, text):
                spoken.append(text)
                self.audio_queue.put_nowait(b'\1\0' * 320)
        with patch.dict(os.environ, {'TTS_PROVIDER':'uzvoice'}), \
                patch.object(server, 'UzVoiceSynthesizer', lambda: object(), create=True), \
                patch.object(server, 'UzVoiceTtsSession', FotimaTTS, create=True), \
                self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            ws.send_json({'type':'text_message','text':'nevrologga boradigan yolni ayting'})
            reply, events = self.read_response(ws)
        chunks = [event for event in events if event['type']=='tts_chunk']
        self.assertTrue(chunks, 'Fotima PCM did not reach the browser')
        self.assertTrue(all(event['sample_rate']==22050 for event in chunks))
        self.assertEqual(base64.b64decode(chunks[0]['audio']), b'\1\0' * 320)
        started = next(event for event in events if event['type']=='response_started')
        self.assertEqual(started['tts_provider'], 'uzvoice')
        self.assertEqual(started['tts_voice'], 'fotima')
        self.assertTrue(spoken)
        self.assertIn('305-xona', reply)

    def test_changed_llm_key_and_provider_refresh_open_chat_without_losing_history(self):
        created, closed, histories = [], [], []
        class ConfiguredChat(OfflineChat):
            def __init__(self):
                self.provider=os.environ.get('LLM_PROVIDER')
                self.key=os.environ.get('OPENROUTER_API_KEY') if self.provider=='openrouter' else os.environ.get('DEEPSEEK_API_KEY')
                created.append(self.key)
            async def aclose(self):
                closed.append(self.key)
            async def get_response_stream(self, messages, **kwargs):
                histories.append([dict(message) for message in messages])
                yield ('Router javobi.' if self.provider=='openrouter' else
                       'Birinchi javob.' if self.key=='test-old-key' else 'Yangi javob.')
        with patch.dict(os.environ, {'LLM_PROVIDER':'deepseek','DEEPSEEK_API_KEY':'test-old-key'}), \
                patch.object(server, 'OpenAIClient', ConfiguredChat), \
                self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            ws.send_json({'type':'text_message','text':'Robotlar odamlarga qanday yordam beradi?'})
            first, _=self.read_response(ws)
            self.assertEqual(first, 'Birinchi javob.')
            os.environ['DEEPSEEK_API_KEY']='test-new-key'
            ws.send_json({'type':'text_message','text':'Ushbu fikrni davom ettiring.'})
            second, _=self.read_response(ws)
            self.assertEqual(second, 'Yangi javob.')
            self.assertIn('test-old-key', closed)
            os.environ['LLM_PROVIDER']='openrouter'
            os.environ['OPENROUTER_API_KEY']='test-router-key'
            ws.send_json({'type':'text_message','text':'Yana bir misol ayting.'})
            third, _=self.read_response(ws)
            self.assertEqual(third, 'Router javobi.')
        self.assertEqual(created, ['test-old-key','test-new-key','test-router-key'])
        self.assertTrue(any(message.get('content')=='Birinchi javob.' for message in histories[-1]))

    def test_voice_interrupt_discards_only_the_unanswered_prompt(self):
        histories = []
        class RecordingChat(OfflineChat):
            async def get_response_stream(self, messages, **kwargs):
                histories.append(list(messages))
                if "ALFA731" in messages[-1]["content"]:
                    await asyncio.sleep(10)
                yield "Javob."

        with patch.object(server, "OpenAIClient", RecordingChat), self.client.websocket_connect("/ws/chat") as ws:
            ws.send_json({"type": "set_settings", "live_mode": True, "allow_interrupt": True})
            ws.send_json({"type": "text_message", "text": "Robotlar haqida gapiring."})
            self.read_response(ws)
            ws.send_json({"type": "text_message", "text": "ALFA731 haqida gapiring."})
            self.assertEqual(ws.receive_json()["type"], "response_started")
            ws.send_json({"type": "interrupt"})
            while ws.receive_json()["type"] != "interrupt":
                pass
            ws.send_json({"type": "text_message", "text": "Faqat hisobla, 2 + 3 nechchi?"})
            self.read_response(ws)
            self.assertIn("Robotlar haqida", str(histories[-1]))
            self.assertNotIn("ALFA731", str(histories[-1]))
            self.assertIn("2 + 3", histories[-1][-1]["content"])

    def test_patient_change_and_departure_clear_previous_llm_history(self):
        histories=[]
        class RecordingChat(OfflineChat):
            async def get_response_stream(self,messages,**kwargs):
                histories.append([dict(message) for message in messages])
                yield 'Tushundim.'
        other=self.store.register([0.0,1.0,0.0],'Boshqa','Bemor')
        with patch.object(server,'OpenAIClient',RecordingChat), self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            ws.send_json({'type':'face_identity','person':self.person})
            self.read_response(ws)
            ws.send_json({'type':'text_message','text':'Maxsus belgi ALFA731 ni esda tuting.'})
            self.read_response(ws)
            ws.send_json({'type':'face_identity','person':self.person})
            ws.send_json({'type':'text_message','text':'Shu belgini qaytaring.'})
            self.read_response(ws)
            self.assertIn('ALFA731',str(histories[-1]))
            ws.send_json({'type':'face_identity','person':other})
            self.read_response(ws)
            ws.send_json({'type':'text_message','text':'Menga bir hikoya ayting.'})
            self.read_response(ws)
            self.assertNotIn('ALFA731',str(histories[-1]))
            self.assertNotIn('Xarilov',str(histories[-1]))
            ws.send_json({'type':'text_message','text':'Maxsus belgi BETA942 ni esda tuting.'})
            self.read_response(ws)
            ws.send_json({'type':'person_left'})
            ws.send_json({'type':'text_message','text':'Bir ertak ayting.'})
            self.read_response(ws)
            self.assertNotIn('BETA942',str(histories[-1]))
            self.assertNotIn('Boshqa Bemor',str(histories[-1]))

    def test_spoken_new_patient_request_starts_a_separate_registration(self):
        for text in ('Boshqa bemorni ro‘yxatdan o‘tkazmoqchiman.',
                     'Iltimos, yangi bemorni ro‘yxatdan o‘tkaz.',
                     'Register another patient', 'Start a new patient'):
            self.assertTrue(server.is_new_patient_request(text),text)
        for text in ('Yangi bemor qayerda ro‘yxatdan o‘tadi?',
                     'Boshqa bemorning navbatini ayting', 'meni ro‘yxatga ol'):
            self.assertFalse(server.is_new_patient_request(text),text)
        with self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            ws.send_json({'type':'face_identity','person':self.person})
            self.read_response(ws)
            ws.send_json({'type':'text_message','text':'Boshqa bemorni ro‘yxatdan o‘tkazmoqchiman.'})
            reply,events=self.read_response(ws)
            self.assertIn('ism va familiyangizni',reply)
            self.assertTrue(any(event['type']=='registration_started' for event in events))
            self.assertNotIn('Xarilov',reply)
        self.assertEqual(server.load_doctor_queue(),[])

    def test_deepseek_auth_and_balance_errors_are_visible_without_exposing_provider_details(self):
        for status, keyword in ((401,'kalit'), (402,'balans')):
            with self.subTest(status=status):
                class ProviderError(Exception):
                    status_code=status
                class UnavailableChat(OfflineChat):
                    provider='deepseek'
                    async def get_response_stream(self, *args, **kwargs):
                        try:
                            raise ProviderError('private provider response must not reach the browser')
                        except ProviderError as exc:
                            raise RuntimeError('DeepSeek request failed') from exc
                        yield ''
                with patch.object(server, 'OpenAIClient', UnavailableChat), \
                        self.client.websocket_connect('/ws/chat') as ws:
                    ws.send_json({'type':'set_settings','live_mode':True})
                    ws.send_json({'type':'text_message','text':'Robotlar odamlarga qanday yordam beradi?'})
                    reply, events=self.read_response(ws)
                errors=[event for event in events if event['type']=='chat_error']
                self.assertTrue(errors, 'DeepSeek failure was hidden behind an ordinary reply')
                self.assertEqual(errors[0]['status_code'],status)
                self.assertIn(keyword,errors[0]['message'].lower())
                self.assertNotIn('private provider',str(events))
                self.assertIn('mavjud emas',reply)

    def test_headache_is_not_a_greeting_or_english(self):
        text = "biroz boshim og\u02bbriyapti"
        self.assertFalse(server.is_patient_greeting(text))
        self.assertTrue(server.is_patient_greeting("As-salamu alaikum"))
        self.assertEqual(server.normalize_chat_lang(None, text), "uz-UZ")
        self.assertIn("qachondan", server.local_direct_response(text, self.person, "uz-UZ"))
        self.assertNotIn("ism va familiyangizni", server.local_medical_fallback(text, self.person, "uz-UZ"))
        greeting = server.local_direct_response("salom", self.person, "uz-UZ")
        self.assertIn("Xarilov Jamshid", greeting)
        self.assertNotIn("ism va familiyangizni", greeting)

    def test_headache_duration_is_remembered_in_chat_and_spoken_reply(self):
        with patch.object(SilentTTS,'feed') as spoken, self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            ws.send_json({'type':'text_message','text':"Salam, boshim og'riyapti, naqil-ey."})
            first, _=self.read_response(ws)
            self.assertIn('qachondan',first.lower())
            spoken.reset_mock()
            ws.send_json({'type':'text_message','text':"14 kundan beri boshim og'riyapti. Sababini esa bilmayapman."})
            second, events=self.read_response(ws)
        self.assertIn('14 kun',second)
        self.assertNotIn('qachondan',second.lower())
        self.assertIn('boshqa alomatlar ham bormi?',second.lower())
        self.assertNotIn('navbatiga yozilishni',second.lower())
        self.assertTrue(spoken.called)
        self.assertTrue(all('qachondan' not in call.args[0].lower() for call in spoken.call_args_list))
        guidance=next(event['guidance'] for event in events if event['type']=='hospital_guidance')
        self.assertEqual(guidance['intent'],'symptom_followup')
        self.assertTrue(guidance['sources'])
        self.assertEqual(server.load_doctor_queue(),[])

    def test_medication_and_morning_onset_transcript_reaches_tts_without_resetting_queue(self):
        with patch.object(SilentTTS,'feed') as spoken, self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            ws.send_json({'type':'face_identity','person':self.person})
            self.read_response(ws)
            before=server.load_doctor_queue()
            ws.send_json({'type':'text_message','text':"Meni boshim og'riyapti, nima qilsam bo'ladi, qanday dori ichay."})
            first,_=self.read_response(ws)
            self.assertNotIn('Hamma uchun mutlaqo',first)
            spoken.reset_mock()
            ws.send_json({'type':'text_message','text':"Prostomol ichmoqchiman, nima deb o'ylaysan? Yordam beradimi? Boshim og'rishiga. Ertalabdan boshlandi."})
            second,events=self.read_response(ws)
        self.assertIn('ertalab',second.lower())
        self.assertIn('faol modda',second.lower())
        self.assertNotIn('qachondan',second.lower())
        self.assertNotIn('paratsetamol',second.lower())
        self.assertTrue(spoken.called)
        self.assertTrue(all('qachondan' not in call.args[0].lower() for call in spoken.call_args_list))
        guidance=next(event['guidance'] for event in events if event['type']=='hospital_guidance')
        self.assertEqual(guidance['intent'],'medicine_clarification')
        self.assertEqual(server.load_doctor_queue(),before)

    def test_conditional_rag_reaches_llm_for_consent_without_full_directory(self):
        requests=[]
        class GroundedChat(OfflineChat):
            provider='openrouter'
            async def get_response_stream(self,messages,**kwargs):
                requests.append([dict(message) for message in messages])
                yield 'Yuzni ro‘yxatga olish ixtiyoriy rozilik bilan amalga oshiriladi.'
        with patch.object(server,'OpenAIClient',GroundedChat), \
                self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            ws.send_json({'type':'text_message','text':'Suratimni saqlatishni xohlamasam nima bo‘ladi?'})
            reply,events=self.read_response(ws)
            ws.send_json({'type':'text_message','text':'Menga Python siklini tushuntir'})
            _,unrelated=self.read_response(ws)
        self.assertTrue(requests)
        prompt=requests[0][0]['content']
        self.assertIn('rule:consent',prompt)
        self.assertIn('ixtiyoriy',prompt)
        self.assertNotIn('Dr. Sobirov',prompt)
        self.assertTrue(any(event['type']=='rag_context' and event['used'] for event in events))
        guidance=next(event['guidance'] for event in events if event['type']=='hospital_guidance')
        self.assertTrue(guidance['sources'])
        self.assertEqual(guidance['intent'],'rag')
        self.assertNotIn('rule:consent',requests[1][0]['content'])
        self.assertTrue(any(event['type']=='rag_context' and not event['used'] for event in unrelated))
        self.assertEqual(server.load_doctor_queue(),[])

    def test_emergency_and_explicit_queue_writes_bypass_rag_generation(self):
        with patch.object(server,'ContextualRag') as rag, \
                self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            ws.send_json({'type':'text_message','text':'boshim birdan juda qattiq ogridi, nutqim buzildi'})
            reply,events=self.read_response(ws)
        self.assertIn('103',reply)
        self.assertTrue(any(event['type']=='hospital_guidance' and event['guidance']['intent']=='emergency' for event in events))
        rag.assert_not_called()
        self.assertEqual(server.load_doctor_queue(),[])

    def test_conversation_then_estimate_then_voice_consent(self):
        class Speech:
            def __init__(self,*args): pass
            def start(self): pass
            def feed(self,pcm): pass
            async def finish(self): return 'Ha, yozib qo‘ying'
        with patch.dict(os.environ, {'STT_PROVIDER':'yandex_stream'}), \
                patch.object(server,'SttStreamingSession',Speech), \
                self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            ws.send_json({'type':'face_identity','person':self.person})
            self.read_response(ws)
            self.assertFalse(server.load_doctor_queue())
            for text, phrase in [('Boshim og‘riyapti','qachondan'),('ikki kundan beri','2 kundan beri'),
                                 ('yo‘q','terapevt'),('qancha kutaman','taxminan')]:
                ws.send_json({'type':'text_message','text':text})
                reply, events=self.read_response(ws)
                self.assertIn(phrase,reply.lower())
                self.assertNotIn('namunaviy',reply.lower())
                self.assertEqual(reply.count('?'),1)
                guidance=next(e['guidance'] for e in events if e['type']=='hospital_guidance')
                self.assertNotIn('route',guidance)
                self.assertFalse(server.load_doctor_queue())
            self.assertIn('navbatga yozaymi',reply)
            ws.send_json({'type':'start_speech'})
            ws.send_bytes(bytes(3200))
            ws.send_json({'type':'end_speech'})
            reply,events=self.read_response(ws)
            self.assertIn('101-xona',reply)
            self.assertIn('Navbat raqamingiz',reply)
            guidance=next(e['guidance'] for e in events if e['type']=='hospital_guidance')
            self.assertEqual(guidance['route']['target']['doctor_id'],5)
            ws.send_json({'type':'text_message','text':'Yana terapevtga yozing'})
            self.read_response(ws)
            self.assertEqual([i['doctor_id'] for i in server.load_doctor_queue()],[5])

    def test_llm_interprets_unscripted_answers_without_booking_permission(self):
        stages=[]
        class Planner(OfflineChat):
            async def plan_reception(self,text,stage):
                stages.append(stage)
                return {'move':{'complaint':'headache','other_symptoms':'other_no',
                                'queue_offer':'appointment'}[stage],'evidence':text,
                        'action':'book','doctor_id':7}
        with patch.object(server,'OpenAIClient',Planner),self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            ws.send_json({'type':'face_identity','person':self.person})
            self.read_response(ws)
            for text,phrase in [('Miyam zirqirayapti','qachondan'),('ertalabdan','alomatlar'),
                                ('Boshqa hech joyim bezovta qilmayapti','terapevt'),
                                ('Bugun ko‘rinsam degandim','navbatga yozaymi'),('yo‘q','yozmayman')]:
                ws.send_json({'type':'text_message','text':text})
                reply,_=self.read_response(ws)
                self.assertIn(phrase,reply.lower())
            self.assertEqual(stages,['complaint','other_symptoms','queue_offer'])
            self.assertFalse(server.load_doctor_queue())

    def test_unknown_patient_confirms_doctor_after_registration(self):
        image=server.REGISTER_FACES_DIR/'pending_booking.jpg'
        cv2.imwrite(str(image),np.zeros((160,160,3),dtype=np.uint8))
        sample={'embedding':[0.,1.,0.],'snapshot_path':str(image),'quality':{'ok':True}}
        with self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            ws.send_json({'type':'face_identity','pending_registration':{'samples':[sample]}})
            self.read_response(ws)
            for text,phrase in [('kardiologga yozing','ism va familiya'),('Dilnoza Olimova','To‘g‘rimi'),
                                ('ha','kardiolog'),('ha','203-xona')]:
                self.assertFalse(server.load_doctor_queue())
                ws.send_json({'type':'text_message','text':text})
                reply,_=self.read_response(ws)
                self.assertIn(phrase,reply)
            self.assertEqual([i['doctor_id'] for i in server.load_doctor_queue()],[6])

    def test_refusal_interruption_emergency_or_change_never_book_old_offer(self):
        for line in ('yo‘q, keyin', 'yozib qo‘ymang','Ha, lekin hozir emas','Xaritani ko‘rsat',
                     'ko‘rishim yo‘qoldi','yo‘q, kardiologga yozing','Navbatga yozilmoqchi emasman'):
            with self.subTest(line=line):
                context={}
                def say(text):
                    return server.hospital_chat_response(text,self.person,'uz-UZ',context)
                say('Kechadan beri boshim og‘riyapti')
                self.assertIn('navbatga yozaymi',say('yoq')['reply'])
                answer=say(line)
                self.assertFalse(server.load_doctor_queue())
                if 'kardiolog' in line:
                    self.assertIn('kardiolog',answer['reply'].lower())
                    self.assertEqual(context['doctor_id'],6)
                elif 'ko‘rishim' in line:
                    self.assertEqual(answer['intent'],'emergency')
                    self.assertIn('103',answer['reply'])
                    say('ha')
                elif not context.get('offered_queue'):
                    say('ha')
                self.assertFalse(server.load_doctor_queue())

    def test_queue_request_and_reception_transfer(self):
        initial = server.add_patient_to_doctor_queue(self.person, server.DOCTOR_DIRECTORY[0], auto_check_in=True)
        text = "biroz boshim og\u02bbriyapti meni ro\u02bbyxatga ol"
        self.assertTrue(server.patient_wants_queue(text))
        reply = server.local_direct_response(text, self.person, "uz-UZ")
        self.assertIn("Xarilov Jamshid", reply)
        self.assertIn("Navbat raqamingiz", reply)
        self.assertNotIn("ism va familiyangizni", reply)
        self.assertNotRegex(reply, r"\d{2}:\d{2}")
        queue = server.load_doctor_queue()
        self.assertEqual(len(queue), 1)
        self.assertEqual(queue[0]["id"], initial["id"])
        self.assertEqual(queue[0]["doctor_id"], 5)
        self.assertFalse(queue[0]["auto_check_in"])
        returned = server.active_patient_ticket(self.person, "uz-UZ")
        self.assertEqual(returned["id"], initial["id"])
        self.assertEqual(returned["doctor_id"], 5)

    def test_called_patient_and_next_day_checkin(self):
        first = server.add_patient_to_doctor_queue(self.person, server.DOCTOR_DIRECTORY[0])
        queue = server.load_doctor_queue()
        queue[0]["status"] = "called"
        server.save_doctor_queue(queue)
        self.assertEqual(server.active_patient_ticket(self.person, "uz-UZ")["id"], first["id"])
        self.assertEqual(server.add_patient_to_doctor_queue(self.person, server.DOCTOR_DIRECTORY[0])["id"], first["id"])
        queue[0]["date"] = "2000-01-01"
        server.save_doctor_queue(queue)
        self.assertIsNone(server.active_patient_ticket(self.person, "uz-UZ"))
        self.assertEqual(len(server.load_doctor_queue()), 1)

    def test_chat_follows_question_context_without_cloud_or_accidental_booking(self):
        with self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            ws.send_json({'type':'face_identity','person':self.person})
            self.read_response(ws)
            self.assertFalse(server.load_doctor_queue())
            initial = server.add_patient_to_doctor_queue(self.person, server.DOCTOR_DIRECTORY[0], auto_check_in=True)
            responses=[]
            for text in ('biroz boshim ogʻriyapti qaysi doktorga boray',
                         'qabul qiling ism familiyasini beraman',
                         'qabul shifokorini telefon nomerini bersang',
                         'u qaysi xonada', 'navbatim nechanchi'):
                ws.send_json({'type':'text_message','text':text})
                reply, events=self.read_response(ws)
                responses.append(reply)
                self.assertTrue(any(event['type']=='hospital_guidance' for event in events))
            self.assertIn('Terapevt',responses[0])
            self.assertIn('boshqa bemor',responses[1])
            self.assertIn('telefon raqami kiritilmagan',responses[2])
            self.assertIn('100-xona',responses[3])
            self.assertIn('taxminan',responses[4])
            self.assertEqual(len(set(responses)),5)
            self.assertEqual(server.load_doctor_queue()[0]['doctor_id'],1)
            spoken = []
            with patch.object(SilentTTS, 'feed', side_effect=spoken.append):
                ws.send_json({'type':'text_message','text':'terapevtga navbatga yozing'})
                reply, events=self.read_response(ws)
            self.assertIn('Navbat raqamingiz',reply)
            self.assertIn('101-xona', reply)
            self.assertIn('Kutish vaqti', reply)
            self.assertNotIn('namunaviy bazadan', reply.lower())
            self.assertEqual(spoken, [server.tts_readable_text(reply, 'uz-UZ')])
            self.assertIn('Dr. Aliyev', reply)
            self.assertIn('doktor Aliyev', spoken[0])
            guidance = next(e['guidance'] for e in events if e['type'] == 'hospital_guidance')
            self.assertTrue(guidance['is_demo'])
            self.assertEqual(server.load_doctor_queue()[0]['doctor_id'],5)
            self.assertEqual(server.load_doctor_queue()[0]['id'],initial['id'])
            self.assertEqual(len(server.load_doctor_queue()),1)

    def test_emergency_and_information_do_not_get_stuck_in_name_intake(self):
        with self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            ws.send_json({'type':'start_registration'})
            self.read_response(ws)
            ws.send_json({'type':'text_message','text':'odam hushsiz nafas olmayapti'})
            reply, events=self.read_response(ws)
            self.assertIn('103',reply)
            self.assertNotIn('ism va familiya',reply)
            self.assertEqual(next(e['guidance']['intent'] for e in events if e['type']=='hospital_guidance'),'emergency')
            ws.send_json({'type':'text_message','text':'kardiolog qaysi xonada'})
            reply,_=self.read_response(ws)
            self.assertIn('203-xona',reply)
        self.assertEqual(server.load_doctor_queue(),[])

    def test_chat_speaks_directions_and_keeps_destination_for_how_do_i_get_there(self):
        with patch.object(SilentTTS,'feed') as feed, self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            for text in ('nevrologga boradigan yolni ayting','u yerga qanday borsam bo‘ladi'):
                ws.send_json({'type':'text_message','text':text})
                reply,events=self.read_response(ws)
                self.assertIn('305-xona',reply)
                self.assertIn('3-qavat',reply)
                self.assertIn('Lift orqali',reply)
                self.assertIn('burilib',reply)
                guidance=next(event['guidance'] for event in events if event['type']=='hospital_guidance')
                self.assertEqual(guidance['route']['target']['doctor_id'],7)
                spoken=' '.join(call.args[0] for call in feed.call_args_list)
                for step in guidance['route']['instructions']:
                    self.assertIn(step,reply)
                self.assertIn(server.tts_readable_text(reply,'uz-UZ'),spoken)
        self.assertEqual(server.load_doctor_queue(),[])

    def test_hospital_api_and_local_configuration_validation(self):
        config=self.client.get('/api/hospital').json()['hospital']
        self.assertTrue(config['is_demo'])
        self.assertEqual(len(config['doctors']),14)
        route=self.client.get('/api/hospital/route?doctor_id=7').json()['route']
        self.assertEqual(route['target']['room'],'305')
        self.assertIn('lift',[edge['kind'] for edge in route['edges']])
        self.assertEqual(self.client.get('/api/hospital/route?doctor_id=999').status_code,404)
        self.assertEqual(self.client.put('/api/settings/hospital',json=config).status_code,403)
        with TestClient(server.app, client=('127.0.0.1',12345)) as client:
            self.assertEqual(client.put('/api/settings/hospital',json={'is_demo':True}).status_code,400)

    def test_uzvoice_audio_drives_live_partial_final_and_local_route(self):
        import queue
        class Recognizer:
            last_error=None
        class Session:
            def __init__(self,rec,rate,loop,partials,lang):
                self.partials=partials; self._chunks=queue.Queue()
                self.rate=rate; self.lang=lang
            def start(self): pass
            def feed(self,pcm): self.partials.put_nowait('nevrologga')
            def cancel(self): pass
            async def finish(self): return 'nevrologga boradigan yolni ayting'
        with patch.dict(os.environ,{'STT_PROVIDER':'uzvoice'}), \
                patch.object(server,'UzVoiceRecognizer',Recognizer), \
                patch.object(server,'UzVoiceSttSession',Session), \
                self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            ws.send_json({'type':'start_speech'})
            ready=ws.receive_json()
            self.assertEqual(ready['type'],'stt_ready')
            self.assertEqual(ready['provider'],'uzvoice')
            ws.send_bytes(b'\1\0'*320)
            self.assertEqual(ws.receive_json(),{'type':'stt_partial','text':'nevrologga'})
            ws.send_json({'type':'end_speech'})
            reply,events=self.read_response(ws)
            self.assertEqual(next(event['text'] for event in events if event['type']=='stt_final'),
                             'nevrologga boradigan yolni ayting')
            self.assertIn('305-xona',reply)

    def test_noisy_voice_focus_does_not_book_from_background_or_change_the_patient(self):
        class Session:
            transcript = "terapevtga navbatga yozing"
            def __init__(self, *args): pass
            def start(self): pass
            def feed(self, pcm): pass
            async def finish(self): return self.transcript

        def turn(ws, enabled=True):
            ws.send_json({"type": "start_speech", "focus": enabled})
            ws.send_bytes(bytes(16000))
            ws.send_json({"type": "end_speech", "focus": enabled, "noisy": True})
            events = []
            while True:
                event = ws.receive_json()
                events.append(event)
                if event["type"] == "ready_to_listen":
                    return events

        with patch.dict(os.environ, {"LLM_PROVIDER":"openrouter", "OPENROUTER_API_KEY":"test-key",
                                    "STT_PROVIDER":"yandex_stream", "ROBOMED_GEMINI_FOCUS":"1"}), \
                patch.object(server, "SttStreamingSession", Session), \
                patch.object(server.voice_focus, "transcribe") as focus, \
                self.client.websocket_connect("/ws/chat") as ws:
            ws.send_json({"type":"set_settings","live_mode":True})
            ws.send_json({"type":"face_identity","person":self.person})
            self.read_response(ws)
            initial = server.load_doctor_queue()
            for result in [("background", ""), ("foreground", "ha"), None, ("unclear", "")]:
                focus.return_value = result
                events = turn(ws)
                self.assertFalse(any(e["type"] in {"queue_updated", "stt_final"} for e in events))
                self.assertEqual(server.load_doctor_queue(), initial)
            Session.transcript = "xonada issiq nevrologga boradigan yolni ayting"
            focus.return_value = ("foreground", "nevrologga boradigan yolni ayting")
            events = turn(ws)
            self.assertEqual(next(e["text"] for e in events if e["type"] == "stt_final"), focus.return_value[1])
            self.assertIn("305-xona", next(e["text"] for e in events if e["type"] == "llm_done"))
            Session.transcript = "odam hushsiz nafas olmayapti"
            self.assertIn("103", next(e["text"] for e in turn(ws) if e["type"] == "llm_done"))
            Session.transcript = "nevrologga boradigan yolni ayting"
            turn(ws, False)
            self.assertEqual(focus.await_count, 5)

    def test_focus_buffers_are_bounded_and_reset_between_turns(self):
        clip = server.voice_focus.FocusTurn()
        clip.clear(True)
        clip.feed(bytes(16000))
        self.assertIsNone(clip.take(False))
        clip.clear(True)
        padded = bytes(12800) + b"\xc8\x00" * 16000 + bytes(24000)
        clip.feed(padded)
        self.assertEqual(clip.take(False), padded)
        clip.clear(True)
        clip.feed(bytes(server.voice_focus.MAX_BYTES + 2))
        self.assertIsNone(clip.take(True))
        clip.clear(True)
        clip.feed(bytes(16000))
        self.assertEqual(len(clip.take(True)), 16000)
        self.assertIsNone(clip.take(True))
        self.assertEqual(server.voice_focus.resolve("salom", None), ("fallback", "salom"))
        self.assertEqual(server.voice_focus.resolve("101-xona qayerda", ("foreground", "102-xona qayerda")),
                         ("unclear", ""))
        self.assertEqual(server.voice_focus.resolve("salom men 2 marta keldim", ("foreground", "Men ikki marta keldim")),
                         ("foreground", "Men ikki marta keldim"))

    def test_settings_are_write_only_for_keys_and_preserve_other_config(self):
        path = Path(self.temp.name) / '.env'
        path.write_text('OPENROUTER_API_KEY=test-private\nUZVOICE_API_KEY=old-value\nSTT_PROVIDER=yandex_stream\n')
        with patch.object(server,'ENV_PATH',path), patch.dict(os.environ,{},clear=True), \
                patch.object(server,'GEMINI_API_KEY',None), patch.object(server,'API_KEY',None), \
                patch.object(server,'FOLDER_ID',None), patch.object(server,'face_store',None):
            for key in ('OPENAI_API_KEY','UZVOICE_API_KEY','DEEPSEEK_API_KEY'):
                self.assertEqual(self.client.post('/api/settings',json={key:'forbidden'}).status_code,400)
            self.assertEqual(self.client.post('/api/settings',json={'LLM_PROVIDER':'gemini'}).status_code,400)
            data={'LLM_PROVIDER':'gemini', 'GEMINI_API_KEY':'new-private', 'OPENROUTER_API_KEY':'',
                  'STT_PROVIDER':'yandex_stream','TTS_PROVIDER':'yandex'}
            for response in (self.client.post('/api/settings',json={'settings':data}),self.client.get('/api/settings')):
                self.assertEqual(response.status_code,200)
                self.assertNotIn('private',response.text)
                self.assertNotIn('UZVOICE',response.text)
                self.assertEqual(response.json()['settings']['LLM_PROVIDER'],'gemini')
                self.assertTrue(response.json()['configured']['OPENROUTER_API_KEY'])
            self.assertIn('OPENROUTER_API_KEY=test-private',path.read_text())
            self.assertIn('UZVOICE_API_KEY=old-value',path.read_text())

    def test_eye_doctor_booking_carries_the_offered_room_into_the_queue(self):
        with self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            ws.send_json({'type':'face_identity','person':self.person})
            self.read_response(ws)
            def ask(text):
                ws.send_json({'type':'text_message','text':text})
                reply,events=self.read_response(ws)
                return reply,next(e['guidance'] for e in events if e['type']=='hospital_guidance')
            ask('biroz boshim ogʻriyapti')
            reply,offer=ask('aa koʻzim ogʻrishiga qaysidir doktor bormi')
            self.assertIn('302-xona',reply)
            for text in ('albatta qabul yozib qoʻy', 'qani koʻz shifokoriga qarab yoz'):
                reply,answer=ask(text)
                self.assertIn('302-xona',reply)
                self.assertEqual(answer['queue']['doctor_id'],offer['doctor']['id'])
                self.assertEqual(answer['route']['target']['doctor_id'],offer['doctor']['id'])
                self.assertEqual([q['doctor_id'] for q in server.load_doctor_queue()],[13])
            reply,check=ask('hop mana kuch shifokori uchun qabulga yoz')
            self.assertEqual(check['intent'],'clarify')
            self.assertNotIn('queue',check)
            self.assertIn('302-xona',ask('aha albatta')[0])
            self.assertEqual(len(server.load_doctor_queue()),1)
            self.assertIn('100-xona',ask('qabul shifokoriga yozing')[0])

    def test_spoken_greeting_then_nasal_clarification(self):
        with patch.object(SilentTTS, 'feed') as feed, self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            for text, expected in [('salom kecha 1 kun xonaga edi sababini topib ber','alomat'),
                                   ('aha kecha burnim qoraygan edi sababini topib ber','qonadimi'),
                                   ('qonayapti','oldinga engashing')]:
                ws.send_json({'type':'text_message','text':text})
                reply,events = self.read_response(ws)
                self.assertIn(expected, reply)
                self.assertNotIn('queue_updated', [e['type'] for e in events])
            self.assertNotIn('jarohatga', ' '.join(call.args[0] for call in feed.call_args_list))

    def test_nosebleed_turns_share_context_before_voice_output(self):
        with patch.object(SilentTTS,'feed') as feed, self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            for text, intent in [('3 kun oldin burnim qonagan edi','NOSEBLEED'),
                                 ('Kecha yana qonadi','NOSEBLEED'),
                                 ('Hozir ham qon kelyapti','ACTIVE_NOSEBLEED')]:
                ws.send_json({'type':'text_message','text':text})
                reply,events=self.read_response(ws)
                guidance=next(e['guidance'] for e in events if e['type']=='hospital_guidance')
                self.assertEqual(guidance['medical']['intent'],intent)
                self.assertNotIn('kuyish',reply.lower())
                self.assertNotIn('queue_updated',[e['type'] for e in events])
            spoken=' '.join(call.args[0] for call in feed.call_args_list)
            self.assertIn('oldinga engashing',spoken)
            self.assertNotIn('kuyish',spoken.lower())

    def test_voice_name_intake_correction_and_explicit_confirmation(self):
        calls = []
        class Intake(OfflineChat):
            async def extract_person_name(self, text, *, requested):
                calls.append((text, requested))
                result = {
                    '': {'question': 'Iltimos, ism va familiyangizni aytasizmi?'},
                    'Ismim Raʼno': {'first_name': "Ra'no", 'question': 'Familiyangiz nima?'},
                    'Gʻulomova': {'last_name': 'Gulomova'},
                    'Ha, lekin ismim Madina': {'first_name': 'Madina'},
                }
                return dict(result[text], is_confident=True)

        class Speech:
            def __init__(self, *args): pass
            def start(self): pass
            def feed(self, pcm): pass
            async def finish(self): return 'Ismim Raʼno'

        with patch.object(server, "OpenAIClient", Intake), \
                patch.dict(os.environ, {"STT_PROVIDER": "yandex_stream"}), \
                patch.object(server, "SttStreamingSession", Speech), \
                self.client.websocket_connect("/ws/chat") as ws:
            ws.send_json({"type":"set_settings", "live_mode":True})
            def ask(text):
                ws.send_json({"type":"text_message", "text":text})
                return self.read_response(ws)[0]
            self.assertIn('ism va familiyangizni aytasizmi?', ask('salom'))
            ws.send_json({"type":"start_speech"})
            ws.send_bytes(bytes(3200))
            ws.send_json({"type":"end_speech"})
            self.assertEqual(self.read_response(ws)[0], 'Familiyangiz nima?')
            self.assertIn("Ra'no, familiyangiz G'ulomova", ask('Gʻulomova'))
            self.assertIn("Madina, familiyangiz G'ulomova", ask('Ha, lekin ismim Madina'))
            self.assertEqual([f for _, f in calls], ['start', 'both', 'last_name', 'confirm'])
            self.assertIn("kameraga", ask('ha'))
            self.assertEqual(server.load_doctor_queue(), [])
            snapshot = server.REGISTER_FACES_DIR / "pending_voice.jpg"
            cv2.imwrite(str(snapshot), np.zeros((160, 160, 3), dtype=np.uint8))
            sample = {"embedding": [0., 1., 0.], "snapshot_path": str(snapshot), "quality": {"ok": True}}
            ws.send_json({"type":"face_identity","pending_registration":{
                "samples":[sample], "candidate_name":{"first_name":"Fake","last_name":"Injected"}}})
            self.assertIn("Madina G'ulomova", ask('toʻgʻri albatta'))
            self.assertEqual(server.load_doctor_queue(), [])

    def test_uncertain_and_invented_names_cannot_be_confirmed(self):
        with patch.object(OfflineChat, 'extract_person_name') as extract, \
                self.client.websocket_connect('/ws/chat') as ws:
            ws.send_json({'type':'set_settings','live_mode':True})
            def ask(text):
                ws.send_json({'type':'text_message','text':text})
                return self.read_response(ws)[0]
            extract.return_value = {'first_name':'Karim','last_name':'Valiyev','is_confident':True}
            self.assertNotIn('Karim', ask('Ismim Sardor'))
            extract.return_value = {'first_name':'Sardor','last_name':'Olimov','is_confident':False}
            self.assertNotIn('Sardor', ask('Sardor Olimov'))
            self.assertIn('ism va familiya', ask('ha'))
            extract.return_value = {'first_name':'Sardor','last_name':'Olimov','is_confident':True}
            self.assertIn('Sardor', ask('Olimov Sardor'))
            self.assertIn('ism va familiya', ask("yo‘q"))
            self.assertIn('ism va familiya', ask('ha'))
            self.assertFalse(server.load_doctor_queue())

    def test_registration_handoff_stale_frame_and_returning_face(self):
        image = np.random.default_rng(7).integers(0, 255, (160, 160, 3), dtype=np.uint8)
        snapshot = server.REGISTER_FACES_DIR / "pending_test.jpg"
        cv2.imwrite(str(snapshot), image)
        sample = {"embedding": [0.0, 1.0, 0.0], "snapshot_path": str(snapshot), "quality": {"ok": True}}
        pending = {"type": "face_identity", "pending_registration": {**sample, "samples": [sample]}}
        with self.client.websocket_connect("/ws/chat") as ws:
            ws.send_json({"type": "set_settings", "live_mode": True})
            ws.send_json(pending)
            self.assertIn("ism va familiyangizni", self.read_response(ws)[0])
            ws.send_json({"type": "text_message", "text": "xarilov jamshid"})
            self.assertIn("Ismingiz Jamshid, familiyangiz Xarilov", self.read_response(ws)[0])
            ws.send_json({"type": "text_message", "text": "ha"})
            text, events = self.read_response(ws)
            self.assertIn("ro'yxatdan o'tdingiz", text)
            self.assertEqual(text.count("Jamshid Xarilov"), 1)
            self.assertNotIn("navbat", text.lower())
            self.assertEqual(text.count("?"), 1)
            registered = next(event for event in events if event["type"] == "patient_registered")
            person = registered["person"]
            self.assertIsNone(registered["queue"])
            self.assertEqual(server.load_doctor_queue(), [])
            ws.send_json(pending)
            ws.send_json({"type": "text_message", "text": "biroz boshim og\u02bbriyapti meni ro\u02bbyxatga ol"})
            self.assertIn("Navbat raqamingiz", self.read_response(ws)[0])
        self.assertEqual(len(server.read_registered_face_registry()), 1)
        self.assertEqual(len(server.load_doctor_queue()), 1)

        # Exercise the face endpoint against the saved registration, without a camera/model.
        encoded = base64.b64encode(cv2.imencode(".jpg", image)[1]).decode("ascii")
        with patch.object(server, "get_face_encoder") as encoder:
            encoder.return_value.extract_embedding_from_base64.return_value = sample["embedding"]
            result = self.client.post("/api/faces/identify-local", json={"faces": [{
                "image": encoded, "selected_face": {"x": 0, "y": 0, "w": 160, "h": 160},
            }]}).json()["faces"][0]
        self.assertEqual(result["status"], "known")
        self.assertEqual(result["person"]["person_id"], person["person_id"])
        with self.client.websocket_connect("/ws/chat") as ws:
            ws.send_json({"type": "set_settings", "live_mode": True})
            ws.send_json({"type": "face_identity", "person": result["person"]})
            text, events = self.read_response(ws)
            self.assertEqual(text, "Assalomu alaykum, Jamshid Xarilov! O‘zingizni qanday his qilyapsiz?")
            ticket = next(e["queue"] for e in events if e["type"] == "queue_updated")
            self.assertEqual(ticket["person_id"], person["person_id"])
            ws.send_json({"type":"text_message", "text":"Navbatim nechanchi?"})
            answer, _ = self.read_response(ws)
            self.assertIn(f"navbat raqamingiz: {ticket['queue_number']}", answer)
            self.assertIn(ticket["room"], answer)
            self.assertIn(ticket["estimated_wait_text"], answer)
            self.assertNotIn("ism va familiyangizni", text)
            ws.send_json({"type": "face_identity", "person": result["person"]})
            ws.send_json({"type": "text_message", "text": "salom"})
            self.assertNotIn("ism va familiyangizni", self.read_response(ws)[0])
        self.assertEqual(len(server.load_doctor_queue()), 1)


if __name__ == "__main__":
    unittest.main()
