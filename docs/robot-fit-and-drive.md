# RoboMed mexanika va avto yurish

## 1 metrlik profil va bosh tutqichi

`sites/axon-design/dist/axon_symmetric.glb` o‘lchovlari millimetrga o‘tkazildi.

| Qism | Pastki Z | Yuqori Z | Uzunlik |
| --- | --- | --- | --- |
| 20 × 20 profil | 9 | 1049 | 1040 mm |
| Servo head holder | 1034 | 1082 | 48 mm |

Sizning profilingiz 1000 mm. Qo‘shimcha pastga tushirish masofasini `d` mm deb olsak, tutqichga qo‘shiladigan uzunlik `40 + d` mm, hisobiy umumiy uzunlik `88 + d` mm bo‘ladi. Hisob asl bosh balandligi va 15 mm kirish masofasiga asoslangan.

Qo‘shimcha siljish 0 mm bo‘lsa, tutqichni 40 mm uzaytirish va 88 mm umumiy uzunlik kerak. Profil pastki uchini modeldagi Z=9 dan Z=0 ga tushirish 9 mm qo‘shimcha siljish beradi. Bu holatda uzaytirish 49 mm, umumiy uzunlik 97 mm chiqadi. Haqiqiy pastki tayanch joyini o‘lchab `d` ni aniqlang. 3D Studiodagi “Bosh tutqichi” hisoblagichi shu formulani ishlatadi. Rasmda ma’qullangan bel birikmasi hisobning vizual asosi sifatida olindi.

## NEMA 17 va TMC2209

`movements/move.ino` v5 mavjud STEP/DIR/EN pinlari va v4 buyruqlariga asoslangan.

| Signal | Chap drayver | O‘ng drayver |
| --- | --- | --- |
| STEP | GPIO 18 | GPIO 22 |
| DIR | GPIO 19 | GPIO 23 |
| EN, LOW faol | GPIO 21 | GPIO 25 |

TMC2209 STEP/DIR rejimida ishlatiladi. Motorning faza juftlarini drayverning motor chiqishlariga ulang. Quvvat, tok chegarasi va microstep sozlamasi motoringiz hamda drayver moduliga mos bo‘lishi kerak. NEMA 17 belgisi korpus o‘lchamini bildiradi. Haqiqiy tok, aylantirish momenti va robotning tortish qobiliyati uchun motorning to‘liq modeli va yuklama sinovi kerak.

Avto yo‘nalish amaldagi paneldagi oldinga tugmasiga moslangan. U hozir `MOVE BACK` yuboradi. `AUTO_USES_MOVE_BACK` shu holatni saqlaydi. G‘ildiraklar ko‘tarilgan sinovda oldinga yo‘nalishni tasdiqlang.

## HC-SR04 ulanishi

Bu pinlar amaldagi firmware’dagi klassik ESP32 uchun tanlandi.

| HC-SR04 | Ulanish |
| --- | --- |
| VCC | Mos 5 V manba |
| GND | MOVE ESP32 va drayver signallari bilan umumiy GND |
| TRIG | GPIO 32 |
| ECHO | 10 kΩ orqali GPIO 34 tuguniga, tugundan 15 kΩ orqali GND |

5 V ECHO signalida bo‘lgich tuguni taxminan 3 V beradi. GPIO 34 kirish sifatida ishlatiladi. HC-SR04 o‘lchovi 70 ms davrda, impuls davomiyligi uzilish orqali olinadi. Dastur `pulseIn` va tugallanmagan serial satrini kutib STEP impulslarini to‘xtatib qo‘ymaydi.

## Avto rejim

Paneldagi “Sensorni tekshirish” masofa va firmware holatini ko‘rsatadi. Kamida uchta ketma-ket yangi o‘lchov 600 mm yoki uzoqroq yo‘lni ko‘rsatsa, “Avto boshlash” ishlaydi. Avto tezlik dastlab 25% bilan cheklangan. 500 mm yoki yaqinroq to‘siq, sensorning javob bermasligi yoki 250 ms dan eski o‘lchov STEP impulslarini to‘xtatadi. Aloqa uchun `MOVE PING` 100 ms davrda yuboriladi. 350 ms aloqa uzilishi ham to‘xtashga olib keladi.

To‘xtagandan keyin operator yana boshlashni bosadi. Ushbu rejim oldinga harakat va to‘siq oldida to‘xtashni bajaradi. Tormoz masofasi, tezlik va tortish haqiqiy robot yuklamasida tekshiriladi. Yon va orqa tomonni, chuqurlik va zinani kuzatish uchun qo‘shimcha sensorlar talab etiladi.

Panel oynasi fokusni yo‘qotsa yoki yashirilsa, boshlash holati bekor qilinib to‘xtash buyrug‘i yuboriladi. Firmware STEP impulslarini to‘xtatadi va EN chiqishini o‘chiradi. Fizik tormozlanish va motorning ushlab turish holati drayver hamda robot mexanikasida tekshiriladi.

Firmware’dagi yangi buyruqlar `MOVE STATUS`, `MOVE AUTO` va `MOVE ESTOP`. Eski qo‘lda boshqarish buyruqlari ham ishlaydi. 1 metrlik yurish va aniq burilish burchaklarini hisoblash uchun g‘ildirak diametri, yetakchi g‘ildiraklar oralig‘i, motorning qadam burchagi, microstep va reduktor nisbati o‘lchanadi.

## Tekshiruv va dastur yuklash

Firmware faqat kompilyatsiya orqali tekshiriladi. Ulangan robot bo‘lmagani uchun fizik yurish sinovi o‘tkazilmagan. Qurilma ulangach MOVE uchun v5 versiyasini tanlab yuklang. Birinchi yo‘nalish tekshiruvida g‘ildiraklar tayanch ustida bo‘lsin. Avto rejimdagi 500 mm chegara robotning haqiqiy to‘xtash masofasiga moslab sozlanadi.

Manbalar

- [Loyihaning GitHub manbasi](https://github.com/Albeerte/uzmax_new)
- [TMC2209 ishlab chiqaruvchi hujjati](https://www.analog.com/en/products/tmc2209.html)
- [HC-SR04 datasheet](https://cdn.sparkfun.com/datasheets/Sensors/Proximity/HCSR04.pdf)
- [ESP32 GPIO hujjati](https://docs.espressif.com/projects/esp-idf/en/latest/esp32/api-reference/peripherals/gpio.html)
