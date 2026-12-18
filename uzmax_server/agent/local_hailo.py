"""Optional Hailo Whisper worker with a bounded local CPU fallback."""
import multiprocessing
import os
from pathlib import Path
import queue
import threading

import numpy as np

from .local_config import model_root


def _worker(requests, results, folder):
    try:
        from hailo_apps.python.standalone_apps.speech_recognition.whisper_pipeline import WhisperPipeline
        from hailo_apps.python.standalone_apps.speech_recognition.audio_utils import preprocess_audio
        from hailo_apps.python.standalone_apps.speech_recognition.postprocessing import clean_transcription
        import json
        config = json.loads((Path(folder) / "config.json").read_text())
        pipeline = WhisperPipeline(config["encoder"], config["decoder"], variant=config["variant"],
            npy_dir=config["npy"], add_embed=config["arch"] in {"hailo8", "hailo8l"})
        pipeline.timeout_ms = 30000
        results.put({"ready": True})
        while True:
            request = requests.get()
            if request is None:
                break
            pcm, language = request
            tokenizer = pipeline.tokenizer
            pipeline.forced_decoder_ids = [tokenizer.convert_tokens_to_ids(token) for token in
                ["<|startoftranscript|>", f"<|{language}|>", "<|transcribe|>", "<|notimestamps|>"]]
            audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
            texts = []
            for mel in preprocess_audio(audio, chunk_length=pipeline.get_chunk_length()):
                pipeline.send_data(mel)
                texts.append(pipeline.get_transcription())
            results.put({"text": clean_transcription(" ".join(texts)).strip()})
        pipeline.stop()
    except Exception as exc:
        results.put({"error": f"{type(exc).__name__}: {exc}"})


class HailoRecognizer:
    def __init__(self):
        folder = model_root() / "hailo"
        if not (folder / "config.json").is_file() or not Path("/dev/hailo0").exists():
            raise RuntimeError("Hailo device or prepared Hailo resources not available")
        self.lock = threading.Lock()
        context = multiprocessing.get_context("spawn")
        self.requests = context.Queue()
        self.results = context.Queue()
        self.process = context.Process(target=_worker, args=(self.requests, self.results, str(folder)), daemon=True)
        self.process.start()
        try:
            response = self.results.get(timeout=45)
            if not response.get("ready"):
                raise RuntimeError(response.get("error", "Hailo initialization failed"))
        except Exception:
            self.close()
            raise

    def transcribe(self, pcm, sample_rate, language):
        if sample_rate != 16000:
            raise ValueError("Hailo input must be 16 kHz mono PCM")
        with self.lock:
            if not self.process.is_alive():
                raise RuntimeError("Hailo inference worker stopped")
            self.requests.put((pcm, language))
            try:
                response = self.results.get(timeout=45)
            except queue.Empty as exc:
                self.close()
                raise RuntimeError("Hailo recognition timed out") from exc
            if "error" in response:
                self.close()
                raise RuntimeError(response["error"])
            return response.get("text", "")

    def close(self):
        if self.process.is_alive():
            self.process.terminate()
            self.process.join(timeout=3)
        self.requests.close()
        self.results.close()
