# RoboMed — Qwen3.7 Flash tejamkor sozlamalari

2026-12-19 kuni OpenRouter katalogida `qwen/qwen3.7-flash` borligi va `reasoning`, `tools`, `max_tokens` parametrlarini qo‘llashi tekshirildi. Asosiy narx: **$0.03 / 1 mln input**, **$0.13 / 1 mln output**. 32 000 input tokendan boshlab boshqa tariflar bor; narxni [model sahifasi](https://openrouter.ai/qwen/qwen3.7-flash) va [API katalogi](https://openrouter.ai/api/v1/models) orqali tekshiring.

## Tavsiya etilgan sozlama

RoboMed Settings’da quyidagilarni tanlang va Save settings bosing:

| Maydon | Qiymat |
|---|---|
| STT | UzVoiceLab |
| TTS | Fotima hamshira / UzVoiceLab |
| LLM | OpenRouter |
| OpenRouter model | `qwen/qwen3.7-flash` |
| Javob token limiti | `256` |
| Oxirgi suhbat davrlari | `4` |
| Reasoning | O‘chirilgan |

Qwen tejamkor pullik tanlov; `openrouter/free` muqobil bepul yo‘l sifatida qoladi. Hech bir muvaffaqiyatsiz so‘rovdan keyin boshqa LLM modeliga yashirin o‘tish yo‘q. Kalitni yuqoridagi qiymatga almashtirmang: haqiqiy `OPENROUTER_API_KEY` o‘zining parol maydonida turadi.

Yangi qiymatlar keyingi javobda olinadi. `.env` faylini qo‘lda o‘zgartirsangiz serverni qayta boshlang:

```dotenv
LLM_PROVIDER=openrouter
OPENROUTER_MODEL=qwen/qwen3.7-flash
OPENROUTER_MAX_TOKENS=256
OPENROUTER_HISTORY_TURNS=4
OPENROUTER_REASONING=false
```

API so‘roviga `reasoning: {enabled:false}` yuboriladi. Faqat reasoning natijasini yashirish uni o‘chirish degani emas. [OpenRouter reasoning parametrlari](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens).

Oldingi tarixdan oxirgi to‘rtta user davri va ularga bog‘liq javoblar olinadi. Qo‘shimcha 12 000 belgi chegarasi eski to‘liq davrlarni olib tashlaydi. Tizim ko‘rsatmasi, eng yangi savol va ayni so‘rovning tool natijalari kesilmaydi; demak bu barcha input tokenlariga qat’iy limit emas. Bosh og‘rig‘i davomiyligi va tanlangan shifokor ilovaning alohida suhbat kontekstida saqlanadi.

## $3 oylik byudjet haqida

**$3 bir oyga aniq yetadi degan kafolat yo‘q.** Hisob input/output ulushi, so‘rovlar soni, tarix, tizim ko‘rsatmasi, tool sxemalari va joriy tarifga bog‘liq. Masalan, har so‘rovga jami 3 000 input va 150 output token deb olinsa:

```text
3 000 × $0.03 / 1 000 000 + 150 × $0.13 / 1 000 000
= $0.0001095 / so‘rov
$3 / $0.0001095 ≈ 27 397 so‘rov
```

Bu faqat LLM uchun shartli hisob; UzVoice STT/TTS to‘lovi, kredit xaridi komissiyasi, ko‘p bosqichli tool so‘rovlari va yuqori tarifli kontekstlar kiritilmagan. Modelning multimodal imkoniyati bo‘lsa-da, joriy RoboMed LLM suhbatga matn yuboradi; kameraning barcha tasvirlari ushbu hisobga avtomatik kirmaydi.

[OpenRouter API key sozlamalari](https://openrouter.ai/settings/keys) da kalitning **Credit limit = 3 USD** qiymatini belgilang. Har oy yangilanish kerak bo‘lsa **monthly reset** tanlang; reset belgilanmasa bu oylik emas, umumiy limit bo‘ladi. Ilovadagi token limitlari OpenRouter hisob limitini o‘zgartirmaydi. 2026-12-19 tekshiruvida joriy kalit limiti $2, reset esa yo‘q edi; ushbu yangilanish hisob limitini o‘zgartirmadi. [Rasmiy limit hujjati](https://openrouter.ai/docs/api/reference/limits).

## Tekshirish

```bash
cd ~/robomed
bash START_RPI5_CLOUD.sh --test-api
```

Qwen bilan haqiqiy API sinovi `tts/stt/llm ok:true` qaytardi. RoboMed sintetik ovozli sinovida sakkiz partial, yakuniy matn, Qwen javobi va Fotima ovozining 663 552 bayti olindi. Bular vaqt va aniqlik kafolati emas; mikrofon/karnay hamda RPi’da alohida tekshiring. [RPi 5 uchun barcha o‘rnatish buyruqlari](RPI5_UZVOICE_OPENROUTER_INSTALL_UZ.md).
