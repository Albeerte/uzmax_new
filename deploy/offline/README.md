# UZMAX lokal ovozli robot

Ikki apparat profili bir xil shifoxona dasturini ishlatadi. Bemorlarni ro‘yxatdan o‘tkazish, yuz tanish, shifokor navbati, kutish vaqtini hisoblash, termal kamera va USB orqali ESP32 boshqaruvi saqlanadi.

| Profil | Qurilma | Lokal LLM | Ovoz tanish | Ovoz yaratish |
|---|---|---|---|---|
| `rpi5-ai-hat` | Pi 5, 8 GB+, Raspberry Pi OS Bookworm/Trixie 64-bit | Alloma 1B Q4 (UZ), Qwen3 1.7B (RU/EN), CPU | Uzbek uchun NavAI Whisper. RU/EN uchun Hailo Whisper, sozlangan bo‘lsa. Lokal whisper.cpp zaxirasi | Ovoz Uzbek ONNX, Piper RU/EN |
| `jetson-orin-nano` | Orin Nano 8 GB, JetPack 6.2.x | Alloma 3B Q4 (UZ), Qwen3 1.7B (RU/EN), CUDA | NavAI Uzbek Whisper va ko‘p tilli Whisper, CUDA | Ovoz Uzbek ONNX, Piper RU/EN |

8 GB qurilmalar asos qilib olindi. 4 GB konfiguratsiyasi bu versiyada sinalmagan. AI HAT+ / AI Kit uchun LLM Pi protsessorida ishlaydi. Hailo-8, Hailo-8L va Hailo-10H uchun Hailo STT adapteri mavjud. NPU drayveri va HEF fayllari qurilmada tayyorlanadi.

## Birinchi o‘rnatish

Pi 5 uchun GitHub’dan toza o‘rnatish va barcha apparat bosqichlari: **[RPI5_INSTALL_UZ.md](../../docs/RPI5_INSTALL_UZ.md)**.

```bash
git clone https://github.com/Albeerte/uzmax_new.git ~/robomed
cd ~/robomed
bash INSTALL_RPI5.sh
```

Yoki ZIP arxivni qurilmaning foydalanuvchi katalogiga oching. Model fayllari `models/offline` ichida bo‘lsa, ular qayta yuklanmaydi. Linux paketlari va native dasturlarni bir marta tayyorlash uchun internet kerak. Pi uchun konvertatsiyalangan Alloma 1B va Uzbek Whisper modellari `rpi5-offline-v1.0.0` GitHub Release’dan olinadi va SHA-256 bilan tekshiriladi. Model shartlari va kelib chiqishi `model-notices` ichida, o‘rnatilganda modellarga nusxalanadi. **Built with Llama.**

Trixie’da tizim Python’i 3.13 bo‘lsa, installer shaxsiy CPython 3.11 muhitini `.runtime/python` ichida tayyorlaydi. Mos bo‘lmagan eski `.venv` zaxiralanadi. Operatsion tizimni qayta yozish shart emas.

Yuklash paytida foiz, yuklangan hajm va tezlik ko‘rinadi. `Verifying` nazorat summasi tekshirilayotganini, `Ready` esa fayl tayyorligini bildiradi. Uzbek STT modeli taxminan 190 MB; undan keyin kattaroq LLM modellari ham yuklanadi. O‘rnatish yakunidagi `Ready. Start with ...` yozuvini kuting.

Eski installer faqat `Downloading ...` deb turishi mumkin. Boshqa terminalda `ls -lh ~/robomed/models/offline/stt/ggml-small-uzbek-q5_1.bin.partial` buyrug‘ini takrorlang: hajm oshayotgan bo‘lsa yuklash davom etmoqda. Tarmoq uzilganidan keyin `bash INSTALL_RPI5.sh` ni qayta bajaring: tekshirilgan modellar qayta yuklanmaydi, `.partial` fayllari server qo‘llasa qolgan joyidan davom etadi.

Pi uchun

```bash
bash deploy/offline/install.sh rpi5-ai-hat
bash deploy/offline/desktop.sh rpi5-ai-hat
```

AI HAT drayveri o‘rnatilgan Pi’da Hailo tezlashtirishni tayyorlash uchun

```bash
bash deploy/offline/install.sh rpi5-ai-hat --with-hailo
```

HailoRT drayverini HAT turiga mos Raspberry Pi yo‘riqnomasi bo‘yicha o‘rnating. Hailo resurslari yo‘q bo‘lsa dastur lokal CPU STT’ga o‘tadi. Uzbek, Russian va English tanlash dekoderning til tokenini almashtiradi. Hailo adapteri ushbu Windows kompyuterida apparat bilan sinalmagan.

Jetson uchun

```bash
bash deploy/offline/install.sh jetson-orin-nano
bash deploy/offline/desktop.sh jetson-orin-nano
```

JetPack ichidagi CUDA toolkit kerak. Installer native inference dasturlarini Orin’ning SM87 arxitekturasi uchun quradi. Model va dasturlar tayyor bo‘lgach, Wi-Fi / internet uzilgan holda ishga tushirish mumkin.

## Ishga tushirish

```bash
bash deploy/offline/start.sh rpi5-ai-hat
# yoki
bash deploy/offline/start.sh jetson-orin-nano
```

Brauzerda `http://127.0.0.1:1324/` ni oching yoki ish stolidagi **UZMAX Offline** belgisini bosing. Mikrofon va karnay robotga ulangan bo‘lsin. Chat tilini tanlang va suhbat tugmasini bosing. Brauzer mikrofonni 16 kHz mono PCM formatga o‘tkazadi. Javob lokal 24 kHz PCM sifatida keladi. Eshitish javob ovozi tugagach davom etadi. Suhbatni uzish tugmasi eski javob ijrosini to‘xtatadi.

Ilova qurilmaning localhost manzilida ochiladi. Boshqa kompyuterdan oddiy HTTP manzili orqali mikrofon ishlatishda brauzer cheklovi bor. Qurilmaning o‘zidagi Chromium oynasidan foydalaning.

## Tekshirish

```bash
.venv/bin/python deploy/offline/run.py --profile rpi5-ai-hat --check
.venv/bin/python deploy/offline/smoke.py
```

Jetson’da birinchi buyruqda `--profile jetson-orin-nano` ishlating. `smoke.py` uch tilda sintetik ovozni haqiqiy lokal STT orqali o‘tkazib, javobning PCM ovozi qaytganini tekshiradi. Alohida so‘rov lokal LLM’dan javob oladi. Hisobot va WAV fayllar `.runtime/offline/smoke` ichida. Bu test haqiqiy mikrofon shovqini va odam talaffuzini baholamaydi. O‘zbekcha tanish sifati tanlangan model, mikrofon va shovqinga bog‘liq.

Settings sahifasi lokal LLM, STT, uchta ovoz va yuz modeli holatini ko‘rsatadi. API kaliti talab qilinmaydi. Standart port 1324. LLM marshrutizatori bir vaqtda bitta modelni RAM’da ushlab turadi. Til almashganda mos model lokal diskdan yuklanadi. Har bir native model faqat `127.0.0.1` da tinglaydi. O‘zbekcha STT alohida 8094 portda, ko‘p tilli STT 8091 portda, LLM 8090 portda ishlaydi. Dastur eski `.env` ichidagi bulut kalitlarini lokal suhbatda ishlatmaydi.

Loglar

```text
.runtime/offline/llm.log
.runtime/offline/stt.log
.runtime/offline/stt-uz.log
.runtime/offline/robot.log
```

`Ctrl+C` to‘rtta servisni to‘xtatadi. Servis to‘xtasa supervisor xatoni logga yozadi va uch martagacha ishga tushirishga urinadi. Urinishlar tugagach, logdagi sababni tuzating va start buyrug‘ini takrorlang.

## Ko‘chiriladigan ma’lumotlar

Yangi paket o‘zining `uzmax_server/data` katalogini yaratadi. Avvalgi bemorlarni ko‘chirishda dastur to‘xtatilgan holda `uzmax_server/data` katalogini qurilmaga nusxalang. Tayyor arxivlarga API kalitlari va bemorlarning shaxsiy bazasi qo‘shilmaydi.

## Tekshiruv chegarasi

Umumiy kod va real lokal modellar Windows x64 CPU’da sinovdan o‘tkaziladi. Pi ARM64, Hailo NPU, Jetson CUDA, haqiqiy mikrofon, kamera va ESP32 apparat tekshiruvi qurilmada bajariladi. Qurilmaga ulanish berilmagani sababli ushbu bosqich hali bajarilmagan. Xatosiz ishlash yoki nutqni 100 foiz to‘g‘ri tushunish kafolati berilmaydi.

## Manbalar va litsenziyalar

- [llama.cpp](https://github.com/ggml-org/llama.cpp), build `b13171`
- [whisper.cpp](https://github.com/ggml-org/whisper.cpp), build `b5130`
- [Hailo speech recognition](https://github.com/hailo-ai/hailo-apps/tree/26.10.0/hailo_apps/python/standalone_apps/speech_recognition), `26.10.0`
- [Ovoz Uzbek TTS](https://huggingface.co/ali10x/ovoz-tts-v1), Apache-2.0
- [Piper](https://github.com/OHF-Voice/piper1-gpl), GPL-3.0, voice model cards `tts/en` va `tts/ru` ichida
- [Qwen3 1.7B](https://huggingface.co/Qwen/Qwen3-1.7B), RU/EN uchun, Apache-2.0
- [Alloma 1B](https://huggingface.co/uzlm/alloma-1B-Instruct), [Alloma 3B](https://huggingface.co/uzlm/alloma-3B-Instruct), Llama 3.2 Community License
- [NavAI Uzbek Whisper](https://huggingface.co/navai-uz/whisper-small-uzbek), Apache-2.0
- [InsightFace pretrained model terms](https://github.com/deepinsight/insightface#license), pretrained yuz modellari tadqiqot uchun berilgan

Model fayllarining versiyasi va SHA-256 nazorat summalari `models.json` hamda `models/offline/manifest.json` ichida.

## Alloma tarqatish va konvertatsiya

Built with Llama. Llama 3.2 Community License va Acceptable Use Policy fayllari `models/offline/licenses` ichida. Alloma model kartalari `models/offline/llm` ichida. Uzbek apostroflari model kartasidagi `APST` qoidasi bo‘yicha kodlanadi va oqimda qayta apostrofga aylantiriladi.

Alloma original safetensors fayllaridan llama.cpp `b13171` orqali F16 formatga o‘tkazildi va Q4_K_M sifatida kvantlandi. Tokenizer Llama 3 split qoidalari bilan solishtirildi. GGUF token ID’lari original Hugging Face tokenizer bilan tekshirildi. Konvertatsiya adapteri `convert_alloma.py` ichida. NavAI Whisper `whisper.cpp b5130` ning `convert-h5-to-ggml.py` skripti bilan o‘tkazildi va Q5_1 sifatida kvantlandi. Original model og‘irliklari qayta o‘qitilmadi.

Pi uchun konvertatsiya qilingan fayllar GitHub Release’dan avtomatik olinadi; avval tarqatilgan ZIP’larda ham mavjud. `prepare.py` ularning SHA-256 summalarini tekshiradi. Jetson Alloma 3B ushbu Pi chiqarilishiga qo‘shilmagan va uning ZIP paketidan tiklanadi. Original safetensors va konvertatsiya uchun PyTorch asosiy CPU yo‘lida robotda talab qilinmaydi.
