# RoboMed — Raspberry Pi 5 uchun ovozli suhbat

Yandex SpeechKit nutqni matnga va javobni ovozga aylantiradi. Jonli matn uchun Yandex STT rejimini **Jonli matn** qilib qoldiring. Suhbat uchun OpenRouter yoki Gemini tanlanadi.

## O‘rnatilgan dasturni GitHub orqali yangilash

Serverni o‘z terminalida Ctrl+C bilan to‘xtating. Pi’dagi loyiha papkasida bajaring.

```bash
cd ~/robomed
git pull --ff-only origin main && bash START_RPI5_CLOUD.sh
```

Git mahalliy o‘zgarishlar sababli to‘xtasa, `git status` bilan ularni tekshiring. Maxfiy kalitlar saqlanadigan `uzmax_server/.env` Git orqali tarqatilmaydi. Versiyani Settings sahifasidan yoki `cat VERSION` bilan tekshiring.

Avtomatik start quyidagi bo‘lim orqali o‘rnatilgan bo‘lsa, terminalda ikkinchi serverni ochmang. Yangilash:

```bash
cd ~/robomed
git pull --ff-only origin main
sudo systemctl restart robomed-cloud
```

## Birinchi o‘rnatish

```bash
git clone https://github.com/Albeerte/uzmax_new.git ~/robomed
cd ~/robomed
bash INSTALL_RPI5_CLOUD.sh
bash START_RPI5_CLOUD.sh
```

Raspberry Pi OS 64-bit kerak. Ilova uchun yangi guruh ruxsatlari qo‘shilgan bo‘lsa qayta login qiling. Oldin lokal servis ishlagan bo‘lsa 1324 portini bo‘shatish uchun `bash deploy/offline/service.sh stop` buyrug‘ini bajaring.

## Pi yoqilganda avtomatik start va to‘liq ekran

Raspberry Pi OS **Desktop 64-bit** va Chromium kerak. Avval yuqoridagi o‘rnatish va API sozlamalarini tugating. Ishlayotgan serverni o‘z terminalida **Ctrl+C** bilan to‘xtating; eski offline servis faol bo‘lsa `bash deploy/offline/service.sh stop` ni bajaring. Keyin Pi’ning odatiy ish stoli foydalanuvchisi bilan (**butun buyruqni sudo bilan ishlatmang**):

```bash
cd ~/robomed
git pull --ff-only origin main
bash AUTOSTART_RPI5_CLOUD.sh install --desktop-autologin
sudo reboot
```

Installer zarur tizim amallari uchun sudo so‘raydi. `--desktop-autologin` shu foydalanuvchining ish stolini parolsiz ochishni yoqadi: Pi yoqilgach foydalanuvchi kirishini kutmaydi. Bu sozlama avvaldan yoqilgan bo‘lsa yoki kirishni qo‘lda bajarishni xohlasangiz, parametrni tashlab keting.

Boot’da `robomed-cloud.service` oddiy foydalanuvchi nomidan 1324-portda ishlaydi. Xatodan keyin server qayta boshlanadi. Ish stoli ochilgach brauzer `/health` tayyorligini kutadi va `http://127.0.0.1:1324/` manzilini Chromium kiosk rejimida butun ekranga ochadi. API kalitlari va tanlangan provayderlar mavjud `uzmax_server/.env` dan o‘qiladi; systemd fayliga yozilmaydi. Internet kechiksa serverni ikkinchi marta ishga tushirish shart emas; ovozli API’lar uchun internet kerak.

Labwc ishga tushirish faylidagi mavjud buyruqlar saqlanadi. Mahalliy fayl yo‘q bo‘lsa `/etc/xdg/labwc/autostart` dagi tizim buyruqlari meros olinadi. X11/LXDE uchun XDG autostart yozuvi ham yaratiladi; ikkala yo‘l ishlasa ham fayl qulfi faqat bitta brauzerni ochadi. O‘zgargan mavjud fayllarga vaqt belgili `.robomed-backup-*` nusxa olinadi. Avval o‘rnatilgan foydalanuvchi `robomed-offline.service` keyingi boot’da port bilan to‘qnashmasligi uchun o‘chiriladi.

Chromium uchun alohida, doimiy `~/.config/robomed-cloud-chromium` profili ishlatiladi. **Birinchi ochilganda kamera va mikrofonga ruxsat bering**, audio zarur bo‘lsa Jonli suhbatni yoqing. Ruxsatlar shu profilda saqlanadi. Brauzer odatdagi xavfsizlik tekshiruvlari bilan ishlaydi. `Alt+F4` hozirgi kiosk oynasini yopadi; keyingi login/boot’da yana ochiladi.

```bash
# Holat va server logi
bash AUTOSTART_RPI5_CLOUD.sh status
journalctl -u robomed-cloud -f

# Brauzer logi (Labwc)
tail -n 50 ~/robomed/.runtime/cloud/kiosk.log

# Avtomatik startni o‘chirish va serverni to‘xtatish
bash AUTOSTART_RPI5_CLOUD.sh disable
```

`disable` boshqa desktop buyruqlarini, API kalitlarini, bemor ma’lumotlarini va brauzer profilini saqlaydi. Desktop autologin sozlamasi alohida qoladi; uni kerak bo‘lsa `sudo raspi-config` orqali o‘zgartiring. Chromium topilmasa `sudo apt install chromium` ni bajaring. Lite tizimiga avval Desktop o‘rnatish kerak.

Labwc kiosk yo‘li [Raspberry Pi rasmiy qo‘llanmasiga](https://www.raspberrypi.com/tutorials/how-to-use-a-raspberry-pi-in-kiosk-mode/) mos. Windows’da boshqariladigan sinovlar, Linux CI’da systemd/desktop yozuvlari va jarayonlararo qulf tekshiriladi. Haqiqiy RPi qayta yoqilishi, monitor, audio va kamera ruxsatlari joyida sinalmagan.

## Kalitlar

Pi brauzerida [RoboMed](http://127.0.0.1:1324/) sahifasini yangilang va **Settings** bo‘limini oching.

1. [Yandex SpeechKit](https://console.yandex.cloud/) kalitini kiriting. Hisobda STT va TTS ruxsatlari bo‘lishi kerak.
2. Suhbat uchun [OpenRouter](https://openrouter.ai/settings/keys) yoki [Google Gemini](https://aistudio.google.com/apikey) ni tanlang va tegishli kalitni kiriting. Gemini uchun boshlang‘ich model `gemini-3.1-flash-lite`.
3. **Saqlash** tugmasini bosing. Bo‘sh kalit maydoni avvalgi kalitni saqlaydi. Eski profildan o‘tganda ham tanlovni saqlang.
4. Qo‘shimcha shovqin tasnifi va **Shovqinda Gemini** o‘chirilgan. Tanlangan STT natijasi to‘g‘ridan-to‘g‘ri suhbatga beriladi; shovqin sababli ikkinchi audio tekshiruvi qilinmaydi. Jonli suhbatda gap boshlanishi, pauza va gapni bo‘lish aniqlanadi. Brauzerning aks-sadoni kamaytirishi va oddiy shovqin bostirishi saqlangan.

## Tekshiruv

```bash
bash START_RPI5_CLOUD.sh --check
# Haqiqiy chaqiruvlar xizmat tarifiga ko‘ra pulli bo‘lishi mumkin.
bash START_RPI5_CLOUD.sh --test-api
```

## Lokal rejimga qaytish

API rejimi lokal launcher profilini o‘zgartirmaydi va yuklangan modellarni o‘chirmaydi. Model o‘rnatish tugagan bo‘lsa `bash START_RPI5.sh` bilan qaytish mumkin. Tugamagan bo‘lsa avval `bash INSTALL_RPI5.sh` ni davom ettiring. Bir portda ikki launcherni bir vaqtda ishga tushirmang.

Yuz modellari uchun [InsightFace pretrained model shartlari](https://github.com/deepinsight/insightface#license) amal qiladi.
