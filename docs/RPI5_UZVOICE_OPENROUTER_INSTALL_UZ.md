# RPi 5: UzVoiceLab + OpenRouter + Fotima

Raspberry Pi OS Bookworm yoki Trixie **64-bit**, internet, mikrofon va karnay kerak. Buyruqlar Pi terminalida, odatiy foydalanuvchi hisobida bajariladi. O‘rnatgich mos loyiha Python’ini yaratadi; tizim Python’ini almashtirmang. Trixie Python 3.13 bo‘lsa alohida Python 3.11 tayyorlanadi. STT va LLM modellari yuklanmaydi; yuz tanish modellari alohida tayyorlanadi.

## 1. Loyihani olish yoki yangilash

Avval oldingi RoboMed terminalini `Ctrl+C` bilan to‘xtating. Eski offline servis mavjud bo‘lsa quyidagi shart uni o‘chiradi:

```bash
if systemctl --user cat robomed-offline.service >/dev/null 2>&1; then
  systemctl --user disable --now robomed-offline.service
fi

sudo apt update
sudo apt install -y git python3 python3-venv ca-certificates

if [ -d "$HOME/robomed/.git" ]; then
  git -C "$HOME/robomed" pull --ff-only
else
  git clone https://github.com/Albeerte/uzmax_new.git "$HOME/robomed"
fi

cd "$HOME/robomed"
cat VERSION
bash INSTALL_RPI5_CLOUD.sh
```

`VERSION` kamida `2026.12.19.8` bo‘lsin. Installer yangi audio/video/USB guruh ruxsatlarini qo‘shgan bo‘lsa, keyingi bosqichdan oldin reboot qiling:

```bash
sudo reboot
```

## 2. Eski sozlamalarni saqlab, yangi provayderlarni tanlash

Rebootdan keyin Pi terminalida:

```bash
cd "$HOME/robomed"

if [ ! -f uzmax_server/.env ]; then
  cp deploy/cloud/cloud.example.env uzmax_server/.env
fi

.venv/bin/python - <<'PY'
from dotenv import set_key

path = 'uzmax_server/.env'
settings = {
    'STT_PROVIDER': 'uzvoice',
    'TTS_PROVIDER': 'uzvoice',
    'LLM_PROVIDER': 'openrouter',
    'OPENROUTER_MODEL': 'qwen/qwen3.7-flash',
    'OPENROUTER_MAX_TOKENS': '256',
    'OPENROUTER_REASONING': 'false',
    'OPENROUTER_HISTORY_TURNS': '4',
    'OPENROUTER_BASE_URL': 'https://openrouter.ai/api/v1',
    'UZVOICE_API_BASE_URL': 'https://xabarnavis.uz/uzvoicelab/api/v1',
    'UZVOICE_REALTIME_URL': 'https://xabarnavis.uz/uzvoicelab/api/v1/realtime',
    'UZVOICE_WEBSOCKET_URL': 'wss://xabarnavis.uz/uzvoicelab/api/v1/realtime',
}
for key, value in settings.items():
    set_key(path, key, value, encoding='utf-8-sig')
print('UzVoiceLab STT, Fotima TTS va OpenRouter tanlandi.')
PY

chmod 600 uzmax_server/.env
.venv/bin/python deploy/cloud/configure.py
```

Avval **OPENROUTER_API_KEY**, keyin **UZVOICE_API_KEY** so‘raladi. O‘zingizning kalitlaringizni kiriting. Terilgan belgilar ekranda ko‘rinmaydi. Saqlangan ishlaydigan kalitni qoldirish uchun Enter bosing. Kalitlar GitHub’dan kelmaydi va bu yo‘riqnomaga kiritilmagan. [OpenRouter kalit yaratish](https://openrouter.ai/settings/keys).

## 3. Tekshirish va ishga tushirish

```bash
cd "$HOME/robomed"
bash START_RPI5_CLOUD.sh --check
bash START_RPI5_CLOUD.sh --test-api
```

API sinovida `tts`, `stt`, `llm` va umumiy `ok` qiymatlari `true` bo‘lsin. U haqiqiy tashqi API so‘rovlarini yuboradi. Xato bo‘lsa, avval uni tuzating; `401` kalitni, `402` balans/limitni, `429` xizmat kvotasini bildiradi.

```bash
bash START_RPI5_CLOUD.sh --port 1324
```

Pi’ning o‘zidagi Chromium’da **http://127.0.0.1:1324/** ni oching. Mikrofon va kameraga ruxsat bering. Settings’da STT = UzVoiceLab, TTS = Fotima hamshira, LLM = OpenRouter va model = `qwen/qwen3.7-flash` ekanini tekshiring. Yuqoridagi kod foydalanuvchi tanlagan pullik tejamkor modelni o‘rnatadi; bepul yo‘l kerak bo‘lsa modelni `openrouter/free` qilib saqlang. Brauzer eski bo‘lsa `Ctrl+F5` bosing. Server ishlayotgan terminalni ochiq qoldiring; to‘xtatish uchun `Ctrl+C`.

## 4. Keyingi safar ishga tushirish

```bash
cd "$HOME/robomed"
bash START_RPI5_CLOUD.sh
```

## 5. Ixtiyoriy: foydalanuvchi login qilganda avtomatik boshlash

Avval qo‘lda ishlayotgan serverni `Ctrl+C` bilan to‘xtating. Bir portda ikki server ishlamasin.

```bash
mkdir -p "$HOME/.config/systemd/user"
cat > "$HOME/.config/systemd/user/robomed-cloud.service" <<'EOF'
[Unit]
Description=RoboMed UzVoiceLab OpenRouter voice assistant

[Service]
Type=simple
WorkingDirectory=%h/robomed
ExecStart=%h/robomed/.venv/bin/python -u %h/robomed/deploy/cloud/run.py --port 1324
Restart=on-failure
RestartSec=10
TimeoutStopSec=30

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now robomed-cloud.service
systemctl --user status robomed-cloud.service --no-pager
```

Bu serverni login paytida ishga tushiradi; Chromium oynasini alohida ochasiz. Log va qayta boshlash:

```bash
journalctl --user -u robomed-cloud.service -n 80 --no-pager
systemctl --user restart robomed-cloud.service
```

Avtomatik boshlashni bekor qilish:

```bash
systemctl --user disable --now robomed-cloud.service
```

## 6. Keyinchalik yangilash

Qo‘lda ishlayotgan serverni `Ctrl+C` bilan to‘xtating. Servis ishlatilsa avval `systemctl --user stop robomed-cloud.service` bajaring.

```bash
cd "$HOME/robomed"
git pull --ff-only
bash START_RPI5_CLOUD.sh --check
# Servis o‘rnatilmagan bo‘lsa:
bash START_RPI5_CLOUD.sh
# Servis o‘rnatilgan bo‘lsa, yuqoridagi qo‘lda start o‘rniga:
# systemctl --user start robomed-cloud.service
```

Yangi versiyada Python paketlari o‘zgarsa `bash INSTALL_RPI5_CLOUD.sh` ni qayta bajaring. `.env` Git’dan chiqarilgan; `git pull` saqlangan kalitlarni almashtirmaydi. `openrouter/free` uchun ham kvota va xizmat bandligi ta’sir qiladi. Mikrofon, kamera va karnay qurilmalarini Pi’da alohida tekshiring; API sinovi ularning real ijrosini tekshirmaydi.
