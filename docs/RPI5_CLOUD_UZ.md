# RoboMed — Pi 5 uchun UzVoice/Fotima + OpenRouter yoki DeepSeek

Settings’da STT, TTS va LLM mustaqil tanlanadi. Yangi namuna o‘zbekcha **UzVoiceLab STT + Fotima hamshira TTS + OpenRouter `openrouter/free`** bilan ishlaydi. Yandex, DeepSeek va OpenAI ham tanlanadi. Kamera, yuz tanish, bemor ro‘yxati, navbat va ESP32 USB boshqaruvi Pi’da ishlaydi. Suhbat uchun internet va tanlangan xizmatlarning ishlaydigan API kalitlari kerak.

UzVoiceLab va `yandex_stream` gap davomida **STT Partial** panelini yangilaydi. `Jonli` belgisi gapirilayotganini, `Yakuniy` esa tanish tugaganini bildiradi. Yakuniy matn keyingi tinglash boshlanguncha panelda qoladi. Interrupt yoki yangi tinglash eski stream’ni bekor qiladi. `yandex_sync` tanlovi faqat yakuniy matn beradi.

## Mavjud lokal o‘rnatishdan o‘tish

Agar terminal hali Alloma yoki Qwen modelini yuklayotgan bo‘lsa, API rejimi uchun bu yuklashni `Ctrl+C` bilan to‘xtatishingiz mumkin. Model fayllari saqlanadi. Lokal ilova yoki `robomed-offline` servisi 1324 portni ishlatayotgan bo‘lsa, avval uni to‘xtating:

```bash
cd ~/robomed
# Faqat offline servis o‘rnatilgan bo‘lsa:
bash deploy/offline/service.sh stop
git pull --ff-only
bash INSTALL_RPI5_CLOUD.sh
```

Yangi qurilmada avval `git clone https://github.com/Albeerte/uzmax_new.git ~/robomed` bajaring. Raspberry Pi OS Bookworm/Trixie **64-bit** kerak. O‘rnatuvchi mos `.venv` ni qayta ishlatadi; Trixie Python 3.13 bo‘lsa ilova uchun shaxsiy Python 3.11 tayyorlaydi. Yandex paketlari va yuz tanish modellari o‘rnatiladi. LLM/Whisper kompilyatsiyasi va katta nutq/suhbat modeli yuklamalari bajarilmaydi. Birinchi marta guruh ruxsatlari qo‘shilgan bo‘lsa qayta login yoki reboot qiling.

## Kalitlarni kiritish

O‘zbekcha STT va Fotima hamshira TTS uchun [UzVoiceLab ulanishi](UZVOICE_STT_UZ.md) bor: `STT_PROVIDER=uzvoice` va `TTS_PROVIDER=uzvoice` tanlang. Ikkala tanlov launcher tomonidan saqlanadi. Faqat o‘zbekcha UzVoice rejimida Yandex kaliti talab qilinmaydi; ruscha/inglizcha Yandex yo‘li uchun kerak.

Yandex Cloud’da SpeechKit uchun service account yarating. Unga tegishli katalogda `ai.speechkit-stt.user` va `ai.speechkit-tts.user` rollari kerak. Service account API kalitini yarating va SpeechKit uchun kerakli scope/ruxsatlarni belgilang. API kaliti shu account katalogini o‘zi tanlaydi; STT so‘roviga `folderId` yuborilmaydi. [Yandex STT so‘rovi](https://yandex.cloud/en/docs/speechkit/stt/api/request-api), [autentifikatsiya](https://yandex.cloud/en/docs/speechkit/concepts/auth).

[DeepSeek kalitlar sahifasidan](https://platform.deepseek.com/api_keys) ishlaydigan kalit oling. Standart model `deepseek-flash`, manzil `https://api.deepseek.com`. [Rasmiy API yo‘riqnomasi](https://api-docs.deepseek.com/).

Pi terminalida:

```bash
# Faqat .env hali yo‘q bo‘lsa yangi namunadan boshlang:
if [ ! -f uzmax_server/.env ]; then cp deploy/cloud/cloud.example.env uzmax_server/.env; fi
.venv/bin/python deploy/cloud/configure.py
```

Konfigurator `.env` ichidagi tanlovga qarab faqat kerakli xizmatlarning kalitlarini so‘raydi. Yangi namunada UzVoice va OpenRouter kalitlari kerak. [OpenRouter API keys](https://openrouter.ai/settings/keys) orqali kalit yarating; model `openrouter/free`. Kalitni kiritishda belgilar ekranga chiqmaydi. Saqlangan kalitni qoldirish uchun Enter bosing. `.env` ichidagi boshqa sozlamalar saqlanadi. Kalitlar `uzmax_server/.env` da qoladi; bu fayl GitHub’ga yuborilmaydi.

## Tekshirish va ishga tushirish

Yangi shifoxona xaritasi, shifokorlar, navbat savollari va rasmiy dori qidiruvi uchun [shifoxona yo‘riqchisi](HOSPITAL_GUIDE_UZ.md) ga qarang. Telefonlar va xona yo‘llari dastlab namunaviy: ularni lokal Sozlash bo‘limida haqiqiy ma’lumotga moslang.

```bash
# Kalit borligi va paketlarni tekshirish; API chaqirmaydi:
bash START_RPI5_CLOUD.sh --check
# Haqiqiy API sinovi; xizmatlarning odatiy tarifi bo‘yicha ishlaydi:
bash START_RPI5_CLOUD.sh --test-api
# Ilovani ishga tushirish:
bash START_RPI5_CLOUD.sh
```

`--test-api` tanlangan TTS xizmatida o‘zbekcha sinov ovozini yaratadi, uni 16 kHz formatida tanlangan STT’dan o‘tkazadi va tanlangan LLM’dan javob oladi. Natijada `tts`, `stt`, `llm` va umumiy `ok` chiqadi. DeepSeek tanlanganda eski `deepseek` maydoni ham saqlanadi. Ovoz fayli `.runtime/cloud/speech-test.wav` ga yoziladi. Bu mikrofon, karnay yoki robot mexanikasi sinovi emas. Xato bo‘lsa kalit qiymati chiqarilmasdan xizmat xatosi ko‘rsatiladi.

Pi’ning o‘zidagi Chromium’da **http://127.0.0.1:1324/** ni oching. Mikrofonga va kameraga ruxsat bering, chatda tilni tanlang va suhbatni boshlang. `Ctrl+C` bilan serverni to‘xtating. Boshqa port kerak bo‘lsa `bash START_RPI5_CLOUD.sh --port 1325` ishlating.

DeepSeek so‘rovlarida thinking o‘chirilgan, javob hajmi cheklangan va tarmoq timeout’i bor. Bu javobni kutishni qisqartirishga yordam beradi; tezlik internet va xizmatga bog‘liq. Yandex TTS xatosi matnli chatda ko‘rsatiladi.

`401` — API kaliti yaroqsiz yoki bekor qilingan. `403` — account rollari/scope’larini tekshiring. Balans/kvota xatosida tegishli xizmat hisobini tekshiring. Kalitni almashtirish uchun `configure.py` ni takrorlang, keyin serverni qayta ishga tushiring.

## Lokal rejimga qaytish

API rejimi lokal launcher profilini o‘zgartirmaydi va yuklangan modellarni o‘chirmaydi. Model o‘rnatish tugagan bo‘lsa `bash START_RPI5.sh` bilan qaytish mumkin. Tugamagan bo‘lsa avval `bash INSTALL_RPI5.sh` ni davom ettiring. Bir portda ikki launcherni bir vaqtda ishga tushirmang.

Yuz modellari uchun [InsightFace pretrained model shartlari](https://github.com/deepinsight/insightface#license) amal qiladi.
