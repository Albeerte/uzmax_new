# RoboMed changes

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
