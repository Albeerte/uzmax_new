# Suhbat mantiqi: bosh og‘rig‘i, dori nomi va boshlanish vaqti

Bu holat foydalanuvchi bergan suhbat asosida regressiya misoli sifatida qo‘shildi. Misol dori tavsiyasi yoki shaxsiy bemor qaydi emas.

## 1. Shikoyat bilan birga umumiy dori savoli

```text
Bemor: Meni boshim og‘riyapti, nima qilsam bo‘ladi, qanday dori ichay.
```

Kutilgan mantiq: bosh og‘rig‘i konteksti ochiladi. Umumiy “hamma uchun zararsiz dori yo‘q, dori nomini ayting” shabloniga o‘tilmaydi. Dori tanlashda yosh, allergiya va boshqa dorilar hisobga olinishi aytiladi; boshlanish vaqti hali noma’lum bo‘lsa shu haqda bitta savol beriladi. Shaxsiy doza yoki retsept tuzilmaydi.

## 2. Noma’lum dori va allaqachon aytilgan boshlanish vaqti

```text
Bemor: Prostomol ichmoqchiman, nima deb o‘ylaysan? Yordam beradimi?
       Boshim og‘rishiga. Ertalabdan boshlandi.
```

Kutilgan javob mazmuni:

> Bosh og‘rig‘i ertalabdan boshlanganini tushundim. “Prostomol” nomidagi dorini ishonchli aniqlay olmadim; bosh og‘rig‘iga yordam berishini tasdiqlay olmayman. Qutisidagi aniq nomi yoki faol moddasini ayta olasizmi?

Nom paratsetamol yoki boshqa doriga taxmin bilan almashtirilmaydi. Tasdiqlanmagan preparatga indikatsiya yoki doza biriktirilmaydi. “Ertalabdan” foydalanuvchi aytgan nisbiy boshlanish vaqti sifatida saqlanadi; undan aniq soat yoki necha soat o‘tganligi o‘ylab topilmaydi. “Qachondan beri?” qayta so‘ralmaydi.

“Dozasi qancha?” kabi keyingi savolda ham dori aniqlanmaguncha nom/faol modda aniqlashtiriladi. Bemor aniq ma’lum nomni aytsa, mavjud ma’lumotnoma va ogohlantirishlar ko‘rsatiladi. Yangi dori bazaga avtomatik tasdiqlangan yozuv bo‘lib qo‘shilmaydi.

## Suhbat holati

- `headache.duration`: foydalanuvchi aytgan raqamli davomiylik.
- `headache.onset`: ertalab, kecha va boshqa tanilgan nisbiy boshlanish belgisi.
- `pending_medicine`: hali tasdiqlanmagan nom.

Holat shu suhbatga tegishli. Yangi bemor oqimida avvalgi kontekst tozalanadi. RAG boshlanish va tasdiqlanmagan nomni farqlab oladi. Shoshilinch belgilar bo‘lsa ularning mavjud oqimi dori aniqlashtirishdan oldin ishlaydi. Bu axborot savollari navbatni o‘zi o‘zgartirmaydi.

Umumiy bosh og‘rig‘i ma’lumotnomasi [NHS](https://www.nhs.uk/symptoms/headaches/) va dori nomini tekshirish uchun [O‘zbekiston rasmiy reyestri](https://uzpharm-control.uz/registry/drugs) havolalariga tayanadi. Ushbu tuzatishda “Prostomol” uchun tasdiqlangan tibbiy ko‘rsatma qo‘shilmadi.

## Tekshirish

```bash
.venv/bin/python -m unittest discover -s tests -p test_hospital_knowledge.py
.venv/bin/python -m unittest discover -s tests -p test_patient_checkin.py
.venv/bin/python -m unittest discover -s tests -p test_contextual_rag.py
```
