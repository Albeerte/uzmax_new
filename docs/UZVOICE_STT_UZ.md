# UzVoiceLab STT bilan RoboMed

`STT_PROVIDER=uzvoice` tanlansa, o‘zbekcha mikrofon audiosi serverdan UzVoiceLab realtime xizmatiga yuboriladi. Yandex javobni ovozda aytishda qoladi. Suhbat modeli bu o‘zgarish bilan almashtirilmaydi.

## Sozlash

RoboMed **Settings** bo‘limida `STT_PROVIDER` ni `uzvoice` qiling va UzVoice API key maydoniga shaxsiy kalitingizni kiriting. Kalit maydoni parol sifatida ko‘rsatiladi. Yoki `uzmax_server/.env` ni qurilmada tahrirlang:

```dotenv
STT_PROVIDER=uzvoice
UZVOICE_API_BASE_URL=https://xabarnavis.uz/uzvoicelab/api/v1
UZVOICE_REALTIME_URL=https://xabarnavis.uz/uzvoicelab/api/v1/realtime
UZVOICE_WEBSOCKET_URL=wss://xabarnavis.uz/uzvoicelab/api/v1/realtime
UZVOICE_API_KEY=YOUR_PRIVATE_KEY_HERE
UZVOICE_API_KEY_ID=
UZVOICE_STT_TIMEOUT=12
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

## Sinov natijasi va chegarasi

2026-12-19 kuni mavjud sintetik o‘zbekcha WAV bilan WSS ulanishi, partial va final tekshirildi. Birinchi partial gap tugashidan oldin keldi; final oxirgi paketdan keyin taxminan 0.44 soniyada olindi. Qisqa namunada ayrim so‘zlar, jumladan RoboMed nomi xato tanildi. Bu aniqlik yoki barcha xonalardagi tezlik kafolati emas; haqiqiy mikrofon, shovqin va odamlarning nutqi alohida tekshiriladi.

```bash
.venv/bin/python -m unittest discover -s tests -p test_uzvoice_stt.py
.venv/bin/python -m unittest discover -s tests -p test_stt_streaming.py
.venv/bin/python -m unittest discover -s tests -p test_patient_checkin.py
```

To‘liq STT/TTS/LLM sinovi uchun `bash START_RPI5_CLOUD.sh --test-api` ishlaydi. DeepSeek kaliti noto‘g‘ri bo‘lsa LLM qismi alohida xato beradi; bu UzVoice kaliti xato ekanini bildirmaydi.
