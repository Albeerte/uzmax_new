# UzVoiceLab STT va Fotima hamshira ovozi bilan RoboMed

`STT_PROVIDER=uzvoice` tanlansa, o‘zbekcha mikrofon audiosi serverdan UzVoiceLab realtime xizmatiga yuboriladi. `TTS_PROVIDER=uzvoice` javobni **Fotima hamshira** ovozida aytadi. Ikkalasi bitta shaxsiy UzVoice kaliti bilan ishlaydi. Suhbat javobini DeepSeek yoki shifoxonaning ichki yo‘riqchisi tayyorlaydi.

## Sozlash

RoboMed **Settings** bo‘limida `STT_PROVIDER` va `TTS_PROVIDER` ni `uzvoice` qiling va UzVoice API key maydoniga shaxsiy kalitingizni kiriting. Kalit maydoni parol sifatida ko‘rsatiladi. Yoki `uzmax_server/.env` ni qurilmada tahrirlang:

```dotenv
STT_PROVIDER=uzvoice
TTS_PROVIDER=uzvoice
UZVOICE_API_BASE_URL=https://xabarnavis.uz/uzvoicelab/api/v1
UZVOICE_REALTIME_URL=https://xabarnavis.uz/uzvoicelab/api/v1/realtime
UZVOICE_WEBSOCKET_URL=wss://xabarnavis.uz/uzvoicelab/api/v1/realtime
UZVOICE_API_KEY=YOUR_PRIVATE_KEY_HERE
UZVOICE_API_KEY_ID=
UZVOICE_STT_TIMEOUT=12
UZVOICE_TTS_TIMEOUT=30
```

Kalitning IDsi ixtiyoriy metadata, autentifikatsiya uchun maxfiy kalit kerak. Qo‘shtirnoq tashqarisida `https\://` yoki satr oxiridagi `\` belgilarini qo‘shmang. Kalitni URL, GitHub yoki brauzer chatiga yozmang. `.env` Git’dan chiqarilgan; eski oshkor bo‘lgan kalitni hisobingizdan almashtirish mumkin.

RPi’da yangilash:

```bash
cd ~/robomed
git pull --ff-only
bash START_RPI5_CLOUD.sh --check
bash START_RPI5_CLOUD.sh
```

Paketlar hali o‘rnatilmagan bo‘lsa avval `bash INSTALL_RPI5_CLOUD.sh` ishlating. Eski serverni `Ctrl+C` bilan to‘xtatib, yangisini ishga tushiring. Brauzerda `Ctrl+F5` bosing. `.env` o‘zgartirilganida serverni qayta boshlang. Settings orqali saqlaganda keyingi nutq turni yangi qiymatlarni oladi.

## Protokol va xatti-harakat

- WSS manzil: `/api/v1/realtime`; HTTP yakuniy STT: `/api/v1/realtime/stt`. Kalit `Authorization: Bearer ...` sarlavhasida yuboriladi. Oddiy `/api/v1` kalitning realtime ruxsatini tekshirmaydi; u yerdagi `401` realtime ham ishlamayotganini bildirmaydi.
- Kirish: 16 kHz, mono, signed little-endian PCM16. Har paket 20 ms gacha — 640 bayt. Brauzer shu formatni tayyorlaydi.
- `ready` → `configure` (`partial:true`, `echo:false`, `auto_end_ms:0`, `anticipate:true`) → `configured` → binary audio → `commit`.
- `stt.partial` joriy taxmin sifatida STT Partial oynasiga tushadi. `stt.final` yakuniy matn sifatida chatga beriladi. STT Partial yonida **UzVoice** belgisi chiqadi.
- Preview va finalda `ş/ç/ğ/ö` yozuvi standart lotin `sh/ch/g'/o'` shakliga moslanadi. Mazmun yoki odam ismi taxmin bilan almashtirilmaydi.
- Serverdagi bitta gap chegarasi **25 soniya**. Uzunroq gapning boshi yoki oxiri yashirin kesilmaydi: xato ko‘rsatilib, gapni bo‘lish so‘raladi.
- Nutq bekor qilinsa ulanish yopiladi; eski gapning partial natijalari keyingisiga ko‘chmaydi. Audio kelmaganida tashqi STT ulanishi ochilmaydi.
- Vaqtinchalik WSS/tarmoq xatosida shu UzVoice xizmatining HTTP STT endpointi bilan yakuniy qayta urinish bor. Ruxsat xatosida qayta-qayta so‘rov yuborilmaydi. UzVoice xatosida audio yashirin boshqa provayderga yuborilmaydi.
- Xizmat hozir o‘zbekcha. RoboMed til tanlagichida ruscha/inglizcha tanlansa, o‘sha til uchun avvalgi Yandex streaming xizmati ishlaydi va provider ko‘rsatiladi. O‘zbekcha xato ortidan avtomatik Yandex’ga o‘tish yo‘q.

UzVoice audio yuboriladigan tashqi xizmat. Ovozdagi ism va shikoyat ham audio tarkibida yuborilishi mumkin. Bu integratsiya audioni alohida faylga saqlamaydi; qisqa HTTP qayta urinish uchun joriy gap RAM’da turadi. Asosiy RoboMed chatining bemor qaydlari esa avvalgi qoidalarga muvofiq saqlanadi.

## Fotima hamshira — TTS

RoboMed agent javobini shu WSS manziliga `{"type":"tts","text":"Assalomu alaykum!"}` shaklida yuboradi. Server `tts.start`, binary PCM16 paketlari va `tts.end` qaytaradi. Ovozi `fotima`, chiqishi **22 050 Hz mono PCM16**. Har bir paket brauzerga shu haqiqiy chastota bilan uzatiladi.

Ulanish birinchi matnda ochiladi. Navbatdagi jumla oldingisi tugagach yuboriladi; 4 000 belgidan uzun matn qismlarga bo‘linadi. Suhbatni to‘xtatish TTS ulanishini yopadi va eski audio navbatini tozalaydi. Xizmat xatosi chatga chiqariladi. Chat sarlavhasida **Fotima / UzVoice** ko‘rinadi.

Fotima ovozi va sur’ati xizmat tomonidan belgilanadi. `YANDEX_TTS_VOICE`, `YANDEX_TTS_SPEED` va `YANDEX_TTS_SAMPLE_RATE` Fotima uchun ishlatilmaydi. Ruscha/inglizcha til tanlanganda Yandex TTS yo‘li ishlaydi; bu tillar uchun Yandex kaliti ham kerak. Faqat o‘zbekcha UzVoice STT/TTS bilan launcher Yandex kalitini talab qilmaydi. DeepSeek bilan erkin suhbat uchun ishlaydigan DeepSeek kaliti kerak.

TTS uchun javob matni ham tashqi UzVoice xizmatiga yuboriladi. HTTP orqali alohida tekshirish manzili `POST /api/v1/realtime/tts`, JSON `text`, Authorization Bearer; natija WAV. RoboMed suhbatda birinchi ovozni kutishni kamaytirish uchun WSS oqimidan foydalanadi. O‘zbekcha Fotima xatosidan keyin boshqa ovoz avtomatik tanlanmaydi.

## Sinov natijasi va chegarasi

2026-12-19 kuni mavjud sintetik o‘zbekcha WAV bilan WSS ulanishi, partial va final tekshirildi. Birinchi partial gap tugashidan oldin keldi; final oxirgi paketdan keyin taxminan 0.44 soniyada olindi. Qisqa namunada ayrim so‘zlar, jumladan RoboMed nomi xato tanildi. Bu aniqlik yoki barcha xonalardagi tezlik kafolati emas; haqiqiy mikrofon, shovqin va odamlarning nutqi alohida tekshiriladi.

2026-12-19 kuni Fotima TTS real xizmati ham tekshirildi: 7.62 soniyalik namuna, 335 988 bayt PCM, birinchi paket 1.62 soniyada. RoboMed `/ws/chat` orqali salomlashuvda 41 audio paket, 330 868 bayt va 22 050 Hz olindi; birinchi paket 0.92 soniyada keldi, TTS xatosi kuzatilmadi. Bu o‘lchovlar mikrofon, karnay kechikishi yoki DeepSeek javob vaqtini o‘z ichiga olmaydi. Raspberry Pi va haqiqiy karnayda alohida tekshirish kerak.

```bash
.venv/bin/python -m unittest discover -s tests -p test_uzvoice_stt.py
.venv/bin/python -m unittest discover -s tests -p test_uzvoice_tts.py
.venv/bin/python -m unittest discover -s tests -p test_stt_streaming.py
.venv/bin/python -m unittest discover -s tests -p test_patient_checkin.py
```

To‘liq STT/TTS/LLM sinovi uchun `bash START_RPI5_CLOUD.sh --test-api` ishlaydi. DeepSeek kaliti noto‘g‘ri bo‘lsa LLM qismi alohida xato beradi; bu UzVoice kaliti xato ekanini bildirmaydi.

## Settings’da uchta mustaqil tanlov

Settings boshidagi menyular:

- **STT:** UzVoiceLab jonli o‘zbekcha, Yandex jonli yoki Yandex yakuniy tanish.
- **TTS:** Fotima hamshira (UzVoiceLab) yoki Yandex SpeechKit.
- **LLM:** OpenRouter, DeepSeek yoki OpenAI.

OpenRouter uchun **LLM = OpenRouter**, **OpenRouter model = `openrouter/free`** tanlang va [OpenRouter API keys](https://openrouter.ai/settings/keys) dan olingan kalitni parol maydoniga kiriting. **Save settings** bosilgach keyingi suhbat yangi tanlovdan foydalanadi. DeepSeek kaliti OpenRouter kaliti o‘rnida ishlamaydi. Tanlangan provayder xato bersa, boshqa LLM’ga yashirin o‘tish yo‘q.

Yangi Pi o‘rnatishda `.env` hali mavjud bo‘lmasa `deploy/cloud/cloud.example.env` nusxasidan boshlang, so‘ng `deploy/cloud/configure.py` orqali kalitlarni maxfiy kiriting. Konfigurator faqat tanlangan xizmatlarning kalitlarini so‘raydi. Yangi namuna UzVoice/Fotima/OpenRouter’ni tanlaydi; avvalgi `.env` qayta yozilmaydi.

```dotenv
STT_PROVIDER=uzvoice
TTS_PROVIDER=uzvoice
LLM_PROVIDER=openrouter
OPENROUTER_API_KEY=YOUR_PRIVATE_OPENROUTER_KEY
OPENROUTER_MODEL=openrouter/free
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
```

UzVoice kaliti yuqoridagi nutq sozlamalarida kiritiladi. OpenRouter so‘rovlari `https://openrouter.ai/api/v1/chat/completions` ga Bearer kaliti bilan yuboriladi. `openrouter/free` mavjud bepul modelni, jumladan so‘rov talab qilgan tool calling imkoniyatiga mos modelni tanlaydi; model va tezlik o‘zgarishi mumkin. Kvota/bandlik sababli 429 chiqishi mumkin. [OpenRouter Free Router](https://openrouter.ai/docs/guides/routing/routers/free-router), [limitlar](https://openrouter.ai/docs/api/reference/limits).

2026-12-19 kuni OpenRouter bilan `--test-api` to‘liq o‘tdi: STT, LLM va TTS `ok:true`. RoboMed ichida sintetik savol yuborilganda sakkiz partial, yakuniy matn, o‘zbekcha AI javobi va Fotima ovozining 489 984 bayti olindi; xato kuzatilmadi. Bu mikrofon yoki haqiqiy karnay ijrosi sinovi emas. Haqiqiy kalitlar va xususiy sinov fayllari GitHub’ga qo‘shilmaydi; misollarda kalit o‘rniga placeholder ishlatiladi.

## DeepSeek suhbatini tekshirish

`DEEPSEEK_API_KEY` ni Settings’da maxfiy kiriting, modelni `deepseek-flash`, base URLni `https://api.deepseek.com` qilib saqlang. Ochiq chat keyingi javobda yangi kalit/modelni oladi va oldingi suhbat tarixini saqlaydi. `.env` faylini tashqaridan qo‘lda o‘zgartirsangiz serverni qayta boshlang.

- **401:** kalit rad etildi. [DeepSeek API keys](https://platform.deepseek.com/api_keys) orqali ishlaydigan kalit oling.
- **402:** kalit qabul qilindi, ammo hisob balansi yetarli emas. [DeepSeek hisobini to‘ldiring](https://platform.deepseek.com/top_up).
- **429:** xizmatning so‘rov chegarasi; biroz kutib qayta urinib ko‘ring.

Rasmiy kodlar: [DeepSeek Error Codes](https://api-docs.deepseek.com/quick_start/error_codes/). Operator chatda aniq sababni ko‘radi; Fotima bemorga erkin suhbat xizmati vaqtincha mavjud emasligini aytadi. Shifoxona yo‘riqchisi va xona yo‘llari ishlashda davom etadi.

2026-12-19 tekshiruvida yangi kalit rasmiy `/models` so‘rovida qabul qilindi, `/user/balance` esa `is_available:false` qaytardi. Haqiqiy ovozli sinovda STT yetti partial va yakuniy matn berdi, DeepSeek 402 xatosi ko‘rsatildi, Fotima 22 050 Hz’da 374 388 bayt audio qaytardi. Bu to‘liq DeepSeek suhbatining muvaffaqiyatli sinovi emas: balans to‘ldirilgach `--test-api` va mikrofon/karnay sinovi qayta bajarilishi kerak.
