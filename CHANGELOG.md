# RoboMed changes

## v2026.12.19.4 — 2026-12-19

- Added UzVoiceLab Fotima nurse TTS with native 22,050 Hz PCM streaming, ordered replies, cancellation and visible provider errors.
- Added TTS provider settings and the Fotima indicator; cloud launch supports Uzbek UzVoice STT/TTS with one private key. RU/EN retain the explicitly selected Yandex language paths.
- Verified real Fotima service and RoboMed WebSocket audio: first audio about 1.62 s directly and 0.92 s through chat in these samples. Microphone, speaker playback and Raspberry Pi hardware were not part of these measurements.
- Passed 108 Python tests, 12 JavaScript tests and responsive layout checks. General DeepSeek conversations still require a valid DeepSeek key; the saved key previously returned 401.

## v2026.12.19.3 — 2026-12-19

- Added an operator-controlled 10/15/30/45°/s hand speed selector for movement-only tremor checks.
- Applying the limit never arms or moves the robot. Existing firmware, pulse calibration and mechanical limits remain as before.
- Verified the button with mocked hardware requests; real tremor cause still needs loaded voltage and unloaded linkage checks.

## v2026.12.19.2 — 2026-12-19

- Added UzVoiceLab realtime Uzbek STT with live partials, final replacement, cancellation, bounded turns and same-provider HTTP retry.
- Added private UzVoice settings and provider indicator; preserved Yandex TTS and explicit RU/EN streaming.
- Cloud launcher preserves selected UzVoice provider. Keys remain outside Git.
- Added local WebSocket protocol and chat integration regression tests.

## v2026.12.19.1 — 2026-12-19

- Recorded movement-only hand tremor investigation from the two supplied videos.
- Documented power, mechanical load and signal checks; no firmware uploaded or robot movements executed.

## Earlier commits

- `d35f5d2`: clearer Uzbek number pronunciation and complete API reference.
- `53ad116`: spoken turn-by-turn hospital directions directly in chat.
- `e587c7c`: contextual hospital chat, editable demo map and official medicine registry search.
