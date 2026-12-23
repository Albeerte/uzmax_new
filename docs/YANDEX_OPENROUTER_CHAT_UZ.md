# RoboMed: Yandex STT/TTS + OpenRouter

Joriy bulut profili: Yandex SpeechKit jonli STT (`yandex_stream`), Yandex `yulduz` ovozi (`friendly`) va OpenRouter. O‘zbekcha gap davomida `STT Partial` keladi, gap tugagach yakuniy matn suhbatga uzatiladi. Ovoz PCM orqali uzatiladi.

v2026.12.23.2 dan qo‘shimcha shovqin tasnifi va Gemini audio qayta tekshiruvi o‘chirilgan. Eski `ROBOMED_GEMINI_FOCUS=1` yozuvi yoki brauzerning eski `focus/noisy` belgisi bu tekshiruvni yoqmaydi. Asosiy STT, pauza aniqlash va jonli suhbat ishlashda davom etadi.

## RPi 5’da o‘rnatish yoki yangilash

Ishlayotgan RoboMed jarayonini avval to‘xtating. Buyruqlar mavjud `~/robomed` loyihasi uchun:

```bash
cd ~/robomed
git pull --ff-only
bash INSTALL_RPI5_CLOUD.sh

if [ ! -f uzmax_server/.env ]; then
  cp deploy/cloud/cloud.example.env uzmax_server/.env
fi

.venv/bin/python - <<'PY'
from dotenv import set_key
settings = {
    'STT_PROVIDER': 'yandex_stream',
    'TTS_PROVIDER': 'yandex',
    'LLM_PROVIDER': 'openrouter',
    'OPENROUTER_MODEL': 'qwen/qwen3.7-flash',
    'OPENROUTER_MAX_TOKENS': '256',
    'OPENROUTER_HISTORY_TURNS': '4',
    'OPENROUTER_REASONING': 'false',
    'YANDEX_TTS_VOICE_UZ': 'yulduz',
    'YANDEX_TTS_ROLE_UZ': 'friendly',
    'YANDEX_TTS_SAMPLE_RATE': '48000',
}
for key, value in settings.items():
    set_key('uzmax_server/.env', key, value, encoding='utf-8-sig')
print('Yandex STT/TTS va OpenRouter tanlandi.')
PY

chmod 600 uzmax_server/.env
.venv/bin/python deploy/cloud/configure.py
.venv/bin/python deploy/cloud/run.py --check
.venv/bin/python deploy/cloud/run.py --test-api
bash RUN_RPI5_CLOUD.sh
```

`configure.py` Yandex va OpenRouter kalitlarini yashirin kiritadi. Mavjud kalitni saqlash uchun Enter bosing. Service-account API kalitida Yandex papka ID’si majburiy emas. UzVoiceLab yoki DeepSeek kaliti bu profil uchun talab qilinmaydi. OpenRouter modelidan foydalanish uchun hisobda yetarli balans bo‘lishi kerak.

Pi brauzerida [RoboMedni oching](http://127.0.0.1:1324/), mikrofon va audio ijrosiga ruxsat bering. Settings’da STT, TTS va LLM tanlovlari saqlanib qoladi. Oldingi UzVoiceLab yo‘riqnomasidagi sozlash blokini qayta bajarsangiz, nutq provayderlari UzVoiceLab’ga almashadi.

## Suhbatdagi holatlar

- Yangi bemor: ism-familiyani so‘rash → tasdiqlash → yetarli kamera namunasi mavjud bo‘lsa ro‘yxatdan o‘tkazish. Kamera namunasi yetmasa muvaffaqiyat deb aytilmaydi.
- “Boshqa bemorni ro‘yxatdan o‘tkazmoqchiman” alohida ro‘yxatni boshlaydi. Oldingi bemor tarixi va shikoyat konteksti yangi bemorga o‘tmaydi. Bir bemorning takroriy yuz kadri suhbatni tozalamaydi.
- Tizim yuzdan tanigan bemorning mavjud faol navbatini saqlaydi; faol navbat bo‘lmasa qabul shifokoriga avtomatik yozadi. Bu avvalgi tanib olish qoidasi saqlangan.
- Shifokor, xona, yo‘l, telefon va navbat tartibi haqidagi savollar navbatni o‘zgartirmaydi. Shifokor tanlashning o‘zi yozilish buyrug‘i emas.
- Qisqa “ha” faqat undan oldingi navbat taklifiga javob bo‘lsa yozishga rozilik hisoblanadi. Mavzu almashsa eski taklif yopiladi. “Yozmang”, “qo‘shmang”, “olmang”, “xohlamayman” yangi yozuv yaratmaydi; mavjud yozuvni bekor qilmaydi.
- Bosh og‘rig‘ining aytilgan davomiyligi yoki boshlanish vaqti esda qoladi. Qo‘shimcha alomat haqidagi qisqa javob keyingi bosqichga olib o‘tadi. Shoshilinch belgilar oddiy navbatdan oldin tekshiriladi.
- Noma’lum dori nomi boshqa doriga taxminan almashtirilmaydi. Aniq nomi yoki faol moddasi aniqlashtiriladi; shaxsiy doza belgilanmaydi.
- Shifoxona bazasi namunaviy bo‘lsa javobda bu aytiladi. Kiritilmagan telefon, shifokor jadvali yoki xona uydirilmaydi. Mos savollarda RAG mahalliy manbalarni OpenRouter’ga uzatadi.

## Tekshiruv — v2026.12.21.1

151 ta Python testi va 12 ta JavaScript testi o‘tdi. Testlar ro‘yxatdan o‘tish, navbat, bemorlar ajratilishi, xarita, dori konteksti, favqulodda holatlar, provayder xatolari va ovoz oqimi shartnomalarini qamrab oladi.

Haqiqiy API sinovida sun’iy Yandex ovozi chat WebSocket’iga real vaqt tezligida uzatildi: gap tugashidan oldin 10 ta Partial yangilanish, yakuniy matn, OpenRouter javobi va 48 kHz Yandex `yulduz` ovozi olindi. Keyingi 7 ta matnli savolning barchasiga Yandex audio qaytdi. Javobni bekor qilib yangi savol berish ham eski javob qoldig‘isiz ishladi.

1280 × 800 ekran tekshiruvida tashqi vertikal scroll kuzatilmadi; Settings provayder tanlovlari brauzer testida saqlanib qayta o‘qildi. Bu UI testida apparat va sozlamalarni yozish so‘rovlari taqlid qilingan. Haqiqiy mikrofon, karnay, kamera va RPi apparatida joyida tekshiruv alohida bajariladi; yuqoridagi API sinovi Windows’da bajarilgan.

Yandex hujjatlari: [jonli STT va oraliq natijalar](https://aistudio.yandex.ru/en/docs/speechkit/stt/streaming), [`yulduz` ovozi va rollari](https://aistudio.yandex.ru/en/docs/speechkit/tts/voices).
