# UzMAX — Hospital Assistant Robot

**[Do‘ppi: uzun bog‘ichlarsiz ustki bezak va mos qora asoslar — STL](cad/doppi-no-bridges/README_UZ.md)**

[Oldingi bitta yassi oq yoyilma — STL](cad/doppi-flat/README_UZ.md)

[Do‘ppiga mos egri shakldagi bitta oq karkas — STL](cad/doppi-one-piece/README_UZ.md)

[Avvalgi 128 bo‘lakli do‘ppi STL to‘plami](cad/doppi-glue/README_UZ.md)

## Raspberry Pi 5 — Yandex STT/TTS + OpenRouter

**[Yandex ovozi + OpenRouter: sozlash, RPi buyruqlari va suhbat sinovlari](docs/YANDEX_OPENROUTER_CHAT_UZ.md)**

**[API rejimini o‘rnatish va kalitlarni sozlash](docs/RPI5_CLOUD_UZ.md)**

**[RPi 5: UzVoiceLab + OpenRouter + Fotima — barcha buyruqlar](docs/RPI5_UZVOICE_OPENROUTER_INSTALL_UZ.md)**

[Qwen3.7 Flash — tejamkor sozlama va byudjet hisobi](docs/OPENROUTER_ECONOMY_UZ.md)

[Vaziyatga qarab lokal RAG — baza va manbalarga tayangan javoblar](docs/CONTEXTUAL_RAG_UZ.md)

**[Barcha RoboMed API’lari — 50 HTTP endpoint, 2 WebSocket va tashqi xizmatlar](docs/ROBOMED_API_UZ.md)** · [Swagger (lokal)](http://127.0.0.1:1324/docs) · [OpenAPI JSON](docs/api/robomed-openapi.json)

[UzVoiceLab STT + Fotima hamshira TTS sozlash](docs/UZVOICE_STT_UZ.md) · [Qo‘l qaltirashini tekshirish](docs/HAND_TREMOR_UZ.md) · [Versiyalar](CHANGELOG.md)

```bash
cd ~/robomed
git pull --ff-only
bash INSTALL_RPI5_CLOUD.sh
if [ ! -f uzmax_server/.env ]; then cp deploy/cloud/cloud.example.env uzmax_server/.env; fi
.venv/bin/python deploy/cloud/configure.py
bash START_RPI5_CLOUD.sh --test-api
bash START_RPI5_CLOUD.sh
```

Settings’da Yandex STT va TTS, OpenRouter hamda Gemini kalitlari sozlanadi. Mavjud o‘rnatmani yangilash uchun serverni to‘xtating va Pi terminalida `cd ~/robomed && git pull --ff-only origin main && bash START_RPI5_CLOUD.sh` buyrug‘ini bajaring. [RoboMed](http://127.0.0.1:1324/) oynasini yangilang.

## Raspberry Pi 5 — to‘liq lokal versiya

**[O‘zbekcha o‘rnatish yo‘riqnomasi va apparat sozlamalari](docs/RPI5_INSTALL_UZ.md)**

Raspberry Pi 5 **8 GB+**, Raspberry Pi OS **Bookworm yoki Trixie 64-bit**, faol sovutish. Trixie Python 3.13 bo‘lsa, installer ilova uchun alohida Python 3.11 yaratadi. Uzbek/Russian/English STT + TTS va LLM qurilmada ishlaydi; API kaliti kerak emas. Birinchi o‘rnatishda internet kerak. **Built with Llama.**

```bash
sudo apt update
sudo apt install -y git
git clone https://github.com/Albeerte/uzmax_new.git ~/robomed
cd ~/robomed
bash INSTALL_RPI5.sh
# Qayta login/reboot qiling, so‘ng:
bash START_RPI5.sh
```

Pi’ning o‘zidagi Chromium’da **http://127.0.0.1:1324/** ni oching. [Lokal versiya tafsilotlari](deploy/offline/README.md). Modellar bir marta yuklanadi, konvertatsiyalangan og‘irliklar GitHub Release’dan nazorat summasi bilan olinadi. Pi’da real apparat sinovi hali bajarilmagan; HAT tezlashtirish ixtiyoriy va CPU yo‘li mavjud. Tizim Python’i almashtirilmaydi; dastur `.venv/bin/python` orqali ishga tushadi.

[12 servo — ESP32 USB orqali Pi 5’dan boshqarish](hand/README_UZ.md): yangi HAND v2 firmware, ARM/STOP, parallel silliq harakat va aloqa watchdog’i.

Quyidagi API kalitlari bilan sozlash bo‘limlari alohida **cloud rejimi** uchun.

UzMAX is a hospital reception robot for an infectious-diseases clinic. A single
FastAPI server combines:

- **Voice assistant** — Yandex SpeechKit speech-to-text / text-to-speech with an
  LLM (DeepSeek, OpenAI or Gemini) speaking Uzbek, Russian and English.
- **Face ID** — InsightFace detection + ArcFace embeddings stored in a local
  Qdrant vector database, so returning patients are recognized automatically.
- **Patient check-in** — registration by voice, thermal screening (MLX90640),
  routing to the right doctor and a doctor queue.
- **Robot control** — ESP32 boards for the hands, head and wheels over USB serial,
  with firmware compile/upload from the web UI.

## Requirements

- Windows 10/11 (Linux works for the server; serial port names differ)
- Python 3.11
- A webcam, and optionally an MLX90640 thermal camera and the ESP32 boards
- API keys: Yandex Cloud (SpeechKit) and one LLM provider

## Setup

```bash
python -m venv .venv
```

```bash
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Create `uzmax_server/.env` (it is git-ignored — never commit keys):

```ini
YANDEX_API_KEY=...
YANDEX_CATALOG_ID=...
DEEPSEEK_API_KEY=...        # or OPENAI_API_KEY / GEMINI_API_KEY
FACE_EMBED_MODEL=buffalo_s
FACE_MATCH_THRESHOLD=0.45
FACE_MATCH_MIN_CONFIDENCE=0.45
```

## Run

From the repository root:

```bash
.\.venv\Scripts\python.exe uzmax_server/main.py
```

Open <http://127.0.0.1:5000/>. The server listens on `0.0.0.0:5000`, so other
devices on the same network can use `http://SERVER_IP:5000/`.

On first start InsightFace downloads the `buffalo_s` model (~125 MB) into
`uzmax_server/data/insightface/`.

### Anonymous public link on port 1324

```powershell
.\scripts\start-public.ps1 -Port 1324 -CloudflaredPath "C:\path\to\cloudflared.exe"
```

This starts the server on `0.0.0.0:1324` and creates a temporary HTTPS
Cloudflare link without a login or password. The computer and both background
processes must stay running. The URL and process IDs are in
`.runtime/public-state.json`; logs are in the same ignored directory.

The public entry point keeps settings/API keys, patient lists/photos, firmware,
deletion and physical robot controls local-only. Queue lists expose anonymous
numbers and wait estimates, not patient names, phones or complaints. Camera,
chat and patient check-in remain available; public AI use can consume configured
provider credits. Use `http://127.0.0.1:1324/` on the server computer for local
administration. Forwarded requests never receive local-operator access.

### Pair a remote camera with the running local kiosk

Run RoboMed on loopback port 1324 with the public access wrapper. Point the HTTPS
tunnel at loopback port 1327 only. Keep port 1329 on the robot computer.
With the cloud dependencies installed, run the following from the repository root.

```sh
python -m pip install "qrcode>=8,<9"
python deploy/cloud/paired_camera.py --origin https://your-tunnel.example
```

On the robot computer open http://127.0.0.1:1329/ and scan the QR code on a
trusted device or click the link there. Each code works once for 10 minutes.
Tap **Ulanish**, then **Camera · Face ID → Enable** and allow the browser camera.
The device uses the robot server's regular registration, check-in and chat.
Enabling the camera sends face images to the robot and can create local records.
Only use it with consent. A recognized face can trigger check-in.
**Uzish** disconnects the browser. Pairing expires after eight hours or on gateway restart.

Unpaired access is closed by default. Optionally pass `--demo 1328` for a separate
guest server with isolated data and restricted chat. Never use the kiosk as the demo.
Patient lists, settings, thermal hardware, reset and robot commands stay local.

### Raspberry Pi desktop icon

Use Raspberry Pi OS 64-bit. Install once:

```bash
bash scripts/rpi/install-desktop.sh
```

This adds a **RoboMed** icon to the desktop and the app menu. Double-clicking it
starts the server (if it is not running), then opens the UI full-screen in
Chromium with camera and microphone access allowed. Server output goes to
`~/robomed-server.log`. Press `F11` to leave full-screen.

## Configuration

Settings supports Yandex, OpenRouter and Gemini. Legacy providers require manual configuration in `uzmax_server/.env`.

| Key | Default | Purpose |
|---|---|---|
| `YANDEX_API_KEY`, `YANDEX_CATALOG_ID` | — | Yandex SpeechKit STT/TTS |
| `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` / `GEMINI_API_KEY` | — | LLM provider (first one set wins, in that order) |
| `DEEPSEEK_MODEL`, `OPENAI_MODEL` | `deepseek-flash`, `gpt-4o-mini` | LLM model |
| `STT_PROVIDER` | `yandex` | `yandex`, `yandex_stream` (live partials) or Whisper |
| `YANDEX_TTS_VOICE_UZ` / `_RU` / `_EN` | `yulduz` / `yulduz_ru` / `john` | TTS voices |
| `YANDEX_TTS_SPEED` | `1.1` | TTS speed |
| `FACE_EMBED_MODEL` | `buffalo_s` | InsightFace model pack |
| `FACE_EMBED_DET_SIZE` | `640,640` | Detector input size |
| `FACE_DET_THRESH` | `0.5` | Minimum face detection confidence |
| `FACE_MATCH_THRESHOLD` | `0.45` | Minimum ArcFace cosine similarity for a match |
| `FACE_MATCH_MARGIN` | `0.04` | Required lead over the next *different* person |
| `SIMPLE_FACE_MODE` | `true` | Register from one good frame instead of `FACE_MIN_SAMPLES` |
| `FACE_MIN_SAMPLES` | `3` | Frames collected before registering (when simple mode is off) |
| `FACE_MIN_WIDTH_PX` | `90` | Minimum face width in pixels |
| `FACE_MIN_BLUR_VAR` | `0` (off) | Minimum sharpness; raise it to reject blurry frames |
| `ARDUINO_CLI_PATH`, `ESP32_FQBN` | — | Firmware compile/upload |

## How face recognition works

1. The browser sends camera frames to `/api/faces/detect` (fast box drawing) and
   `/api/faces/identify-local`.
2. Faces are detected with **InsightFace SCRFD**. OpenCV Haar cascades are used
   only if InsightFace is unavailable.
3. The largest face passes a size check, is cropped and turned
   into a 512-dim **ArcFace** embedding.
4. The embedding is compared with Qdrant and `registry.json`. A match needs a
   score ≥ `FACE_MATCH_THRESHOLD` and a margin over the next person with a
   different name.
5. Unknown faces are registered after the patient says and confirms their name.
   If the face (or the same name with a similar face) already exists, the new
   sample is added to the existing patient instead of creating a duplicate.

Each stored embedding is tagged with the model that produced it
(`embed_model`). If the model changes, embeddings are re-computed from the saved
photos at startup.

Face data lives in `uzmax_server/data/` (git-ignored):

- `faces/qdrant/` — vector database
- `register_faces/registry.json` + `<person_id>.jpg` — registered patients
- `doctor_queue.json`, `hospital_robot.db` — queue and visits

The red **Reset** button in the Face ID panel (`POST /api/faces/reset`) wipes
all face data.

## Main API

| Endpoint | Description |
|---|---|
| `GET /` | Web UI |
| `GET /health` | Health check |
| `WS /ws/chat` | Voice/chat session (STT, LLM, TTS, registration) |
| `POST /api/faces/detect` | Fast face boxes |
| `POST /api/faces/identify-local` | Detect + identify faces |
| `POST /api/faces/reset` | Delete all face data |
| `GET /api/patients/full` | Patients with photos, queue and visits |
| `POST /api/patients`, `PUT/DELETE /api/patients/{id}` | Manage patients |
| `GET /api/doctor/directory`, `GET /api/doctor/queue` | Doctors and queue |
| `POST /api/doctor/route` | Pick a doctor from symptoms |
| `GET /api/thermal`, `WS /ws/thermal` | Thermal camera |
| `GET /api/ports`, `POST /api/connect`, `POST /api/auto-connect` | Serial connection to the ESP32 boards |
| `POST /api/hand/move`, `/api/head/command`, `/api/move/command` | Robot control |
| `POST /api/firmware/compile`, `/api/firmware/upload` | ESP32 firmware |

## ESP32 serial protocol

```text
Hand:  R 1 90 | L 6 120                         (side, servo, angle)
Head:  HEAD LEFT 15 | HEAD RIGHT 15 | HEAD CENTER | HEAD SERVO 90
       HEAD LED 255 0 0 | HEAD LED_OFF | HEAD RAINBOW
Move:  MOVE FWD 150 | MOVE BACK 150 | MOVE LEFT 120 | MOVE RIGHT 120 | MOVE STOP
```

## Tests

```bash
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

```bash
node --test tests/face_session.test.cjs
```

## Project layout

```text
uzmax_server/
  main.py              FastAPI server (voice, Face ID, patients, robot, thermal)
  hospital_robot.py    Patient intake and visits (SQLite)
  thermal.py           MLX90640 thermal camera
  agent/
    face_encoder.py    InsightFace detection + embeddings
    face_store.py      Qdrant face vector store
    llm.py             LLM client (DeepSeek / OpenAI / Gemini / YandexGPT)
    speech_to_text.py  Yandex / Whisper STT
    text_to_speech.py  Yandex TTS
  static/index.html    Web UI
hand/ head/ movements/ ESP32 firmware sketches
firmware_versions/     Firmware version metadata
docs/                  Design notes
tests/                 Python and Node tests
```

## Fully local Pi 5 and Jetson editions

Offline deployment profiles, model preparation, device installers and local voice tests are in [deploy/offline/README.md](deploy/offline/README.md). The Pi profile uses Alloma 1B on CPU with an optional Hailo STT adapter. The Jetson profile uses Alloma 3B and CUDA inference. Both use an Uzbek-trained Whisper model, local multilingual STT, Ovoz Uzbek TTS and Piper Russian/English TTS.

Prepared device ZIPs include versioned local model files. After the initial Linux installation, runtime uses local files and loopback inference endpoints. Target profiles assume 8 GB RAM. Hardware acceleration and live microphone checks remain to be performed on the devices.
