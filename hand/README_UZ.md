# RoboMed: Pi 5 → USB → ESP32 → 12 servo

Siz bergan `hands.ckt` ichidagi plata **klassik ESP32 CH340/WROOM**, 30-pin. USB Type-C — ulagich shakli; Pi bilan CH340 USB-UART orqali **115200 baud** da gaplashadi. Bu firmware ESP32-S3/C3 uchun emas. Klassik ESP32’da 16 ta LEDC kanal bor; 12 tasi servolarga ajratilgan. PCA9685 talab qilinmaydi. [Espressif LEDC hujjati](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/ledc.html)

## 1. Quvvat va ulanish

Siz tasdiqlagan ikkala model **180°**: **DS5160 60 kg — 8.4 V**, **DS3235 35 kg — 7.4 V**.

```text
Pi USB-A ── DATA USB-A → Type-C kabel ── ESP32 CH340
                                          │ GPIO signal × 12
                                          ▼
3S5P + BMS ── fuse ── 8.4 V regulyator ── DS5160 servo +
           └─ fuse ── 7.4 V regulyator ── DS3235 servo +

BMS chiqish − / regulyator OUT− / servo GND / ESP32 GND
                  └──── UMUMIY GND ────┘
```

**Sxemadagi tuzatish:** 8.4 V va 7.4 V manbalar minuslarini ESP32 GND bilan ulang. Servo toki uchun alohida, yetarli kesimdagi sim va umumiy taqsimlash nuqtasi ishlating; katta servo toki USB/ESP32 platasi orqali oqmasin. Ikki liniyaning **musbatlarini birlashtirmang**. Sxemadagi “12v Battery” umumiy komponent nomi; haqiqiy regulyator chiqishi kerakli kuchlanishga rostlanadi.

ESP32 USB’dan quvvatlansin. Sxemadagi alohida 5 V → VIN liniyasini USB’dan quvvatlanayotgan plataga ulamang: noma’lum platada USB 5 V liniyasiga teskari tok berishi mumkin. Servo + simlari ESP32 VIN/5V/3V3 yoki Pi GPIO’ga ulanmaydi. 3S batareyani servolarga to‘g‘ridan-to‘g‘ri ulamang.

Regulyator toki o‘sha liniyadagi servo **stall toklarining yig‘indisi + zaxira** bo‘yicha tanlanadi. 35/60 kg — moment belgisi, manba amperi emas. Aniq stall toki, sim kesimi va regulyator modeli bo‘lmagani uchun 5 A/10 A qiymati taxmin bilan berilmagan. Sug‘urtani sim/manbaga mos tanlang; regulyatorning ishga tushishdagi sakrashi ham servo kuchlanishidan oshmasin. Ulashdan oldin voltmetr bilan tekshiring.

Servo quvvatini uzadigan jismoniy kalit bo‘lsin. Quvvat uzilsa qo‘l bo‘shashi mumkin — yig‘mani tayanch bilan ushlang. Dasturiy STOP quvvatni uzmaydi.

## 2. Sizning pin xaritangiz

R/L — robotning o‘ng/chap qo‘li. Home/min/max avvalgi ishlagan RoboMed firmware’idan saqlangan; daftardagi ustidan tuzatilgan raqamlar asosida kengaytirilmagan.

| Servo | GPIO | Home | Min–max |
|---|---:|---:|---:|
| R1 | 13 | 90 | 90–180 |
| R2 | 12 | 180 | 0–180 |
| R3 | 14 | 90 | 90–180 |
| R4 | 27 | 0 | 0–180 |
| R5 | 26 | 0 | 0–110 |
| R6 | 25 | 0 | 0–110 |
| L1 | 33 | 100 | 0–100 |
| L2 | 32 | 0 | 0–90 |
| L3 | 23 | 90 | 0–90 |
| L4 | 22 | 0 | 0–180 |
| L5 | 21 | 180 | 60–180 |
| L6 | 19 | 90 | 0–90 |

`hands.ckt` da 8.4 V liniyasi GPIO 13/12/33/32 signallaridagi to‘rtta servoni; 7.4 V liniya qolgan sakkiztasini quvvatlaydi. Fizik yig‘madagi DS5160/DS3235 joylashuvi bilan solishtiring: **kuchlanish servo modeliga qarab beriladi**, GPIO uni o‘zgartirmaydi. Sxemada barcha servo belgilariga bir xil “35Kg/Cm” nomi qo‘yilgan; model ajratish sizning keyingi aniqlashtirishingizga tayanadi.

GPIO12 — boot strapping pin. Servo ulanganida ESP32 boot qilmasa, tashqi pull-up/ulanishni tekshiring. R2 signalini GPIO18 ga ko‘chirish mumkin, lekin `hand_config.h` dagi pinni ham 18 qiling.

## 3. ESP32’ga firmware yozish

Servolarni yukdan bo‘shating, servo quvvatini o‘chiring. ESP32’ni data kabel bilan ulang. Tashqi Servo kutubxonasi talab qilinmaydi.

**Arduino IDE:** Espressif ESP32 board paketi **4.0.0**, board **ESP32 Dev Module** (`esp32:esp32:esp32`). `hand/hand.ino` ni oching; `hand_config.h` va `hand_core.h` shu papkada tursin. Yoki tayyor ZIP’dagi yagona `.ino` variantini oching. To‘g‘ri portni tanlab Upload bosing; kerak bo‘lsa BOOT’ni bosib turing. Serial Monitor’da 115200 / Newline, `PING` → `DEVICE:HAND;PROTO=2;FW=2.0.0`. Keyin monitorni yoping.

**Pi terminali:** [Arduino CLI](https://arduino.github.io/arduino-cli/latest/installation/) o‘rnatilgan bo‘lsin. Avval RoboMedni to‘xtating va Serial Monitor’ni yoping:

```bash
cd ~/robomed
git pull --ff-only
ls -l /dev/serial/by-id/
bash hand/upload-rpi.sh /dev/serial/by-id/SIZNING_ESP32_PORTINGIZ
```

`/dev/ttyUSB0` ham ishlaydi; `by-id` nomi boshqa USB qurilmalarda barqarorroq. Skript faqat ko‘rsatilgan portga yozadi. Firmware quvvat yoqilganda PWM’ni o‘chiq saqlaydi.

## 4. RoboMed web paneli

```bash
cd ~/robomed
bash START_RPI5.sh
```

1. Pi Chromium’da **http://127.0.0.1:1324/** → Robot Control.
2. Auto Connect bosing yoki HAND portini tanlab Connect bosing.
3. **Holat** → `DISARMED`: PWM o‘chiq.
4. Qo‘llarni tayanchga oling, fizik holatini tekshiring. **ARM** bosing. ARM o‘zi barcha servolarni home’ga siljitmaydi.
5. Avval bitta servoni kichik qadam bilan sinang, masalan R1 `90 → 95`, keyin qolganlarini bittalab tekshiring. Birinchi faollashtirishda fizik pozitsiya o‘qilmaydi: servo dastlabki buyurilgan holatga tez qaytishi mumkin. Dasturiy silliqlash buni kafolatli yo‘qota olmaydi.
6. **STOP** harakatni muzlatadi va yangi harakatlarni bloklaydi. Qayta yurish uchun yana ARM kerak. Presetlarni mexanik chegaralar tekshirilgach ishlating.

Pi serveri ARM holatida har 0.4 soniyada status/heartbeat yuboradi. **ESP32 quvvatda qolib**, server yoki serial aloqa to‘xtasa, oxirgi aloqadan **2 soniya** o‘tib yo‘llarni muzlatadi, oxirgi PWM’ni ushlaydi va qayta ARM talab qiladi. ESP32 faqat USB’dan quvvatlanayotgan holatda kabel uzilsa uning quvvati ham ketadi: watchdog ishlay olmaydi, PWM yo‘qoladi va qo‘lni ushlab turish kafolatlanmaydi. USB quvvati yo‘qolganda ham ushlash talab etilsa, ESP32 uchun mustaqil 5 V va USB VBUS’ga teskari tok bermaydigan quvvat sxemasi kerak; plata sxemasi tekshirilmasdan VIN va USB’ni parallel ulamang. Bu to‘siq/stall sensori yoki sertifikatlangan apparat E-stop emas. Brauzerni yopish serverni to‘xtatmaydi; chiqishdan oldin STOP bosing.

`HAND DISARM` PWM’ni o‘chiradi: qo‘l og‘irlikda tushishi mumkin, faqat tayanchda ishlating. Statusdagi burchak **buyurilgan holat taxmini**, enkoder o‘lchovi emas; urilish yoki stall aniqlanmaydi.

## 5. Pi terminalidan alohida boshqarish

Bir USB portni bir paytda bitta dastur ochsin. Avval RoboMed’da HAND’ni Disconnect qiling yoki serverni to‘xtating:

```bash
cd ~/robomed
.venv/bin/python scripts/rpi/hand_control.py --list
.venv/bin/python scripts/rpi/hand_control.py --port /dev/serial/by-id/SIZNING_ESP32_PORTINGIZ
```

Interaktiv oynada:

```text
HAND STATUS
HAND ARM
HAND SPEED 20
R 1 95 1500
L 1 95 1500
HAND STATUS
HAND STOP
exit
```

Buyruq darhol tasdiqlanadi, harakat vaqt davomida bajariladi. Bir nechta servo buyruqlari parallel harakat beradi. `duration_ms` eng kam vaqt; tezlik cheklovi uchun firmware uni uzaytiradi. Standart yuqori tezlik 45°/s, `HAND SPEED 5..90` bilan o‘zgartiriladi. Yuk va mexanika tekshirilmasdan tezlikni oshirmang.

12 servoni bitta atomar pose bilan boshqarish; tartib **R1..R6,L1..L6**:

```text
HAND FRAME 2000 95 175 95 5 5 5 95 5 85 5 175 85
```

ARM va tekshirilgan mexanika kerak. FRAME’da bitta noto‘g‘ri burchak bo‘lsa, hammasi rad etiladi. Python terminali heartbeat yuboradi; `exit`/Ctrl+C avval STOP yuboradi. Qayta ulanishda avtomatik ARM yoki eski harakatlarni takrorlash yo‘q.

## 6. Kalibrlash

600–2400 µs PWM avvalgi ishlagan firmware’dan saqlangan. Datasheet/haqiqiy yurishga qarab `hand_config.h` ichidagi `pulseMin/pulseMax` har servo uchun sozlanadi. “180°” mexanizm ham 0–180 oralig‘ida erkin yurishini bildirmaydi. 2–5° qadam bilan sinang, to‘siqqa tiramang.

Fizik burchaklar ma’lum bo‘lsa, PWM o‘chiq DISARMED holatda dasturiy boshlang‘ich taxminni belgilash mumkin:

```text
HAND SEED 90 180 90 0 0 0 100 0 90 0 180 90
```

SEED motorni qimirlatmaydi, pozitsiyani o‘lchamaydi. Faqat fizik holat raqamlarga mos bo‘lsa ishlating. Home/min/max o‘zgartirilsa `hand_config.h`, serverdagi `HAND_SERVO_LIMITS` va paneldagi `HDEFS/HLIMS` bir xil yangilanadi; firmware qayta yoziladi. Daftardagi L5 va ustidan yozilgan burchaklar aniqlashtirilmaguncha jadvaldagi oldingi limitlar qo‘llanadi.

## 7. HTTP API orqali boshqarish

Server portni boshqarayotgan bo‘lsa, boshqa dastur USB portni qayta ochish o‘rniga localhost API ishlatsin:

```python
import requests
base = "http://127.0.0.1:1324"
print(requests.get(base + "/api/hand/status").json())
print(requests.post(base + "/api/hand/command", json={"command": "HAND ARM"}).json())
print(requests.post(base + "/api/hand/move", json={"hand": "R", "servo": 1, "angle": 95}).json())
print(requests.post(base + "/api/hand/command", json={"command": "HAND STOP"}).json())
```

`POST /api/hand/pose`: `{"duration_ms":2000,"angles":[95,175,95,5,5,5,95,5,85,5,175,85]}`. ARM kerak. `ok=true` buyruq qabul qilinganini bildiradi; fizik holatga yetganini tasdiqlamaydi. Har USB so‘rovda raqamli ID bor; kechikkan eski ACK yangi buyruqni tasdiqlay olmaydi. Timeout’da harakat avtomatik takrorlanmaydi.

## Tekshiruv chegarasi

ESP32 Arduino core 4.0.0 kompilyatsiyasi, parser/harakat/watchdog C++ testi, Python USB protokoli va API testlari mavjud. Bular haqiqiy 12-servo yig‘masi, tok, to‘qnashuv va yuk ostida sinovni almashtirmaydi. Qurilmaga firmware avtomatik yozilmagan, motorlar masofadan qimirlatilmagan.
