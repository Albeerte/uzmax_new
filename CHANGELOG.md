# RoboMed changes

## v2026.12.25.1 — 2026-12-25

- Robot speech now plays through its own audio stream with a 100 ms buffer instead of the browser's 10 ms default, and the microphone's stream is closed while the robot talks. On the owner's Raspberry Pi 5 YouTube played cleanly, but two videos show answers going silent mid-word while the page kept playing them to the end.
- Sentences that arrive while the robot is already talking are queued immediately, which removes a 13–19 ms gap between them.
- The kiosk starts Chromium with `--password-store=basic`, so desktop autologin no longer opens the **Unlock Keyring** password dialog over the robot screen.
- Passed 29 browser and 196 server tests (2 Linux-only autostart tests skipped on Windows). In desktop Chrome each three-part answer played without gaps, and microphone capture lost no more audio than before. The dropout itself could not be reproduced on Windows, so the fix is unverified on the Raspberry Pi; low supply voltage or USB resets remain possible causes if words are still cut.

## v2026.12.24.2 — 2026-12-24

- Removed the **Gapni bo‘lish** switch from the voice card at the owner's request. Voice interruption is now always off in the dashboard: the microphone stays closed while the robot speaks. The Menu, its pages and all other controls are unchanged.
- Passed 27 browser and 44 server tests, and confirmed in headless Chrome that the Menu opens all six pages. Physical Raspberry Pi testing remains unverified.

## v2026.12.24.1 — 2026-12-24

- Fixed the robot stopping itself when **Gapni bo‘lish** is on: during playback the browser now measures its own speech output, learns how strongly it reaches the microphone, and interrupts only for speech at least twice as loud as that echo. Voice interruption is unavailable for the first 0.8 s of each answer, and a quiet visitor may not interrupt a loud speaker.
- Fixed a v2026.12.23.6 regression that left live chat deaf when the server cancelled an answer without starting another (visitor's face lost or changed, registration cancelled): the microphone now reopens after the echo cooldown.
- Added the reported speaker output latency to the 650 ms cooldown, and kept the stricter playback threshold during it, so the end of an answer is not heard as a new request.
- Passed 27 browser and 100 server tests (2 Linux-only autostart tests skipped on Windows). In headless Chrome with a recorded synthetic answer and simulated room echo, the previous build stopped itself after about 0.4 s while this one finished the full 13 s answer and still yielded to a louder simulated visitor. Physical Raspberry Pi speaker and microphone testing remains unverified.

## v2026.12.23.6 — 2026-12-23

- Prevented the robot from hearing its own TTS output: defaulted **Gapni bo‘lish** (`allowInterrupt`) to off for speakerphone kiosk use, released the microphone completely on `response_started` when interruption is off, reset `VoiceGate` buffers, and added a 650 ms post-playback echo cooldown before reopening the mic.
- Blocked stray `start_speech` and PCM audio frames on the backend WebSocket while responding with `allow_interrupt=False`, so speaker audio cannot open or feed STT during playback.
- Added browser regression test for mic release during playback and cooldown gating. Physical Raspberry Pi speaker/microphone room testing remains unverified.

## v2026.12.23.5 — 2026-12-23

- Collapsed the `Camera · Face ID` controls (`Enable`, `Yangi bemor`, `Bekor qilish`, `Reset`) behind a compact gear toggle (`#cam-ctrl-btn`) in the card header so the kiosk view stays clean by default while keeping every control accessible.
- Hidden the redundant `#person-row` banner during `standby`, `scanning`, `empty` and `error` states (shown only when a patient is recognized or being registered), giving the camera feed more space and avoiding duplicate error messages.
- Passed JS/Python automated checks and verified live served assets on `127.0.0.1:1324`. Physical Pi display check remains unverified.

## v2026.12.23.4 — 2026-12-23

- Replaced the blank dark camera box on standby/error with a themed status overlay (`#cam-placeholder`) showing camera icon, clear Uzbek permission/status guidance and a **Kamerani yoqish / Qayta urinish** action button.
- Added a `{video: true}` fallback when camera constraints throw `OverconstrainedError` (useful for USB/Pi cameras).
- Checked `navigator.permissions.query({name: 'camera'})` before auto-starting the camera on boot so denied permissions show clear instructions instead of throwing a blind failure.
- Passed JS/Python automated checks and confirmed live served assets on `127.0.0.1:1324`. Physical Pi camera permission granting remains a manual browser action.

## v2026.12.23.3 — 2026-12-23

- Replaced the horizontal top navigation bar with a collapsible **Menu** toggle button and popover dropdown (`#nav-menu`), keeping the active page label, fullscreen button and connection indicator visible in a compact 52 px header.
- Replaced missing-font emoji glyphs in the favicon, navigation, Medical AI cards, Robot cards and default avatar states with inline SVG icons so Raspberry Pi Chromium renders cleanly without empty boxes.
- Fixed dashboard spacing and `Patient Vitals` date/time wrapping (`white-space: nowrap`, `tabular-nums`, balanced flex thermal canvas and compact padding) to reduce clipping on 1280×720 kiosk screens.
- Added an **Avto-start (Kamera + Ovoz)** toggle inside Menu (enabled by default for non-paired dashboard sessions; override with `?autostart=0` or the toggle). Face ID and live voice start cleanly on boot and fall back without loops if hardware or permissions are unavailable.
- Passed 65 automated checks (18 JS, 32 patient check-in, 15 autostart; 2 Linux-only autostart lock tests skipped on Windows) and confirmed live served HTML/CSS/version on `127.0.0.1:1324`. Interactive Chrome visual check was unavailable here (no DevToolsActivePort); physical Raspberry Pi reboot, display and room microphone remain unverified.

## v2026.12.23.2 — 2026-12-23

- Disabled the requested extra noise detection: removed the Gemini focus control, stale `#focus-status` interrupt update and second-pass audio path from live chat, and updated the Settings card copy. Legacy focus flags and saved enablement cannot trigger another transcription or replace the selected STT result.
- Simplified microphone gating to level-based onset, natural pauses and playback interruption; removed adaptive noise-floor, proximity and waveform classification. Retained browser echo/noise suppression and live STT partials.
- Added browser and WebSocket regressions for direct STT delivery, no extra audio API, normal route/emergency handling and quieter follow-up speech (78 automated checks passed: 17 JS, 61 Python). Physical microphone and Raspberry Pi room testing remain unverified.

## v2026.12.23.1 — 2026-12-23

- Added `AUTOSTART_RPI5_CLOUD.sh install --desktop-autologin` for the Pi API voice profile: an unprivileged boot-time systemd server, automatic desktop login and a Chromium fullscreen kiosk after local health readiness.
- Preserve the current provider keys/settings, back up modified desktop files, retain Labwc defaults/custom commands and prevent duplicate Chromium launches across Labwc/XDG startup. Disable the previous user offline unit to prevent later port conflicts. Added status and disable commands.
- Restart crashed server/browser processes, keep a dedicated persistent browser profile and retain normal camera/microphone permission prompts. Reject a busy unmanaged server port instead of killing unrelated processes.
- Added controlled startup tests and a Linux CI job for native unit/desktop validation and cross-process locks. Physical Raspberry Pi reboot, display and media permissions remain unverified.

## v2026.12.22.2 — 2026-12-22

- Share the receptionist conversation between speech and typed chat. Remember symptom details, ask one follow-up at a time, and use the configured LLM to interpret conversational Uzbek.
- Ask for consent before starting a queue entry. An explicit booking request for a known doctor also counts as consent. Face recognition and registration keep existing tickets without creating a new one.
- Read an estimated wait before booking on request. Send the ticket and route after booking. Display the map on request and keep symptom references in a collapsible section.
- Passed 105 automated checks, including a complete booking with simulated speech. The hospital directory and floor plan still use demonstration data.

## v2026.12.22.1 — 2026-12-22

- Use one LLM-guided name intake flow for speech and text. Ask for missing fields, recognise surname-first answers and keep the other field during corrections. Send the current reply and requested field to the configured model without the patient record.
- Verify proposed names against the user's words. Require both names, explicit confirmation and usable face samples before saving. Preserve the pending name when starting the camera.
- Passed 91 automated checks and smoke-tested the public chat with synthetic Yandex speech, OpenRouter, a typed correction and a missing camera. Physical microphone and face enrollment were not tested.

## v2026.12.21.12 — 2026-12-21

- Pair trusted browsers to the running local kiosk via a single-use QR code. Share camera recognition, registration, queue, map and voice chat while keeping administrative controls local.
- Keep face embeddings and snapshot paths on the server. Isolate unpaired visitors from the kiosk.
- Verified camera start/stop and registration start/cancel through HTTPS with a synthetic camera. Real face matching, microphone audio and physical hardware were not tested.

## v2026.12.21.11 — 2026-12-21

- Keep the offered specialist and map when confirming a booking. Ask before booking ambiguous speech and keep nasal clarifications tied to the previous question.
- Limit cloud Settings to Gemini, OpenRouter and Yandex. Keep saved secrets on the server, refresh speech credentials on the next turn and show the Git update command.
- Added simulated patient and provider tests. Direct Gemini credentials, Pi hardware and microphone input remain unverified.

## v2026.12.21.10 — 2026-12-21

- Distinguish Uzbek nasal complaints from burns. Track reported symptoms and ask one follow-up at a time, with separate active bleeding and emergency responses.
- Filter retrieval by condition, validate replies before speech, and check conflicting voice transcripts. Test ordered turns and WebSocket speech delivery.

## v2026.12.21.9 — 2026-12-21

- Read DR and Dr. as “doktor” in Uzbek speech. Keep the title with the surname during streaming and preserve the on-screen spelling.

## v2026.12.21.8 — 2026-12-21

- Added adaptive foreground speech detection, frequency filtering, noise rejection and extra onset buffering during interruptions. The single-channel gate estimates voice prominence and cannot measure speaker distance.
- Added the “Shovqinda Gemini” checkbox. With OpenRouter selected, noisy turns can send up to 25 seconds of audio to Gemini 3.1 Flash Lite via OpenRouter for a second transcription. Standard provider charges can apply. Disable with the checkbox or ROBOMED_GEMINI_FOCUS=0. Local voice and offline profiles skip this pass.
- Kept streaming partials and emergency routing. Discard background-only results and request repetition on conflicting confirmations, numeric disagreements or unclear voices. Tested with synthetic Uzbek speech and mixed audio. Physical room acoustics and microphone placement remain unverified.

## v2026.12.21.7 — 2026-12-21

- Removed the extra demo-database sentence from booking confirmations in chat and speech. Kept the visual demo marker, room, queue number and estimated wait.
- Added a WebSocket regression check for the confirmation, speech synthesis input and map metadata.

## v2026.12.21.6 — 2026-12-21

- Shortened returning-patient and registration greetings to one name and one question. Keep automatic check-in visible on the ticket panel and read queue details on request.
- Added hands-free voice turns, speech interruption during playback, local onset detection with buffered first syllables, and a longer pause allowance for extended speech. Live off releases the microphone. Face-triggered listening ends on departure.
- Removed unfinished interrupted requests from model history. Preserve prior completed exchanges and suppress stale readiness after cancellation.
- Passed 152 Python and 16 Node checks. Verified Yandex streaming STT, OpenRouter and Yandex Yulduz audio with synthetic Uzbek input, including playback interruption and automatic re-listening in Edge at 1280 × 800. Physical microphone sensitivity, loudspeaker echo and Raspberry Pi performance remain unverified.

## v2026.12.21.5 — 2026-12-21

- Removed the marked long top-to-side connectors and their black-base grooves. Kept the top ornament as one 125.9 × 148.9 × 0.6 mm flat piece; supplied four separate flat side bands instead of a connected unfolding net.
- Added two clearly labeled black-base alternatives: top ornament only with plain sides, or top plus side-band pockets. Both retain the original cap exterior and sensor opening.
- Shortened only the lowest front/back stripe ends for corner clearance while keeping each band connected. Supplied an optional 143.3 × 219.7 mm plate with five distinct white parts.
- Validated exported STL connectivity/flatness, no white/black or white/white overlap in the formed reference, removal of all six former connector grooves, plain sides on the top-only cap and unchanged head checksum. Rendered both assemblies and the separate white pieces. Physical printing and side-band forming remain unverified.

## v2026.12.21.4 — 2026-12-21

- Added the requested genuinely flat white ornament net: one connected solid, 210.4 × 225.8 × 0.6 mm, lying at Z=0..0.6 mm. The previous curved one-piece cage is preserved separately.
- Developed four side wings using reference side/meridian arc lengths and six joining tabs; included an SVG showing forming roots. The net must be shaped during installation; physical PLA/PETG forming, deformation and full-cap fit remain unverified.
- Supplied a new black base for 0.6 mm white material, with 0.15 mm side clearance and 0.20 mm adhesive depth. Included a clearly labeled formed-reference 3MF, not as the flat white print file.
- Verified exported flat STL connectivity, constant thickness, horizontal caps/vertical walls, zero bed offset and footprint below 280 mm. Checked the intended formed reference, sensor rim and unchanged head checksum; rendered the actual flat net and reference assembly.

## v2026.12.21.3 — 2026-12-21

- Added a new doppi variant with exactly one physically connected white ornament and one matching black base. Fine visible joining lines, an upper border and four side ribs connect the motifs; a 3 mm rear relief helps installation. Previous 128-piece kit is preserved.
- White depth is 1.2 mm with 0.15 mm side clearance and 0.20 mm glue space. Kept the 144 × 167 × 54.079 mm cap exterior and thermal opening; the head source file is unchanged.
- Smooth interpolated unit normals prevent folded cutter surfaces at the rounded corners. Added independent checks of exported STL connectivity, watertightness, zero white/black overlap, rear relief, sensor rim, print orientations and 3MF units.
- Included print-oriented white/black STLs, assembly 3MF, single-piece fit coupons, preview renders, source/build scripts and Uzbek assembly instructions. Actual printing, flexibility and glue fit remain unverified; dry-fit before gluing.

## v2026.12.21.2 — 2026-12-21

- Added a printable doppi glue kit based on the latest 144 × 167 × 54.079 mm cap: one connected black base with blind grooves and 128 separate white inlays, retaining the existing visible ornament and flush finish.
- Grooves include 0.10 mm clearance per side and 0.20 mm adhesive depth below the 0.60 mm white inlay. No hidden carrier that would detach black ring interiors was added.
- Included two white print plates, individual part STLs, a 3MF assembly, named GLB, small fit coupons, source cap, independent build/verification scripts and Uzbek assembly instructions in the downloadable archive.
- Validated every exported STL, both print plates, 3MF units, thermal opening and unchanged head checksum. Rendered assembly/exploded/black/white views and tested per-part STL selection in the local 3D viewer. Actual print/glue fit remains unverified; use the coupons first.

## v2026.12.21.1 — 2026-12-21

- Switched the example cloud profile to Yandex streaming STT and Yandex `yulduz` TTS (`friendly`) with OpenRouter; saved private configuration selects the same providers. Provider choices remain editable. Added RPi setup and validation instructions.
- Queue offers expire after the next answer. Refusals, topic changes and questions about how to join cannot become booking consent; explicit current consent still books once.
- Clear LLM history, hospital state and active speech when the patient changes or leaves. Repeated frames for the same patient preserve their conversation. Added spoken new-patient command variants without interpreting general registration questions as commands.
- Advance short headache follow-up answers and ask one symptom question at a time. Preserve onset, medicine clarification, emergency precedence, route/contact separation and existing recognized-patient check-in behavior.
- All 151 Python and 12 JavaScript tests passed. The provider Settings UI passed at 1280 × 800 with no outer scroll (hardware/settings writes mocked).
- Real Yandex STT → OpenRouter → Yandex TTS returned live partials and audio, seven follow-up chat turns returned audio without provider errors, and interrupt/new-turn playback data contained no cancelled response chunks. Physical microphone/speaker/camera and RPi hardware were not part of these Windows API tests.

## v2026.12.19.10 — 2026-12-19

- Added the reported headache/medicine transcript as a regression scenario. A general “which medicine?” question keeps the headache context instead of switching to the generic registry message.
- Recognize reported relative onset such as morning/yesterday separately from numeric duration; do not ask the onset question again after it was supplied.
- Unrecognized names such as the supplied “Prostomol” remain unverified. Ask for the exact package name or active ingredient; do not autocorrect to another medicine or endorse it. A subsequent dose question retains clarification.
- Keep onset and unverified-name state available to RAG, preserve emergency precedence and leave the patient's existing queue unchanged.
- Added tests for the original chat, TTS text, known-name clarification, relative onset, emergency precedence and non-medicine drink requests.
- All 145 Python tests passed. The three-step scenario returned Fotima audio without provider errors; physical microphone/speaker playback was not part of that test.

## v2026.12.19.9 — 2026-12-19

- Added conditional local RAG: lexical/BM25 ranking of current hospital rules, public doctor data, map-derived directions and source-linked medical reference cards. No embedding downloads or new service dependencies.
- Replaced the full duplicated doctor-directory prompt with up to four relevant complete chunks in a bounded 6,500-character context. Unrelated questions skip retrieval; follow-ups can refer to the last doctor or medical topic.
- Queue context is read-only, current-patient-only and field-whitelisted. Emergency, registration confirmation and queue writes retain deterministic application guards.
- Added source cards for generated answers, including internal hospital-rule titles and existing official reference links. Missing facts are explicitly marked; the medical reference remains not clinician-reviewed.
- Verified actual Qwen + Fotima replies for consent and unknown photo-retention questions; unrelated arithmetic skipped RAG. No provider errors. Physical microphone/speaker playback and RPi hardware were not tested in this synthetic chat check.
- Passed 135 Python tests, 12 JavaScript tests, source-card rendering/escaping and responsive layout checks.

## v2026.12.19.8 — 2026-12-19

- Added a Qwen3.7 Flash preset and configurable OpenRouter output limit, history turns and reasoning toggle. Current private setup selects `qwen/qwen3.7-flash`, 256 output tokens, four recent turns and reasoning disabled. The public default remains `openrouter/free` unless a paid model is explicitly selected.
- Bound prior history by complete user turns and 12,000 characters; preserve system instructions, current input and current tool results. These are history controls, not a guaranteed total input-token or monthly spend cap.
- Fixed read-only registration/booking checks accidentally advancing nested headache context; the duration answer now asks the next symptom question exactly once.
- Verified Qwen STT/LLM/TTS API round-trip and real RoboMed synthetic voice flow: eight partials, final text, Qwen reply and 663,552 Fotima PCM bytes at 22,050 Hz, without errors. Physical microphone/speaker and RPi hardware remain unverified.
- Provider model pricing and reasoning support were checked against OpenRouter. Current key has a $2 non-resetting cap; no account budget settings were changed. UzVoice charges are separate.
- Passed 125 Python tests, 12 JavaScript tests, provider/economy setting save/load checks and responsive layouts. Live headache follow-up text and Fotima audio were verified after restarting the app.

## v2026.12.19.7 — 2026-12-19

- Fixed repeated headache-onset questions: reported duration is kept in each chat's context, acknowledged, and followed by a different question.
- Supports short duration answers, numeric/spoken Uzbek numbers, and duration included in the first complaint. Headache red flags in subsequent turns retain emergency precedence; duration alone does not book a queue or prescribe medicine.
- Added regression coverage for the reported transcript, context isolation and the actual text sent to TTS.
- Added complete RPi 5 installation, provider setup, private key entry, API checks, startup and optional login-service commands for UzVoiceLab/OpenRouter/Fotima.

## v2026.12.19.6 — 2026-12-19

- Added independent STT, TTS and LLM selectors to Settings. LLM choices are OpenRouter, DeepSeek and OpenAI; speech choices retain UzVoice/Fotima and Yandex paths.
- Added explicit OpenRouter credentials/model configuration, defaulting to `openrouter/free`. Provider selection and key changes refresh the next chat turn while preserving history; a missing selected key never silently uses a saved DeepSeek key.
- Updated the cloud launcher, private key configurator and API test to honor selected providers. Error reporting and key redaction cover OpenRouter too.
- Real API round-trip passed for UzVoice STT, OpenRouter and Fotima TTS. The real RoboMed WebSocket then recognized a synthetic spoken question (eight partials), received an Uzbek OpenRouter reply and returned 489,984 PCM bytes at 22,050 Hz with no errors.
- Three dropdown save/load checks and responsive layouts passed. Microphone, physical speaker playback and Raspberry Pi hardware were not part of the synthetic voice test.
- Passed 116 Python tests and 12 JavaScript tests. API keys and private voice reports remain outside Git.

## v2026.12.19.5 — 2026-12-19

- Refresh changed cloud LLM keys and models in an open chat on its next turn, preserving conversation history and releasing the old client.
- Report DeepSeek 401 (key), 402 (balance) and 429 (rate limit) clearly without exposing provider response bodies. Fotima explains conversation unavailability while hospital directions remain available.
- A replacement key was saved privately and accepted by the official model-list API. The account balance endpoint reported unavailable; real chat completions returned 402. Full conversation remains blocked by account funding.
- Verified synthetic audio through RoboMed: UzVoice emitted seven partials and a final, the app reported DeepSeek 402, and Fotima returned 374,388 PCM bytes at 22,050 Hz. This verifies the failure path, not a successful DeepSeek conversation.
- Passed 110 Python tests, 12 JavaScript tests and responsive layout checks. No keys or private probe outputs are included in Git.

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
