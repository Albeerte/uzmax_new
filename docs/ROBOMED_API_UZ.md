# RoboMed API qo‘llanmasi

Asosiy manzil: **http://127.0.0.1:1324**. Joriy asosiy ilovada **50 ta HTTP operatsiya va 2 ta WebSocket** mavjud. Ro‘yxat serverning haqiqiy OpenAPI sxemasidan chiqarilgan. Port o‘zgarsa misollardagi bazaviy manzilni almashtiring.

- [Interaktiv Swagger](http://127.0.0.1:1324/docs)
- [ReDoc](http://127.0.0.1:1324/redoc)
- [Jonli OpenAPI JSON](http://127.0.0.1:1324/openapi.json)
- [OpenAPI nusxasi](api/robomed-openapi.json), [HTTP va WebSocket katalogi](api/robomed-api-catalog.json)

JSON so‘rovlarda `Content-Type: application/json` ishlatiladi. Ko‘p endpointlar oddiy `dict` qabul qiladi: ularning maydonlari Swagger’da batafsil cheklanmagan, quyidagi jadval va misollarni ham o‘qing. Ayrim amaliy xatolar `200` va `ok:false` orqali qaytadi; faqat HTTP status bilan cheklanmang. Noto‘g‘ri FastAPI parametrlarida `422`, kiritish tekshiruvida ko‘pincha `400`, topilmagan yozuvda `404` qaytadi.

Jadvaldagi **Ochiq/Operator** belgisi `public_access.py` orqali ishga tushirilgan ommaviy kirish nuqtasiga tegishli. Asosiy lokal server alohida API token talab qilmaydi. Operator endpointlari sozlamalar, maxfiy kalitlar, bemor ma’lumotlari, qurilmalar yoki firmware bilan ishlaydi. `/api/settings` javobini ommaga bermang. Robot boshqaruv buyruqlari real apparatga yuboriladi; quyidagi o‘qish misollari apparatni harakatlantirmaydi.

## Shifoxona va navbat

| Endpoint | Parametrlar | Vazifasi | Ommaviy kirish |
|---|---|---|---|
| `GET /api/hospital` | — | Shifoxona, xonalar, xarita va manbali ma’lumotnomalar. | Ochiq |
| `GET /api/hospital/route` | doctor_id (query, default=1); accessible (query, default=True); lang (query, default=uz-UZ) | Xonagacha yo‘lni hisoblaydi; navbat yaratmaydi. | Ochiq |
| `GET /api/medicines` | search (query, default=); page (query, default=1) | Rasmiy dori reyestrida nom/faol modda bo‘yicha qidiradi. | Ochiq |
| `PUT /api/settings/hospital` | JSON: GET /api/hospital javobidagi hospital obyekti to‘liq | To‘liq shifoxona konfiguratsiyasini lokal saqlaydi. | Operator |
| `GET /api/doctor/directory` | — | Shifokorlar, mutaxassislik, xona, qavat va kiritilgan telefonlar. | Ochiq |
| `GET /api/doctor/queue` | — | Navbat va taxminiy kutish; bemorlarni o‘zgartirmaydi. | Ochiq |
| `PATCH /api/doctor/queue/{queue_id}` | queue_id (path); JSON: status: waiting/called/done/cancelled | Navbat holatini waiting/called/done/cancelled qilib yangilaydi. | Operator |
| `POST /api/doctor/route` | JSON: patient_message (yoki message), person? yoki patient_name?/patient_phone?, lang? | Shikoyatga qarab yo‘naltiradi va navbatga YOZADI. Faqat yo‘l so‘rash uchun /api/hospital/route ishlating. | Ochiq |

## Bemor va yuz tanish

| Endpoint | Parametrlar | Vazifasi | Ommaviy kirish |
|---|---|---|---|
| `POST /api/faces/reset` | — | Yuz tanish ma’lumotlarini tozalash; qaytarilmas o‘chirish bo‘lishi mumkin. | Operator |
| `POST /api/faces` | JSON: image (base64) | Kadrni saqlash. | Operator |
| `POST /api/faces/detect` | JSON: image (base64) | Kadrda yuzni tezkor aniqlash; quti va sifat holati. | Ochiq |
| `POST /api/faces/identify-local` | JSON: faces: [{image, selected_face?}] | Kadrdagi yuzni lokal bazadan tanish; yangi yuz uchun pending ma’lumoti. | Ochiq |
| `POST /api/faces/identify` | JSON: faces: [{image, selected_face?}] | Lokal tanish endpointining moslik yo‘li. | Ochiq |
| `GET /api/patients/full` | — | Bemorlar kartalari va ulangan ma’lumotlar. | Operator |
| `POST /api/patients` | JSON: full_name yoki first_name/last_name; phone?, age?, notes?, metadata?, image? | Yangi bemor kartasi. | Operator |
| `PUT /api/patients/{person_id}` | person_id (path); JSON: Yangilanadigan ism/metadata/image maydonlari | Bemor kartasini yangilash yoki o‘chirish. | Operator |
| `DELETE /api/patients/{person_id}` | person_id (path) | Bemor kartasini yangilash yoki o‘chirish. | Operator |
| `GET /api/patients/image` | path (query) | Ruxsat etilgan katalogdagi bemor suratini olish. | Operator |

## Robot va serial

| Endpoint | Parametrlar | Vazifasi | Ommaviy kirish |
|---|---|---|---|
| `GET /api/ports` | — | USB/serial portlarni ko‘rsatish. | Operator |
| `POST /api/connect` | JSON: device, port | hand/head/move qurilmasiga serial ulanish. | Operator |
| `POST /api/auto-connect` | — | Serial qurilmalarni avtomatik izlab ulanish. | Operator |
| `POST /api/disconnect` | JSON: device | Serial ulanishni yopish. | Operator |
| `GET /api/robot/status` | — | hand/head/move ulanish holati. | Operator |
| `POST /api/hand/move` | JSON: hand (R/L), servo (1..6), angle | Bitta qo‘l servosiga burchak buyrug‘i. | Operator |
| `GET /api/hand/status` | — | ESP32 qo‘l firmware holatini so‘rash. | Operator |
| `POST /api/hand/pose` | JSON: angles (12 butun son), duration_ms (20..60000) | R1..R6,L1..L6 tartibida 12 servo burchagi va davomiylik. | Operator |
| `POST /api/hand/command` | JSON: command | Qo‘l ARM/STOP/ESTOP/DISARM/HOME/STATUS/SPEED buyrug‘i. | Operator |
| `POST /api/head/command` | JSON: command | Bosh servo va LED buyruqlari. | Operator |
| `POST /api/move/command` | JSON: command | Harakat drayveri buyruqlari; jismoniy harakatga olib kelishi mumkin. | Operator |
| `POST /api/raw` | JSON: device, command | Tanlangan serial qurilmaga xom buyruq. | Operator |

## Firmware

| Endpoint | Parametrlar | Vazifasi | Ommaviy kirish |
|---|---|---|---|
| `GET /api/firmware/sketches` | — | Firmware manbalari va mavjud nashrlar. | Operator |
| `GET /api/firmware/versions` | target (query, default=move) | Firmware versiyalarini olish yoki yangi kodni saqlash. | Operator |
| `POST /api/firmware/versions` | JSON: target, code, name?, fqbn?, notes? | Firmware versiyalarini olish yoki yangi kodni saqlash. | Operator |
| `GET /api/firmware/download` | target (query, default=move); version_id (query, default=latest) | Tanlangan firmware manbasini yuklab olish. | Operator |
| `POST /api/firmware/compile` | JSON: target, code, fqbn? | Arduino CLI bilan firmware kompilyatsiyasi. | Operator |
| `POST /api/firmware/upload` | JSON: target, port, code, fqbn? | Tanlangan ESP32 ga firmware yozish. | Operator |

## Termal kamera

| Endpoint | Parametrlar | Vazifasi | Ommaviy kirish |
|---|---|---|---|
| `GET /api/thermal` | — | So‘nggi MLX90640 harorat kadri. | Ochiq |
| `GET /api/thermal/state` | — | Termal o‘qish holatini olish yoki yoqish/o‘chirish. | Ochiq |
| `POST /api/thermal/state` | JSON: enabled (boolean) | Termal o‘qish holatini olish yoki yoqish/o‘chirish. | Operator |
| `POST /api/thermal/push` | JSON: frame (768 son), source? | RPi agentidan 32×24 = 768 qiymatli termal kadr qabul qilish. | Operator |

## Server va sozlamalar

| Endpoint | Parametrlar | Vazifasi | Ommaviy kirish |
|---|---|---|---|
| `GET /api/settings` | — | API kalitlari va boshqa .env sozlamalarini o‘qish yoki saqlash. Javob maxfiy qiymatlar saqlashi mumkin. | Operator |
| `POST /api/settings` | JSON: settings obyekti yoki to‘g‘ridan-to‘g‘ri sozlamalar | API kalitlari va boshqa .env sozlamalarini o‘qish yoki saqlash. Javob maxfiy qiymatlar saqlashi mumkin. | Operator |
| `GET /api/yandex/speech-test` | — | Haqiqiy Yandex STT/TTS sinovi; xizmat API so‘rovlarini bajaradi. | Operator |
| `GET /health` | — | Server ishlayotganini tekshirish. | Ochiq |
| `GET /api/local/status` | — | Lokal nutq/suhbat profili holati. | Operator |
| `GET /` | — | RoboMed veb interfeysi. | Ochiq |

## Eski chatbot interfeyslari

| Endpoint | Parametrlar | Vazifasi | Ommaviy kirish |
|---|---|---|---|
| `POST /camera/check` | JSON: session_id?, camera_index? | Eski alohida chatbot moduli: server kamerasi bilan yuz tekshirish. | Operator |
| `POST /chat` | JSON: session_id?, message | Eski alohida chatbot holat mashinasi; asosiy ovozli chat WS /ws/chat da. | Operator |
| `GET /patients` | — | Eski chatbot SQLite bemorlar ro‘yxati; /api/patients/full dan alohida. | Operator |
| `GET /visits` | — | Eski chatbot SQLite tashriflari; asosiy navbatdan alohida. | Operator |

## O‘qish uchun misollar

Python:

```python
import requests

base = "http://127.0.0.1:1324"
doctors = requests.get(base + "/api/doctor/directory", timeout=10).json()
route = requests.get(base + "/api/hospital/route", params={
    "doctor_id": 7, "accessible": True, "lang": "uz-UZ"
}, timeout=10).json()
if route.get("ok"):
    for index, step in enumerate(route["route"]["instructions"], 1):
        print(index, step)
drugs = requests.get(base + "/api/medicines", params={
    "search": "paratsetamol", "page": 1
}, timeout=20).json()
```

Terminal:

```bash
curl http://127.0.0.1:1324/health
curl "http://127.0.0.1:1324/api/hospital/route?doctor_id=7&accessible=true&lang=uz-UZ"
curl "http://127.0.0.1:1324/api/medicines?search=paratsetamol&page=1"
curl http://127.0.0.1:1324/api/doctor/queue
```

`GET /api/hospital/route` faqat yo‘l beradi. `POST /api/doctor/route` esa navbat yozuvini ham yaratadi — nomlari o‘xshash bo‘lsa ham ta’siri farq qiladi. Asosiy chatda yo‘l savollari navbat yaratmaydi; bemor yozilishni aniq so‘rashi kerak.

## WS /ws/chat — asosiy suhbat va ovoz API

Manzil: **ws://127.0.0.1:1324/ws/chat**. Har ulanish alohida suhbat kontekstini saqlaydi. HTTP OpenAPI sxemasi WebSocket xabarlarini tasvirlamaydi; ular quyida berilgan.

Brauzer JavaScript misoli:

```javascript
const socket = new WebSocket("ws://127.0.0.1:1324/ws/chat");
socket.onopen = () => {
  socket.send(JSON.stringify({type: "set_language", lang: "uz-UZ"}));
  socket.send(JSON.stringify({type: "set_settings", live_mode: true, allow_interrupt: false}));
  socket.send(JSON.stringify({type: "text_message", text: "Nevrologga boradigan yo‘lni ayting"}));
};
socket.onmessage = ({data}) => {
  const message = JSON.parse(data);
  if (message.type === "llm_done") console.log(message.text);
  if (message.type === "hospital_guidance") console.log(message.guidance.route);
  if (message.type === "chat_error") console.error(message.message);
};
```

### Mijozdan serverga

| Xabar | JSON / ma’lumot |
|---|---|
| `set_language` | `{"type":"set_language","lang":"uz-UZ"}`; tillar: uz-UZ, ru-RU, en-US |
| `set_settings` | `{"type":"set_settings","live_mode":true,"allow_interrupt":false}` |
| `text_message` | `{"type":"text_message","text":"305-xonaga yo‘lni ko‘rsating"}` |
| `start_speech` | `{"type":"start_speech"}`; keyin binary PCM bloklar |
| Audio binary | PCM signed 16-bit little endian, 16 kHz, mono; WAV/MP3 konteyner emas |
| `end_speech` | `{"type":"end_speech"}` — gap tugadi, final STT va javob |
| `interrupt` | `{"type":"interrupt"}` — faol javobni to‘xtatish |
| `start_registration` | `{"type":"start_registration"}` — boshqa bemor uchun yangi suhbat |
| `cancel_registration` | `{"type":"cancel_registration"}` |
| `person_left` | `{"type":"person_left"}` — bemor kontekstini tozalash |
| `face_identity` | `person` yoki `pending_registration`, zarur bo‘lsa `registration_id`, `thermal`; yuz aniqlash javobidan olinadi |

Ro‘yxatdan o‘tish paytida `face_identity.registration_id` serverning `registration_started` xabaridagi IDga mos bo‘lsin. Ro‘yxatdan o‘tgan bemor IDsi haqiqiy saqlangan bazadan tekshiriladi.

### Serverdan mijozga

| Xabar | Muhim maydonlar |
|---|---|
| `stt_ready` | Audio qabul qilish tayyor |
| `stt_partial` | `text` — gap davomida taxminiy matn |
| `stt_final` | `text` — yakuniy tanilgan nutq |
| `stt_empty` | Nutq aniqlanmadi |
| `response_started` | `response_id`, `tts_provider`, `tts_voice`, `llm_provider` |
| `hospital_guidance` | `response_id`, `guidance`: intent, reply, route?, doctor?, sources, is_demo |
| `llm_partial` | `response_id`, `text` — javob matni bo‘lagi |
| `llm_done` | `response_id`, `text` — to‘liq javob |
| `tts_chunk` | `response_id`, `audio` (base64 PCM16 LE mono), `sample_rate`, `encoding:"linear16"` |
| `tts_end` | `response_id` — audio oqimi tugadi |
| `ready_to_listen` | Live rejimda keyingi gapni boshlash mumkin |
| `interrupt` | Avvalgi audio/matn oqimini bekor qiling |
| `registration_started` | `registration_id` |
| `registration_cancelled` | Ro‘yxatga olish tugatildi |
| `patient_registered` | `person`, `queue` |
| `queue_updated` | `queue` |
| `chat_error` | `message`; LLM xatosida `provider`, `status_code` yoki konfiguratsiya `code` |
| `rag_context` | `response_id`, `used`, `reason`, `documents` (`id`, `kind`, `title`). AI javobiga kerak bo‘lganda lokal qidiruv natijasi metama’lumoti. |

`response_id` mos kelmagan eski audio/matnni ijro qilmang. `llm_done` kelishi audio ham tugaganini bildirmaydi — `tts_end` va ijro tugashini kuting. Audio tezligini `sample_rate` dan oling: bulutda odatda 48000, lokal profilda 24000 bo‘lishi mumkin. `tts_text` uchun eski mijoz kodi bor, ammo joriy server bu xabarni yubormaydi.

## WS /ws/thermal — termal oqim

Manzil: **ws://127.0.0.1:1324/ws/thermal**. Server taxminan har 250 ms da JSON yuboradi. Mijozdan buyruq talab qilinmaydi.

Ulanganida `ok`, `frame` (768 son), `rows`, `cols`, `min`, `max`, `avg`, `center` kabi maydonlar keladi. Sensor yo‘q yoki o‘chiq bo‘lsa `ok:false` va sabab qaytadi. Bu skrining ma’lumoti, tashxis emas.

## Tashqi API xizmatlari

| Xizmat | Manzil / usul | RoboMed sozlamasi | Rasmiy yo‘riqnoma |
|---|---|---|---|
| Yandex jonli STT v3 | `stt.api.cloud.yandex.net:443`; gRPC `speechkit.stt.v3.Recognizer/RecognizeStreaming` | `YANDEX_API_KEY`, `STT_PROVIDER=yandex_stream` | [STT va oqim](https://aistudio.yandex.ru/en/docs/speechkit/stt/streaming) |
| UzVoiceLab jonli STT | `wss://xabarnavis.uz/uzvoicelab/api/v1/realtime`; final HTTP `POST /realtime/stt` | `UZVOICE_API_KEY`, `STT_PROVIDER=uzvoice`; 16 kHz PCM16, Uzbek | [RoboMed ulanish yo‘riqnomasi](UZVOICE_STT_UZ.md) |
| UzVoiceLab Fotima hamshira TTS | Xuddi shu WSS; `tts` → `tts.start` + binary PCM + `tts.end`; HTTP `POST /realtime/tts` → WAV | `UZVOICE_API_KEY`, `TTS_PROVIDER=uzvoice`; 22 050 Hz mono PCM16, Uzbek | [Fotima sozlash](UZVOICE_STT_UZ.md) |
| Yandex STT zaxira REST | `POST https://stt.api.cloud.yandex.net/speech/v1/stt:recognize` | Xuddi shu kalit; LPCM audio | [STT](https://aistudio.yandex.ru/en/docs/speechkit/stt/) |
| Yandex TTS v3 | `tts.api.cloud.yandex.net:443`; gRPC `speechkit.tts.v3.Synthesizer/StreamSynthesis` | `YANDEX_API_KEY`, `YANDEX_TTS_VOICE_UZ`, `YANDEX_TTS_SPEED` | [TTS](https://aistudio.yandex.ru/en/docs/speechkit/tts/) |
| DeepSeek suhbat | `POST https://api.deepseek.com/chat/completions` | `DEEPSEEK_API_KEY`, `DEEPSEEK_BASE_URL`, `DEEPSEEK_MODEL=deepseek-flash` | [Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/) |
| OpenRouter suhbat | `POST https://openrouter.ai/api/v1/chat/completions` | `LLM_PROVIDER=openrouter`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL=openrouter/free` | [OpenRouter docs](https://openrouter.ai/docs/quickstart) |
| O‘zbekiston dori reyestri | `GET https://back.uzpharm-control.uz/api/v1/drug-registration-certificates/?search=...&page=1` | Kalit talab qilinmaydigan ochiq qidiruv; RoboMed `/api/medicines` orqali murojaat qiladi | [Rasmiy reyestr](https://uzpharm-control.uz/registry/drugs) |

Yandex gRPC metadata: `authorization: Api-Key <YANDEX_API_KEY>`. DeepSeek: `Authorization: Bearer <DEEPSEEK_API_KEY>`. Haqiqiy kalitlar bu hujjatga yoki JSON sxemasiga kiritilmagan. Kalit olish: [Yandex Cloud konsoli](https://console.yandex.cloud/), [DeepSeek API Keys](https://platform.deepseek.com/api_keys).

Bulut profilida STT, TTS va LLM Settings’da mustaqil tanlanadi. Ikkala speech provider `uzvoice` bo‘lsa nutq uchun UzVoice kaliti yetarli; suhbat uchun tanlangan OpenRouter, DeepSeek yoki OpenAI kaliti kerak. Ruscha/inglizcha Yandex yo‘li Yandex kalitini ham talab qiladi. `openrouter/free` bepul modellarni tanlaydi; pullik modelga avtomatik o‘tilmaydi.

Kalitni qurilmada kiriting:

```bash
cd ~/robomed
.venv/bin/python deploy/cloud/configure.py
bash START_RPI5_CLOUD.sh --check
bash START_RPI5_CLOUD.sh --test-api
bash START_RPI5_CLOUD.sh
```

`--test-api` tanlangan STT/TTS va DeepSeek so‘rovlarini bajaradi, natijani maxfiy kalitni chiqarmasdan ko‘rsatadi. Settings’da LLM kaliti yoki modeli saqlanganda ochiq chat keyingi javobda yangilanadi; `.env` faylini qo‘lda tahrirlash serverni qayta boshlashni talab qiladi. DeepSeek 401 kalitni, 402 hisob balansini tekshirish kerakligini bildiradi. To‘liq o‘rnatish uchun [RPi bulut profili](RPI5_CLOUD_UZ.md).

Standart FastAPI yordamchi manzillari `/docs`, `/redoc`, `/openapi.json` va Swagger OAuth redirect’i ham bor; statik fayllar `/static/...` da. Ular yuqoridagi 50 amaliy operatsiyaga qo‘shib sanalmagan. Bu hujjat to‘liq endpoint inventari; barcha yozish va apparat buyruqlari amalda bajarib sinovdan o‘tkazildi degani emas.
