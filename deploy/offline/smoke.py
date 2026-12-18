"""Exercise real local STT, LLM and TTS through the normal chat WebSocket."""
import argparse
import asyncio
import base64
import json
from pathlib import Path
import sys
import time

import httpx
import numpy as np
from scipy.signal import resample_poly
import websockets

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "uzmax_server"))
from agent.local_voice import LocalSynthesizer, pcm_to_wav


async def read_turn(ws):
    events = []
    audio = bytearray()
    transcript = ""
    reply = ""
    start = time.perf_counter()
    while True:
        event = json.loads(await asyncio.wait_for(ws.recv(), timeout=180))
        events.append(event["type"])
        if event["type"] == "chat_error":
            raise RuntimeError(event["message"])
        if event["type"] == "tts_chunk":
            assert event["sample_rate"] == 24000
            audio.extend(base64.b64decode(event["audio"]))
        if event["type"] == "stt_final":
            transcript = event["text"]
        if event["type"] == "llm_done":
            reply = event["text"]
        if event["type"] == "ready_to_listen":
            break
    assert reply.strip() and len(audio) > 4800, (reply, len(audio), events)
    return {"seconds": round(time.perf_counter() - start, 2), "transcript": transcript,
            "reply": reply, "audio_bytes": len(audio), "tts_end_count": events.count("tts_end")}, bytes(audio)


async def main(args):
    output = ROOT / ".runtime/offline/smoke"
    output.mkdir(parents=True, exist_ok=True)
    synth = LocalSynthesizer()
    async with httpx.AsyncClient(trust_env=False) as client:
        response = await client.get(f"http://127.0.0.1:{args.port}/api/local/status")
        response.raise_for_status()
        status = response.json()
        assert status["offline"] and status["ready"], status
    report = {"status": status, "voice_turns": {}, "llm_turns": {}}
    phrases = {"uz-UZ": "Assalomu alaykum. Siz qanday yordam bera olasiz?",
               "ru-RU": "Здравствуйте. Чем вы можете мне помочь?",
               "en-US": "Hello. How can you help me?"}
    for language, phrase in phrases.items():
        pcm = synth.synthesize(phrase, language)
        (output / (language + "-input.wav")).write_bytes(pcm_to_wav(pcm, 24000))
        samples = resample_poly(np.frombuffer(pcm, dtype="<i2").astype(np.float32), 2, 3)
        raw = np.clip(samples, -32768, 32767).astype("<i2").tobytes()
        async with websockets.connect(f"ws://127.0.0.1:{args.port}/ws/chat", max_size=8000000) as ws:
            await ws.send(json.dumps({"type": "set_settings", "live_mode": True, "allow_interrupt": True}))
            await ws.send(json.dumps({"type": "set_language", "lang": language}))
            await ws.send(json.dumps({"type": "start_speech"}))
            ready = json.loads(await ws.recv())
            assert ready["type"] == "stt_ready", ready
            for offset in range(0, len(raw), 3200):
                await ws.send(raw[offset:offset + 3200])
            await ws.send(json.dumps({"type": "end_speech"}))
            turn, audio = await read_turn(ws)
            assert turn["transcript"], language
            if language == "uz-UZ":
                self_text = turn["transcript"].casefold()
                assert all(word in self_text for word in ["assalomu", "qanday", "yordam"]), self_text
            assert "APST" not in turn["reply"], turn["reply"]
            report["voice_turns"][language] = turn
            (output / (language + "-reply.wav")).write_bytes(pcm_to_wav(audio, 24000))
        print(language, "voice-to-voice passed", turn["seconds"], "seconds", flush=True)
    questions = {"uz-UZ": "Mehmonga hurmat bilan murojaat qilishning qisqa misolini ayting.",
                 "ru-RU": "Приведите короткий пример вежливого обращения к посетителю.",
                 "en-US": "Give a short example of politely addressing a visitor."}
    for language, question in questions.items():
        async with websockets.connect(f"ws://127.0.0.1:{args.port}/ws/chat", max_size=8000000) as ws:
            await ws.send(json.dumps({"type": "set_settings", "live_mode": True, "allow_interrupt": True}))
            await ws.send(json.dumps({"type": "set_language", "lang": language}))
            await ws.send(json.dumps({"type": "text_message", "text": question}))
            turn, audio = await read_turn(ws)
            assert "APST" not in turn["reply"], turn["reply"]
            if language == "ru-RU":
                assert any("А" <= letter <= "я" for letter in turn["reply"]), turn["reply"]
            report["llm_turns"][language] = turn
            (output / (language + "-llm-reply.wav")).write_bytes(pcm_to_wav(audio, 24000))
        print(language, "local LLM and TTS passed", turn["seconds"], "seconds", flush=True)
    (output / (status["profile"] + "-report.json")).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Local LLM reply and speech passed. Report", output, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=1324)
    asyncio.run(main(parser.parse_args()))
