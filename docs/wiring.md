# UzMAX ulanish sxemasi

Quyidagi GPIO raqamlari amaldagi firmware’dan olingan. Raspberry Pi pinlari uchun ulagichdagi fizik raqamlar ham ko‘rsatilgan.

```mermaid
flowchart LR
    Pi[Raspberry Pi] -->|HDMI, ekran HDMI bo‘lsa| Screen[Ekran]
    Screen -->|USB touch, ekran qo‘llasa| Pi
    Pi -->|I2C| Thermal[MLX90640]
    Pi -->|USB serial| Head[ESP32 HEAD]
    Pi -->|USB serial| Hand[ESP32 HAND]
    Pi -->|USB serial| Move[ESP32 MOVE]
    Head -->|GPIO 17| Neck[Bo‘yin servosi]
    Head -->|GPIO 4, daraja moslagichi orqali| LED[NeoPixel]
    Hand -->|12 PWM signal| Servos[Qo‘l servolari]
    Move -->|STEP / DIR / EN| Drivers[G‘ildirak drayverlari]
    Drivers --> Motors[Stepper motorlar]
```

## Ekran va Raspberry Pi

Ekran HDMI turida bo‘lsa, Pi’ning HDMI chiqishini ekran kirishiga ulang. Pi 4 va Pi 5 tomonida micro‑HDMI ishlatiladi. Ekranda USB touch porti bo‘lsa, uni ma’lumot uzata oladigan USB kabel bilan Pi’ga ulang. Ekranga korpusida ko‘rsatilgan kuchlanish va tokka mos quvvat bering. DSI yoki SPI ekran uchun modelga mos alohida ulanish kerak.

| MLX90640 moduli | Raspberry Pi |
| --- | --- |
| SDA | GPIO 2, fizik pin 3 |
| SCL | GPIO 3, fizik pin 5 |
| GND | Fizik pin 6 |
| VCC/VIN | Modul 3,3 V kirishni qo‘llasa, fizik pin 1 |

I²C’ni Raspberry Pi sozlamalaridan yoqing. Sensor modulidagi SDA va SCL liniyalari Pi tomonida 3,3 V mantiq darajasida ishlashi kerak.

## HEAD

| Qurilma signali | ESP32 HEAD |
| --- | --- |
| Bo‘yin servosi PWM | GPIO 17 |
| NeoPixel DIN | GPIO 4. 5 V NeoPixel uchun 74AHCT125 kabi daraja moslagichi orqali |

NeoPixel quvvatini lenta nominaliga, servo quvvatini servo nominaliga mos manbadan bering. Signal uchun moslagich, lenta va servo GND’larini HEAD GND bilan umumiy qiling.

## HAND

| Servo | ESP32 HAND GPIO | Servo | ESP32 HAND GPIO |
| --- | --- | --- | --- |
| R1 | 13 | L1 | 33 |
| R2 | 12 | L2 | 32 |
| R3 | 14 | L3 | 23 |
| R4 | 27 | L4 | 22 |
| R5 | 26 | L5 | 21 |
| R6 | 25 | L6 | 19 |

Jadvaldagi GPIO’lar faqat PWM signali uchun. Servolarni nominal kuchlanish va yuklama tokiga mos, sug‘urtalangan alohida quvvat tarmog‘idan ta’minlang. Servo quvvati GND’ini HAND GND bilan umumiy qiling. Klassik ESP32’da R2 uchun ishlatilgan GPIO 12 ishga tushish rejimiga ta’sir qiladi. 3,3 V flash ishlatadigan platada bu pin yuklanish paytida yuqoriga tortilmasligini tekshiring.

## MOVE

| Signal | Chap drayver | O‘ng drayver |
| --- | --- | --- |
| STEP | GPIO 18 | GPIO 22 |
| DIR | GPIO 19 | GPIO 23 |
| EN | GPIO 21 | GPIO 25 |

Firmware EN chiqishini LOW holatda faollashtiradi. Drayverning 3,3 V signali va EN qutbiga mosligini model bo‘yicha tekshiring. PUL±, DIR± va ENA± terminallari bo‘lsa, ularni drayverning o‘z sxemasi bo‘yicha ulang. Motor g‘altak juftlari, drayver toki va quvvat kuchlanishi motor hamda drayver modeliga bog‘liq.

## Birinchi sinov

1. Quvvat uzilgan holatda ulanishlarni tekshiring. Servo va motor quvvatini GPIO pinlaridan olmang.
2. Motor va servo quvvati o‘chiq paytda uchta ESP32’ni USB orqali ulang va boshqaruv panelida har biri tanilganini tekshiring.
3. Ekran va sensorni tekshiring. Keyin robot tayanchda, g‘ildiraklari yerdan ko‘tarilgan holda, motor va servo guruhlarini bittadan sinang.

Firmware manbalari — [HEAD](../head/head.ino), [HAND](../hand/hand.ino), [MOVE](../movements/move.ino) va [termal sensor](../uzmax_server/thermal.py).

Qurilma hujjatlari — [Raspberry Pi](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html), [NeoPixel](https://learn.adafruit.com/adafruit-neopixel-uberguide/basic-connections) va [ESP32 GPIO 12](https://docs.espressif.com/projects/esptool/en/latest/esp32/advanced-topics/boot-mode-selection.html).
