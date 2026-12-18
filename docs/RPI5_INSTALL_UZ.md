# RoboMed — Raspberry Pi 5 ga o‘rnatish

Bu versiyada suhbat, o‘zbekcha/ruscha/inglizcha STT va TTS qurilmaning o‘zida ishlaydi. API kaliti kerak emas. Bemorni ro‘yxatdan o‘tkazish, yuz tanish, shifokor navbati, taxminiy kutish vaqti, MLX90640 va USB orqali ESP32 boshqaruvi bir ilovada qoladi. **Built with Llama.**

## 1. Pi va operatsion tizim

- Raspberry Pi 5, **kamida 8 GB RAM**, faol sovutgich.
- **Raspberry Pi OS Bookworm yoki Trixie 64-bit, Desktop**. Bookworm’da mos tizim Python’i ishlatiladi. Trixie’da Python 3.13 bo‘lsa, installer ilova uchun alohida CPython 3.11 yuklab `.venv` yaratadi; tizimni qayta yozish kerak emas.
- Kamida 32 GB microSD yoki SSD; o‘rnatishdan oldin **15 GB bo‘sh joy** qoldiring (modellar, native build va pip uchun).
- Pi 5 uchun mos barqaror 5 V quvvat manbai; rasmiy 27 W USB-C adapter tavsiya qilinadi. 3S akkumulyatordan ishlatsangiz, Pi 5 ga mos 5 V regulyator va quvvat ulanishi kerak.
- USB mikrofon/karnay yoki USB konferensiya qurilmasi; USB kamera (masalan Rapoo C500AF).
- Birinchi o‘rnatishda internet kerak. Modellar yuklangach, oddiy suhbat internet talab qilmaydi.

AI HAT ixtiyoriy. Asosiy yo‘l CPU’da ishlaydi. Hailo drayveri yo‘qligi asosiy o‘rnatishni to‘xtatmaydi. Raspberry Pi AI HAT+ (Hailo-8/8L) bu dasturdagi GGUF LLM’ni tezlashtirmaydi. Hailo Whisper adapteri RU/EN uchun ixtiyoriy; o‘zbekcha STT maxsus NavAI modeli bilan CPU’da ishlaydi. AI HAT+ 2/Hailo-10H uchun LLM offload ushbu profilga ulanmagan.

## 2. GitHub’dan olish va o‘rnatish

Pi terminalida, o‘z foydalanuvchingiz bilan bajaring:

```bash
sudo apt update
sudo apt install -y git
git clone https://github.com/Albeerte/uzmax_new.git ~/robomed
cd ~/robomed
bash INSTALL_RPI5.sh
```

Installer Python muhitini yaratadi (Trixie’da 3.11 runtime `.runtime/python` ichiga yuklanadi), kerakli paketlarni o‘rnatadi, pinlangan llama.cpp/whisper.cpp versiyalarini CPU uchun quradi. Alloma 1B va o‘zbekcha Whisper konvertatsiyalari GitHub Release’dan; boshqa modellar pinlangan Hugging Face versiyalaridan yuklanadi. Konvertatsiyalangan og‘irliklar SHA-256 bilan tekshiriladi. Native kompilyatsiya va katta fayllarni yuklash vaqt oladi; terminalni yopmang.

Mavjud `.venv` mos bo‘lsa qayta ishlatiladi. Mos bo‘lmasa `.venv.backup-...` sifatida saqlanib, yangi muhit yaratiladi. `/usr/bin/python3` va OS paketlari almashtirilmaydi. `lgpio` aynan ilova Python’iga o‘rnatiladi; tizimning 3.13 binding’i 3.11 ga ko‘chirilmaydi.

`.env`, mavjud bemorlar bazasi va ro‘yxatdan o‘tgan yuzlar o‘chirilmaydi. Lokal launcher eski bulut kalitlarini suhbat uchun ishlatmaydi. Bemor ma’lumotlari GitHub’ga qo‘shilmaydi.

Oxirida `Ready` chiqqach, qurilmani qayta yoqing — USB, kamera va I2C guruh ruxsatlari shunda qo‘llanadi:

```bash
sudo reboot
```

Internet uzilib qolsa, ayni install buyrug‘ini takrorlang. Tayyor, nazorat summasi to‘g‘ri modellar qayta yuklanmaydi. Tugallanmagan model yuklamalari server qo‘llasa davom ettiriladi.

## 3. Ishga tushirish

```bash
cd ~/robomed
bash START_RPI5.sh
```

Pi’ning o‘zidagi Chromium’da **http://127.0.0.1:1324/** ni oching. Kamera va mikrofonga ruxsat bering. Settings’da lokal servislar tayyorligini tekshiring. Chat’da `O‘zbekcha` tilini tanlab, suhbat tugmasini bosing. Mikrofon uchun brauzerda ovoz kirish qurilmasi to‘g‘ri tanlangan bo‘lsin.

Yangi bemorda ism-familiya va tasdiqlash bosqichidan o‘ting. Kamera yoqilgan bo‘lsa yuzini ro‘yxatga bog‘lash mumkin. Shifokor navbatini tekshiring va navbatga yozilish so‘rovini ayting. Sinov uchun qisqa, ravshan jumlalardan boshlang. Pi CPU’sida javob tezligi Jetson’dan farq qiladi; bu chiqarilish uchun Pi’dagi kechikish o‘lchanmagan.

`Ctrl+C` barcha lokal servislarni to‘xtatadi. Dastur standart holda faqat localhost’da ishlaydi. Telefon yoki boshqa kompyuterdagi oddiy HTTP orqali mikrofon ishlashi uchun qo‘shimcha HTTPS sozlash kerak; robotning ekranida localhost yo‘lidan foydalaning.

## 4. Ish stoli belgisi va avtomatik start

Ish stoli belgisini yaratish:

```bash
cd ~/robomed
bash deploy/offline/desktop.sh rpi5-ai-hat
```

**UZMAX Offline** belgisini bosish serverlarni ishga tushirib, Chromium’ni ochadi. Birinchi bosishda tizim `Allow Launching` so‘rashi mumkin.

Har safar foydalanuvchi tizimga kirganda servis avtomatik ishlashi uchun (sudo ishlatmang):

```bash
bash deploy/offline/service.sh install rpi5-ai-hat
```

Bu serverni boshlaydi; brauzerni ish stoli belgisidan oching. Servis ishlayotgan bo‘lsa, terminalda yana `START_RPI5.sh` ishga tushirmang.

```bash
systemctl --user status robomed-offline
journalctl --user -u robomed-offline -f
bash deploy/offline/service.sh stop
bash deploy/offline/service.sh start
# Avtomatik startni o‘chirish:
bash deploy/offline/service.sh disable
```

## 5. Kamera, ovoz, ESP32 va termal kamera

```bash
# USB kamera va audio qurilmalar
v4l2-ctl --list-devices
arecord -l
aplay -l
# ESP32 USB portlari
ls -l /dev/serial/by-id/
```

Camera → Enable ni yoqing. Kamerani bir vaqtning o‘zida boshqa brauzer yoki ilova band qilib turmasin. Yuqoridagi audio ro‘yxatda qurilma ko‘rinmasa, avval Pi OS audio sozlamalarini to‘g‘rilang. Dastur brauzer mikrofonidan foydalanadi; ALSA qurilma raqamini kodga yozish shart emas.

ESP32’larni USB orqali ulang va UI’da aniqlangan portni tanlang. Mos firmware manbalari `hand`, `head`, `movements` kataloglarida. Firmware’ni qurish/yuklash uchun Arduino CLI va ESP32 board paketi alohida o‘rnatilgan bo‘lishi kerak; lokal suhbat bu vositalarsiz ishlaydi. G‘ildiraklar uchun TMC2209/HC-SR04 ulanishi [wiring.md](wiring.md) da.

MLX90640 bo‘lsa, quvvat o‘chirilgan holatda modul qo‘llanmasiga mos I2C ulanishini qiling. I2C’ni yoqish:

```bash
sudo raspi-config nonint do_i2c 0
sudo reboot
```

Qayta yoqqach `i2cdetect -y 1` da odatda `0x33` ko‘rinadi. Ilovada Thermal ON ni bosing. Termal modul ulanmagan bo‘lsa, boshqa funksiyalar ishlashda davom etadi.

12 servo uchun alohida **[ESP32 USB firmware va boshqarish qo‘llanmasi](../hand/README_UZ.md)**: 8.4 V / 7.4 V quvvat, umumiy GND, ARM/STOP va aloqa watchdog’i.

## 6. AI HAT uchun ixtiyoriy STT

Avval asosiy CPU yo‘lini tekshiring. HAT turiga mos HailoRT drayverini [Raspberry Pi rasmiy yo‘riqnomasi](https://www.raspberrypi.com/documentation/accessories/ai-hat-plus.html) bo‘yicha o‘rnating va `hailortcli fw-control identify` ishlashini tekshiring. Keyin:

```bash
cd ~/robomed
bash INSTALL_RPI5.sh --with-hailo
```

HailoRT Python binding’i ilovaning Python versiyasiga mos bo‘lishi kerak. Trixie tizimida apt orqali o‘rnatilgan Python 3.13 binding’i alohida Python 3.11 muhitida ishlamaydi; bu holatda mos HailoRT binding’i tayyorlanmaguncha asosiy CPU yo‘lidan foydalaning. Hailo HEF/dekoder resurslari bir marta yuklanadi. Resurslar yoki drayver mos kelmasa, xatoni tuzating; oddiy CPU start hali ham mavjud:

```bash
bash START_RPI5.sh --cpu
```

## 7. Tekshirish va loglar

```bash
cd ~/robomed
.venv/bin/python deploy/offline/run.py --profile rpi5-ai-hat --check
curl http://127.0.0.1:1324/api/local/status
# Servis ishlab turganda uch tildagi sintetik ovoz sinovi:
.venv/bin/python deploy/offline/smoke.py
```

`--check` kerakli fayllarni tekshiradi; apparatning to‘g‘ri ishlashini tasdiqlamaydi. `/api/local/status` ishga tushgan LLM, STT va TTS holatini beradi. `smoke.py` haqiqiy mikrofonni sinamaydi.

Loglar:

```text
.runtime/offline/llm.log
.runtime/offline/stt.log
.runtime/offline/stt-uz.log
.runtime/offline/robot.log
.runtime/offline/supervisor.log
```

`Missing local files` — installerni takrorlang. `port already ... running` — ikkinchi nusxani ochmang, mavjud servisdan foydalaning yoki uni to‘xtating. `Permission denied` — qayta login/reboot qiling va `groups` orqali `dialout`, `video`, `audio`, `i2c` guruhlarini tekshiring. `Python 3.13` assertion’i — eski installer: `git pull --ff-only` va `bash INSTALL_RPI5.sh` ni takrorlang. Yangi installer Pi uchun alohida 3.11 muhit yaratadi.

## 8. Yangilash va ma’lumotlar

Avval `Ctrl+C` yoki `bash deploy/offline/service.sh stop` bilan dasturni to‘xtating. Shaxsiy bemor ma’lumotlari `uzmax_server/data` ichida; zaxira nusxasini xavfsiz joyga oling. Keyin:

```bash
cd ~/robomed
git pull --ff-only
bash INSTALL_RPI5.sh
```

Model litsenziyalari va kelib chiqishi `deploy/offline/model-notices` va `models/offline` ichida. InsightFace’ning tayyor yuz modellari uchun tadqiqot/notijoriy foydalanish shartlarini tekshiring; tijoriy tarqatish uchun tegishli ruxsat kerak. Dastur klinik tashxis bermaydi; termal sensor natijasi tibbiy o‘lchov o‘rnini bosmaydi.

Windows CPU’da bajarilgan tekshiruvlar Pi ARM64, Hailo, mikrofon va kamera apparat sinoviga teng emas. Pi qurilmasida sinov bajarilmaguncha tezlik va nutq aniqligi haqida raqamli va’da berilmaydi.
