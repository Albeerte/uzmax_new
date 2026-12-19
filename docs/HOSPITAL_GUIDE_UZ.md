# RoboMed shifoxona yo‘riqchisi

Ilovada **Shifoxona & Xarita** sahifasini oching. Dastlabki baza — 14 bo‘lim, 3 qavatli **namunaviy shifoxona**. RoboMed 1-qavatdagi asosiy kirish eshigi oldida turadi. Xonalar, shifokorlar va yo‘llar haqiqiy klinika sifatida tasdiqlanmagan; ular interfeysda namuna deb belgilangan.

## Chat va navbat

- «Boshim og‘riyapti, qaysi shifokorga boray?» — dastlabki ko‘rik va tegishli xona haqida javob, avtomatik navbat o‘zgarmaydi.
- «Qabul shifokorining telefoni?» — bazadagi telefon; bo‘sh bo‘lsa kiritilmaganligini aytadi.
- «U qaysi xonada, qanday boraman?» — avvalgi shifokorni eslab, kirishdan yo‘l va xaritani ko‘rsatadi.
- «Yo‘lni ayt», «Nevrologga boradigan yo‘lni ko‘rsat» — yo‘lning barcha qadamlari chat javobida raqamlangan holda chiqadi va ovozda o‘qiladi. Xaritani alohida ochish shart emas. Burilishlar xaritadagi yo‘ldan hisoblanadi. Manzil aytilmasa qaysi shifokor/xona kerakligini so‘raydi.
- «Navbatim nechanchi, qancha kutaman?» — mavjud navbatni o‘qiydi, yangi navbat yaratmaydi.
- «Terapevtga navbatga yozing» — ro‘yxatdan o‘tgan bemorni yozadi. Avvalgi avtomatik qabul navbati tegishli shifokorga ko‘chiriladi; takroriy yozuv yaratilmaydi.
- «Yangi bemor» — alohida ro‘yxatga olishni boshlaydi va oldingi bemor kontekstini tozalaydi.

Shifokor, telefon, yo‘l, ichki tartib va asosiy ma’lumotnomalar LLM kalitisiz ham javob beradi. Erkin suhbat uchun ishlaydigan DeepSeek kaliti, ovoz uchun esa tanlangan STT/TTS xizmati kerak. Lokal javob mexanizmi bulutli AI mavjudligini anglatmaydi.

Chatdagi raqamlar o‘zgarmaydi; o‘zbekcha ovozga yuboriladigan matn alohida tayyorlanadi. Masalan, `3-qavatga` — «uchinchi qavatga», `305-xonaga` — «uch yuz beshinchi xonaga», `103` — «bir nol uch». Telefonlar guruhlarga ajratilib, boshidagi va oxiridagi nollar saqlanadi. Yo‘l ro‘yxati «birinchi qadam», «ikkinchi qadam» deb o‘qiladi. Kasrli haroratlar qiymati saqlangan holda so‘zga aylantiriladi. Boshqa tillardagi matn shu o‘zbekcha qoidalar bilan o‘zgartirilmaydi.

Endpointlar, ovoz oqimi protokoli va ulanish misollari: [barcha API’lar qo‘llanmasi](ROBOMED_API_UZ.md).

Kutish vaqti — faol navbat va sozlangan o‘rtacha qabul davomiyligidan hisoblangan taxmin, kafolatlangan qabul vaqti emas. Shifokorning ish jadvali javobga qo‘shilmaydi.

## Haqiqiy klinikaga moslash

**Shifoxona & Xarita → Sozlash** bo‘limida muassasa nomi, manzili, shifokorlar va telefonlarni kiriting. Telefonlar dastlab bo‘sh. Registratura telefoni qabul shifokori telefoni bo‘sh bo‘lganida umumiy kontakt sifatida ishlatiladi.

Xonalar, qavatlar, yo‘llar va ichki tartib uchun JSON tahriri bor. Xona raqami, shifokor qavati va xarita nuqtalari o‘zaro mos bo‘lishi shart. Har bir xonaga robot joyidan yo‘l bo‘lsin; liftli yo‘nalishni ham tekshiring. Haqiqiy rejaga moslamasdan demo belgisini o‘chirmang. O‘zgarishlar faqat lokal operator tomonidan saqlanadi.

Standart namuna: `uzmax_server/config/hospital.json`. Operator o‘zgarishlari: `uzmax_server/data/hospital_config.json` (Git’ga kirmaydi). Yangilashda operatsion konfiguratsiya saqlanadi. Shifokor IDlarini almashtirmang: ular mavjud navbatga bog‘langan. Yangi xona xaritada ko‘rinishi uchun `rooms`, `nodes`, `edges` va `doctors` qismlarini birga moslang.

## Dorilar

**Dorilar reyestri** [O‘zbekiston farmatsevtika mahsulotlari xavfsizligi markazining rasmiy reyestri](https://uzpharm-control.uz/registry/drugs) bo‘yicha qidiradi. Retsept holati reyestr yozuvidan olinadi, taxmin qilinmaydi. Nom, faol modda, shakl, mahsulot kuchi, ishlab chiqaruvchi va guvohnoma ko‘rsatiladi. Bir nom turli shakl va ishlab chiqaruvchilarda bir nechta yozuvga ega bo‘lishi mumkin.

Mahsulot kuchi shaxsiy qabul dozasi emas. Ro‘yxatdan o‘tganlik dorixonada mavjudlik, bemorga moslik yoki mutlaqo zararsizlikni bildirmaydi. Yosh, allergiya, homiladorlik, boshqa dorilar va kasalliklarni farmatsevt yoki shifokor bilan tekshirish kerak. [SSV: retsept holatini tekshirish xizmati](https://gov.uz/oz/ssv/news/view/111646).

Qidiruvga faqat kiritilgan dori nomi yuboriladi; bemor kartasi yoki suhbat tarixi yuborilmaydi. Ayrim keng tarqalgan lotincha nomlar reyestrdagi kirillcha faol moddaga moslanadi; boshqa nom topilmasa kirillcha yoki faol modda bilan qidiring.

Internet uzilsa, faqat oldin ochilgan qidiruv sahifasi saqlangan vaqti bilan ko‘rsatiladi va eskirgan bo‘lishi mumkinligi yoziladi. Bu to‘liq oflayn dori bazasi emas.

## Birinchi yordam

`uzmax_server/config/medical_reference.json` umumiy ma’lumot, ehtiyot choralari va NHS, St John Ambulance, WHO hamda O‘zbekiston rasmiy manbalari havolalarini saqlaydi. Klinikaga joriy qilishdan oldin mazmunini mas’ul shifokor tekshirishi kerak. Tizim tashxis yoki shaxsiy retsept bermaydi.

Xavfli alomatlar aniqlansa, nom so‘rash yoki navbatga yozishdan oldin xodimni chaqirish va **103** haqida javob beriladi. Bu oddiy matn qoidalari bo‘yicha yordamchi yo‘riqnoma, barcha favqulodda holatlarni taniydigan tibbiy saralash tizimi emas. [O‘zbekistonda shoshilinch yordam — 103](https://gov.uz/oz/advice/63/document/1090).

## Tekshirish

```bash
.venv/bin/python -m unittest discover -s tests -p test_hospital_knowledge.py
.venv/bin/python -m unittest discover -s tests -p test_medicine_registry.py
.venv/bin/python -m unittest discover -s tests -p test_patient_checkin.py
```

Oxirgi testlar vaqtinchalik bemor/yuz/navbat bazasidan foydalanadi va bulutli xizmatlarni taqlid qiladi. Haqiqiy kamera, bemor xavfsizligi va shifoxona yo‘llari alohida joyida tekshiriladi.
