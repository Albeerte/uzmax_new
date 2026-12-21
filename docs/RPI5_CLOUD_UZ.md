# RoboMed — Raspberry Pi 5 uchun ovozli suhbat

Yandex SpeechKit nutqni matnga va javobni ovozga aylantiradi. Jonli matn uchun Yandex STT rejimini **Jonli matn** qilib qoldiring. Suhbat uchun OpenRouter yoki Gemini tanlanadi.

## O‘rnatilgan dasturni GitHub orqali yangilash

Serverni o‘z terminalida Ctrl+C bilan to‘xtating. Pi’dagi loyiha papkasida bajaring.

```bash
cd ~/robomed
git pull --ff-only origin main && bash START_RPI5_CLOUD.sh
```

Git mahalliy o‘zgarishlar sababli to‘xtasa, `git status` bilan ularni tekshiring. Maxfiy kalitlar saqlanadigan `uzmax_server/.env` Git orqali tarqatilmaydi. Versiyani Settings sahifasidan yoki `cat VERSION` bilan tekshiring.

## Birinchi o‘rnatish

```bash
git clone https://github.com/Albeerte/uzmax_new.git ~/robomed
cd ~/robomed
bash INSTALL_RPI5_CLOUD.sh
bash START_RPI5_CLOUD.sh
```

Raspberry Pi OS 64-bit kerak. Ilova uchun yangi guruh ruxsatlari qo‘shilgan bo‘lsa qayta login qiling. Oldin lokal servis ishlagan bo‘lsa 1324 portini bo‘shatish uchun `bash deploy/offline/service.sh stop` buyrug‘ini bajaring.

## Kalitlar

Pi brauzerida [RoboMed](http://127.0.0.1:1324/) sahifasini yangilang va **Settings** bo‘limini oching.

1. [Yandex SpeechKit](https://console.yandex.cloud/) kalitini kiriting. Hisobda STT va TTS ruxsatlari bo‘lishi kerak.
2. Suhbat uchun [OpenRouter](https://openrouter.ai/settings/keys) yoki [Google Gemini](https://aistudio.google.com/apikey) ni tanlang va tegishli kalitni kiriting. Gemini uchun boshlang‘ich model `gemini-3.1-flash-lite`.
3. **Saqlash** tugmasini bosing. Bo‘sh kalit maydoni avvalgi kalitni saqlaydi. Eski profildan o‘tganda ham tanlovni saqlang.
4. Chatda **Shovqinda Gemini** yoqilsa, shovqinli audio avval saqlangan Gemini kaliti orqali Google’ga yoki bu kalit bo‘lmasa OpenRouter orqali Gemini’ga uzatiladi. Bu funksiyani chatdagi belgi orqali o‘chirish mumkin.

## Tekshiruv

```bash
bash START_RPI5_CLOUD.sh --check
# Haqiqiy chaqiruvlar xizmat tarifiga ko‘ra pulli bo‘lishi mumkin.
bash START_RPI5_CLOUD.sh --test-api
```

## Lokal rejimga qaytish

API rejimi lokal launcher profilini o‘zgartirmaydi va yuklangan modellarni o‘chirmaydi. Model o‘rnatish tugagan bo‘lsa `bash START_RPI5.sh` bilan qaytish mumkin. Tugamagan bo‘lsa avval `bash INSTALL_RPI5.sh` ni davom ettiring. Bir portda ikki launcherni bir vaqtda ishga tushirmang.

Yuz modellari uchun [InsightFace pretrained model shartlari](https://github.com/deepinsight/insightface#license) amal qiladi.
