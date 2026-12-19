# Qo‘l harakat paytida qaltirasa

2026-12-19 yuborilgan ikki video ko‘rib chiqildi: qisqa videoda barmoqlar bukilgan holatdan ochiladi, uzunida qo‘l bo‘g‘imlari va yig‘ma ko‘rinadi. Kamera ham siljiydi; tasvirdan servo quvvati, real signal impulsi yoki aniq tebranish chastotasini o‘lchab bo‘lmaydi. Ovoz bu tekshiruvda tahlil qilinmagan. Foydalanuvchi qaltirash faqat harakat paytida ekanini tasdiqladi.

## Sababni ajratish

1. **Quvvatni yuk ostida tekshirish.** Servo ishlayotganda kuchlanishni regulyator chiqishida ham, servo ulagichida ham o‘lchang. Keskin pasayish bo‘lsa regulyatorning tok cheklovi, simlar va ulagichlarni tekshiring. 12 servoni USB yoki Pi 5 V chiqishidan quvvatlamang. Siz tasdiqlagan liniyalar: DS5160 — 8.4 V, DS3235 — 7.4 V; plataning aniq yorlig‘iga moslang. Regulyatorning kerakli amperini stall toki va bir vaqtdagi yuklamasiz aniq aytib bo‘lmaydi.
2. **Bitta servo va mexanizm.** Qo‘lni tayanchga qo‘ying, quvvatni uzing, muammoli barmoq/bo‘g‘im tortqisini bo‘shating yoki ajrating. Ulanishlarni faqat quvvatsiz o‘zgartiring. Qayta sinovda birgina servoni, chegaralardan uzoqda kichik yurishda ishlating. Yuksiz silliq, yig‘ilganida titrasa tortqi tarangligi, ishqalanish, qiyshaygan o‘q va bo‘sh birikmalarni tekshiring.
3. **Sekin va kichik yurish.** Robot → USB · 12 servo panelida **Keyingi harakat tezligi → 10°/s · Sekin sinov → Tezlikni qo‘llash** ni tanlang. Bu `HAND SPEED 10` bilan kelgusi buyruqlar tezligini cheklaydi; ARM qilmaydi, yangi harakat boshlamaydi va allaqachon ketayotgan trayektoriyani o‘zgartirmaydi. Qo‘l tayanchda va hudud bo‘sh bo‘lsin. Keyin bitta bo‘g‘imni chegaralardan uzoqda 2–5° yurish bilan kuzating. Home/0°/180° ga birdan yubormang: dasturiy chegaralar haqiqiy mexanik yurish tasdig‘i emas.
4. **Signal va buyruq manbasi.** ESP32 va servo quvvatining GND’i umumiy bo‘lsin; servo + liniyasi ESP32 GPIO/VIN yoki USB’ga kirmasin. Signal simini motor/quvvat simlaridan uzoqroq o‘tkazing. Bir vaqtda bitta boshqaruv dasturidan foydalaning. `HAND STATUS` dagi target o‘zi almashayotgan bo‘lsa, buyruqlar oqimini tekshiring. Target o‘zgarmasa ham servo real holati bundan o‘lchanmaydi; zarur bo‘lsa osiloskop/logic analyzer bilan signalni tekshiring.

`HAND STOP` harakat trayektoriyasini muzlatadi va oxirgi signalni ushlab turadi; quvvat yoki taranglik muammosini bartaraf etmaydi. `HAND DISARM` signalni o‘chiradi va qo‘l tushishi mumkin — faqat mexanik tayanch bilan. Qizish, kuchli g‘uvillash yoki tiralish bo‘lsa sinovni davom ettirmang.

## Kodda hozir nima bor

`hand/hand.ino` ESP32 apparat LEDC bilan 50 Hz signal chiqaradi; buyurilgan impuls o‘zgarmasa qayta yozmaydi. `hand_core.h` trayektoriyani silliq boshlab/tugatadi va tezlikni cheklaydi. Lekin bu ichki servo konturini, reduktor bo‘shligini yoki quvvat pasayishini o‘lchamaydi. Video asosida chastota, impuls chegaralari yoki barcha servo burchaklarini taxmin bilan almashtirish to‘g‘ri emas. Hozir qurilmaga firmware yozilmagan va jismoniy buyruq yuborilmagan.

Operator hali regulyator modeli/amperi va harakat paytidagi kuchlanishni bermagan. Shu qiymatlar, qaysi R1..R6/L1..L6 kanal titrayotgani va yuksiz sinov natijasi keyingi tuzatishni belgilaydi.

Manbalar: [Pololu — servo impulsidagi jitter](https://www.pololu.com/blog/17/servo-control-interface-in-detail), [Pololu — servo quvvati](https://www.pololu.com/docs/0J40/7.a), [Adafruit — servo GND ulanishi](https://learn.adafruit.com/using-servos-with-circuitpython/hardware), [Adafruit — ishga tushishdagi tok va kuchlanish pasayishi](https://learn.adafruit.com/adafruit-arduino-lesson-14-servo-motors/if-the-servo-misbehaves).
