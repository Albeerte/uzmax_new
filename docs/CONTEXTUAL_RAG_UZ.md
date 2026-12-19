# RoboMed: vaziyatga qarab RAG

RAG — savolga tegishli bazaviy ma’lumotni topib, AI javobiga tayanch sifatida berish. RoboMed bu qidiruvni lokal bajaradi; javobni tanlangan OpenRouter/Qwen modeli tuzadi va Fotima ovozda o‘qiydi.

## Qachon ishlaydi?

1. Shoshilinch holat, ism tasdig‘i, aniq xona/yo‘l yoki navbat amali ilovaning mavjud tekshirilgan oqimidan o‘tadi. RAG o‘zi bemor ro‘yxati yoki navbatni o‘zgartirmaydi.
2. AI’ga o‘tadigan savolda shifoxona mavzusi yoki oldingi tibbiy mavzu bilan bog‘lanish bo‘lsa, tegishli bo‘laklar topiladi.
3. Qwen faqat shu javob uchun kerakli natijalarni oladi. Har safar butun shifokorlar ro‘yxati yuborilmaydi.
4. Oddiy salomlashuv va mavzuga aloqasiz savolda qidiruv o‘tkazib yuboriladi.

Misollar:

| Savol/vaziyat | Tayanch |
|---|---|
| “Suratimni saqlatishni xohlamasam nima bo‘ladi?” | Rozilik va maxfiylik qoidalari |
| Nevrolog haqida gapdan keyin “Uning raqami bormi?” | Oldingi tanlangan shifokorning mavjud kontakt ma’lumoti |
| Kuyishdan keyin “Nega muz qo‘ymaslik kerak?” | Oxirgi birinchi yordam kartasi |
| “Suratimni necha kun saqlaysiz?” | Maxfiylik qoidasi; aniq muddat yo‘qligi yashirilmaydi |
| “2+2 nechchi?” | RAG ishlamaydi |

## Ma’lumot qayerdan olinadi?

- Shifoxonaning joriy qoidalari, shifokor ismi, xona/qavat va operator kiritgan telefonlar.
- Mavjud xaritadan hisoblangan yo‘l ko‘rsatmalari.
- `medical_reference.json` dagi umumiy birinchi yordam va dori haqida ma’lumotnomalar; ularning mavjud manba havolalari javob ostida ko‘rsatiladi.
- Kerak bo‘lsa, faqat ayni bemorning bugungi faol navbati: navbat raqami, oldindagi odamlar soni, taxminiy kutish, shifokor va xona. Ism, telefon, yuz surati yoki boshqa bemorlar ro‘yxati RAG indeksiga qo‘shilmaydi.

Chat ostidagi **Tayanch manbalar** kartasi olingan qoidalar nomini yoki rasmiy manba havolasini ko‘rsatadi. Namunaviy shifoxona yozuvlari namunaviy deb belgilanadi. To‘liq dori reyestri RAG korpusiga ko‘chirilmagan; reyestr qidiruvi Dorilar bo‘limida alohida ishlaydi.

## RPi uchun ishlashi

Qidiruv BM25 usulidagi so‘z mosligi, ayrim o‘zbekcha qo‘shimchalarni normallashtirish va mavzu kontekstidan foydalanadi. Bu embedding/vektor modeli emas. Ko‘pi bilan **4 ta to‘liq bo‘lak**, promptga ko‘pi bilan **6 500 belgi** olinadi. Sig‘maydigan bo‘lak kesilmaydi: ogohlantirish yoki ma’no yarim qolmasligi uchun butunlay chiqariladi. Tizim ko‘rsatmasi va tool sxemalari bu RAG chegarasidan tashqari.

Operator shifoxona konfiguratsiyasini saqlasa, keyingi qidiruv joriy obyektni ishlatadi; qayta indekslash yoki model yuklash talab qilinmaydi. Paketdagi tibbiy ma’lumotnoma tahrirlanganda serverni qayta boshlang. RPi’da haqiqiy kechikish qurilma va yuklanishga bog‘liq.

## Chegaralar

Tibbiy ma’lumotnoma `clinician_reviewed:false` holatida. RAG bu ma’lumotni klinik jihatdan tasdiqlangan qilib qo‘ymaydi, tashxis yoki individual doza bermaslik qoidasi saqlanadi. Yetishmagan telefon, xona, saqlash muddati yoki davolashni uydirmaslik modelga ko‘rsatiladi. Qidiruvdagi so‘z mosligi va generativ javob xato qilishi mumkin; shifoxona mas’uli haqiqiy ma’lumotlarni tekshirishi kerak.

Natijalar modelga JSON ma’lumot sifatida uzatiladi; matn ichidagi buyruqlarni bajarmaslik alohida ko‘rsatiladi. Bu barcha prompt-injection holatlariga kafolat emas. UI manba matnini HTML sifatida bajarmaydi.

Boshlanish vaqti (“ertalabdan”, “kechadan”) raqamli davomiylikdan alohida saqlanadi. Tasdiqlanmagan dori nomi RAG’da ham `unverified_medicine` sifatida beriladi: boshqa preparatga taxmin bilan almashtirilmaydi. [Bosh og‘rig‘i va dori savoli misoli](MEDICINE_CHAT_LOGIC_UZ.md).

## Yangilash va tekshirish

```bash
cd ~/robomed
git pull --ff-only
# Avval ishlayotgan serverni Ctrl+C bilan to‘xtating.
bash START_RPI5_CLOUD.sh --check
bash START_RPI5_CLOUD.sh
```

Yangi Python paketi yoki model kerak emas. Login servisi o‘rnatilgan bo‘lsa, qo‘lda start o‘rniga `systemctl --user restart robomed-cloud.service` bajaring. Brauzerda `Ctrl+F5`.

```bash
.venv/bin/python -m unittest discover -s tests -p test_contextual_rag.py
.venv/bin/python -m unittest discover -s tests -p test_patient_checkin.py
```

2026-12-19 haqiqiy sinovida Qwen rozilik qoidasidan javob berdi, bazada bo‘lmagan surat saqlash muddatini aytmadi va oddiy arifmetikada RAG’ni ishlatmadi. Uch javobda ham Fotima audiosi olindi, provider xatosi kuzatilmadi. Bu bir nechta namunadan iborat tekshiruv; barcha vaziyatlardagi aniqlik kafolati emas.
