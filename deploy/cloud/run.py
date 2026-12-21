"""RoboMed: selected cloud speech and LLM providers."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import queue
import sys
import wave

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]


def build_environment(root=ROOT, port=1324):
    env = dict(os.environ)
    env.update({key: value for key, value in dotenv_values(root / "uzmax_server/.env", encoding="utf-8-sig").items()
                if value is not None})
    requested_stt=env.get('STT_PROVIDER','').lower()
    requested_tts=env.get('TTS_PROVIDER','').lower()
    env.update(UZMAX_OFFLINE="0", UZMAX_VOICE_BACKEND="cloud", UZMAX_CLOUD_PROVIDER="yandex-deepseek",
               STT_PROVIDER=requested_stt if requested_stt in {'uzvoice','yandex_stream','yandex_sync'} else 'yandex_stream',
               TTS_PROVIDER='uzvoice' if requested_tts=='uzvoice' else 'yandex',
               ROBOT_BRAIN_URL="", UZMAX_HOST="127.0.0.1", UZMAX_PORT=str(port))
    defaults = {'LLM_PROVIDER':'deepseek' if env.get('DEEPSEEK_API_KEY') and not env.get('OPENROUTER_API_KEY') else 'openrouter',
                'OPENROUTER_MODEL':'openrouter/free',
                'OPENROUTER_BASE_URL':'https://openrouter.ai/api/v1',
                "DEEPSEEK_MODEL": "deepseek-flash", "DEEPSEEK_BASE_URL": "https://api.deepseek.com",
                "DEEPSEEK_TIMEOUT": "30", "DEEPSEEK_MAX_TOKENS": "512", "YANDEX_TTS_VOICE": "yulduz",
                "YANDEX_TTS_VOICE_UZ": "yulduz", "YANDEX_TTS_VOICE_RU": "yulduz_ru",
                "YANDEX_TTS_VOICE_EN": "john", "YANDEX_TTS_ROLE_UZ": "neutral",
                "YANDEX_TTS_SPEED": "1.0", "YANDEX_TTS_SAMPLE_RATE": "48000"}
    for key, value in defaults.items():
        if not env.get(key):
            env[key] = value
    face_root = root / "models/offline/face"
    if not env.get("FACE_EMBED_ROOT") and (face_root / "models/buffalo_s/det_500m.onnx").is_file():
        env["FACE_EMBED_ROOT"] = str(face_root)
    return env


def missing_keys(env):
    required=[]
    if env.get('STT_PROVIDER')!='uzvoice' or env.get('TTS_PROVIDER')!='uzvoice':
        required.append('YANDEX_API_KEY')
    selected=env.get('LLM_PROVIDER','deepseek')
    required.append({'openrouter':'OPENROUTER_API_KEY','gemini':'GEMINI_API_KEY','openai':'OPENAI_API_KEY'}.get(selected,'DEEPSEEK_API_KEY'))
    if 'uzvoice' in (env.get('STT_PROVIDER'),env.get('TTS_PROVIDER')):
        required.append('UZVOICE_API_KEY')
    return [key for key in required
            if not env.get(key, "").strip() or "YOUR" in env[key].upper() or "_HERE" in env[key].upper()]


def prepare_face_models():
    sys.path.insert(0, str(ROOT / "deploy/offline"))
    from prepare import prepare_faces
    manifest = json.loads((ROOT / "deploy/offline/models.json").read_text())
    prepare_faces(manifest, ROOT / "models/offline", ROOT / "uzmax_server/data/insightface/models/buffalo_s")


def check_dependencies():
    from agent import speech_to_text, text_to_speech, uzvoice_stt, uzvoice_tts
    if os.getenv('STT_PROVIDER')=='uzvoice' and os.getenv('TTS_PROVIDER')=='uzvoice':
        return
    from yandex.cloud.ai.tts.v3 import tts_pb2, tts_service_pb2_grpc
    if not hasattr(tts_pb2, "StreamSynthesisRequest") or not tts_service_pb2_grpc.SynthesizerStub:
        raise RuntimeError("Yandex SpeechKit v3 SDK missing; run bash INSTALL_RPI5_CLOUD.sh")


async def test_apis():
    from agent.llm import OpenAIClient, safe_error
    from agent.speech_to_text import YandexSpeechRecognizer
    from agent.text_to_speech import YandexStreamingSynthesizer
    report = {}
    greeting="Assalomu alaykum. Men RoboMed shifoxona robotiman."
    tts_provider=os.getenv('TTS_PROVIDER','yandex')
    if tts_provider=='uzvoice':
        from agent.uzvoice_tts import UzVoiceSynthesizer, UzVoiceTtsSession
        synth=UzVoiceSynthesizer()
        audio_queue=asyncio.Queue()
        session=UzVoiceTtsSession(synth,1.0,22050,asyncio.get_running_loop(),audio_queue,'fotima')
        session.start(); session.feed(greeting)
        await session.finish()
        blocks=[]
        while not audio_queue.empty():
            block=audio_queue.get_nowait()
            if block: blocks.append(block)
        pcm=b''.join(blocks)
        native_rate=22050
    else:
        text_queue, audio_queue = queue.Queue(), queue.Queue()
        text_queue.put(greeting)
        text_queue.put(None)
        synth = YandexStreamingSynthesizer(os.getenv("YANDEX_CATALOG_ID"), os.environ["YANDEX_API_KEY"],
                                          role=os.getenv("YANDEX_TTS_ROLE_UZ", "neutral"))
        await asyncio.to_thread(synth.synthesize_streaming, text_queue, audio_queue, 1.0, 16000,
                                os.getenv("YANDEX_TTS_VOICE_UZ", "yulduz"))
        pcm = b"".join(chunk for chunk in list(audio_queue.queue) if chunk)
        native_rate=16000
    report["tts"] = {"ok": bool(pcm), "audio_bytes": len(pcm), 'provider':tts_provider,
                     'voice':'fotima' if tts_provider=='uzvoice' else os.getenv('YANDEX_TTS_VOICE_UZ','yulduz'),
                     'sample_rate':native_rate}
    if synth.last_error:
        report["tts"]["error"] = safe_error(RuntimeError(synth.last_error))
    if pcm:
        folder = ROOT / ".runtime/cloud"
        folder.mkdir(parents=True, exist_ok=True)
        with wave.open(str(folder / "speech-test.wav"), "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(native_rate)
            output.writeframes(pcm)
        if native_rate!=16000:
            import numpy as np
            from scipy.signal import resample_poly
            pcm=np.clip(resample_poly(np.frombuffer(pcm,dtype='<i2').astype(np.float32),
                                     320,441),-32768,32767).astype('<i2').tobytes()
        if os.getenv('STT_PROVIDER')=='uzvoice':
            from agent.uzvoice_stt import UzVoiceRecognizer, UzVoiceSttSession
            recognizer=UzVoiceRecognizer()
            session=UzVoiceSttSession(recognizer,16000,asyncio.get_running_loop(),asyncio.Queue(),'uz-UZ')
            session.start(); session.feed(pcm)
            transcript=await session.finish()
        else:
            recognizer = YandexSpeechRecognizer(os.getenv("YANDEX_CATALOG_ID"), os.environ["YANDEX_API_KEY"])
            transcript = await asyncio.to_thread(recognizer.recognize_short, pcm, 16000, "uz-UZ")
        report["stt"] = {"ok": bool(transcript), "text": transcript}
        if recognizer.last_error:
            report["stt"]["error"] = safe_error(RuntimeError(recognizer.last_error))
    else:
        report["stt"] = {"ok": False, "error": "TTS audio unavailable; round-trip STT not run"}
    llm = OpenAIClient()
    try:
        reply = "".join([part async for part in llm.get_response_stream([
            {"role": "system", "content": "Siz RoboMed shifoxona robotisiz. Bir qisqa jumlada o'zbekcha javob bering."},
            {"role": "user", "content": report["stt"].get("text") or "Salom, siz kimsiz?"}])])
        report["llm"] = {"ok": bool(reply), "provider":llm.provider, "model": llm.model, "reply": reply}
    except Exception as exc:
        report["llm"] = {"ok": False, "provider":llm.provider, "error": safe_error(exc)}
    finally:
        await llm.aclose()
    if report['llm'].get('provider')=='deepseek':
        report['deepseek']=report['llm']  # Retain the original DeepSeek report field.
    report["ok"] = all(report[key]["ok"] for key in ("tts", "stt", "llm"))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=1324)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true", help="Check keys/dependencies without making paid API calls")
    action.add_argument("--test-api", action="store_true", help="Synthesize Uzbek, recognize the audio and request a reply from the selected LLM")
    action.add_argument("--prepare-faces", action="store_true", help="Prepare only face models, without downloading LLM or STT models")
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "uzmax_server"))
    if args.prepare_faces:
        prepare_face_models()
        return
    env = build_environment(port=args.port)
    missing = missing_keys(env)
    if missing:
        print("Missing settings: " + ", ".join(missing), file=sys.stderr)
        print("Run .venv/bin/python deploy/cloud/configure.py to enter API keys privately.", file=sys.stderr)
        if args.check or args.test_api:
            raise SystemExit(1)
        print("Open Settings on this device to save your keys.", file=sys.stderr)
    os.environ.update(env)
    check_dependencies()
    if args.test_api:
        report = asyncio.run(test_apis())
        print(json.dumps(report, ensure_ascii=False, indent=2))
        raise SystemExit(0 if report["ok"] else 1)
    if args.check:
        print("Ready: STT=" + env['STT_PROVIDER'] + ", TTS=" + env['TTS_PROVIDER'] +
              (' (Fotima)' if env['TTS_PROVIDER']=='uzvoice' else '') + ', LLM=' + env['LLM_PROVIDER'] +
              "; settings and imports checked (API access not tested).")
        return
    print(f"RoboMed API voice: http://127.0.0.1:{args.port}/", flush=True)
    os.execve(sys.executable, [sys.executable, str(ROOT / "uzmax_server/main.py")], env)


if __name__ == "__main__":
    main()
