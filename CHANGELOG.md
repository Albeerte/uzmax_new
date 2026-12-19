# RoboMed changes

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
