# Do‘ppi — stolga tekis yotadigan bitta oq yoyilma

**[Yassi oq STL va mos qora asos to‘plami](RoboMed_Doppi_YASSI_Yoyilma.zip)**

![Yassi oq detal](flat-preview.png)

Oq detalning o‘zi butunlay yassi: **210,4 × 225,8 × 0,6 mm**. Uning orqa yuzasi Z=0 tekisligida, ustki yuzasi Z=0,6 mm tekisligida. Bu oldingi egri karkasni yonboshlatib qo‘yish emas: barcha naqshlar bitta tekis yoyilmaga joylangan, bitta ulanib turgan STL hajmidir.

## Chop etiladigan fayllar

- **`RoboMed_White_FLAT_ONE_PIECE.stl`** — asosiy oq yassi detal. 100% masshtabda, mm birlikda, tekis orqa tomoni plastinaga qaratib chop eting. Geometriya uchun tayanch kerak emas.
- **`RoboMed_Black_Base_For_FLAT_Net.stl`** — shu yangi 0,6 mm oq naqshga mos qora asos. Do‘ppi tashqi shakli 144 × 167 × 54,079 mm.
- `Fit_Test_White_One_Piece.stl`, `Fit_Test_Black.stl` — yelim chuqurligi va ingichka naqshlar uchun kichik sinov jufti.
- `Flat_Net_Folding_Guide.svg` — to‘rtta yon qanot va oltita moslash joyi. To‘q sariq doiralar faqat sxema belgisi, STL’da yo‘q.
- `Formed_Reference_Only.3mf` — bezak do‘ppi shakliga moslangandagi mo‘ljal. **Oq detalni chop etish uchun 3MF’dagi egri qismini emas, `FLAT` STL’ini ishlating.**

## Yopishtirishdan oldin

Yassi detalning yon qanotlari o‘rnatishda do‘ppi shakliga moslab bukiladi. Oddiy PLA/PETG qattiq bo‘lgani uchun shaklga moslash usulini avval kichik namunada sinang; sovuq holda zo‘rlab bukmang. Material, qatlam yo‘nalishi va shakllantirish deformatsiyasi moslikka ta’sir qiladi. **Bukish va to‘liq yoyilmani qora asosga o‘rnatish amalda hali tekshirilmagan.**

Yoyilma ochiq naqsh karkasining yo‘naltiruvchi yoyilmasi: yon tomonlarda tayanch egri chiziqlarining uzunliklari ishlatilgan. Murakkab egri sirtni mutlaqo deformatsiyasiz tekislash deb hisoblanmaydi. 3MF’dagi yig‘ma shaklga moslash uchun mo‘ljal bo‘lib xizmat qiladi; mexanik bukish simulyatsiyasi bajarilmagan.

Aynan ushbu qora asosdan foydalaning: oq qalinligi 0,6 mm, iz chuqurligi 0,8 mm, tagida 0,2 mm yelim joyi va yonlarda 0,15 mm oralig‘i bor. Oldingi 1,2 mm oq karkas uchun qora asos bu variant bilan bir xil emas.

Oq naqshlar bitta bo‘lishi uchun ingichka ulovchi chiziqlar va oltita yon ulanish saqlangan. Bosh va termal kamera teshigi o‘zgarmagan. Avvalgi to‘plamlar ham saqlangan.

## Tekshiruv

Eksport qilingan oq STL: 1 ta yopiq hajm; barcha uchlar faqat Z=0 yoki Z=0,6 mm da. Yuzalar faqat gorizontal yoki vertikal — yashirin egri karkas yo‘q. Mos qora STL ham bitta yopiq hajm. Bosma maydoni 280 × 280 mm dan kichik. Shakllangan mo‘ljal yig‘masida oq/qora kesishish yo‘q, termal teshik va bosh fayli nazorat yig‘indisi saqlangan.

[Yassi detalni lokal 3D ko‘rish](http://127.0.0.1:1325/fabrication/doppi-flat/).

## Qayta yaratish

```bash
python -m pip install -r cad/doppi-flat/requirements.txt
python cad/doppi-flat/build_flat_doppi.py
python cad/doppi-flat/verify_flat_doppi.py cad/doppi-flat/exports
```

Generator tekis `FLAT` fayl bilan birga mo‘ljal uchun shakllangan yig‘mani ham chiqaradi. `--out` chiqish katalogini, `--head-check` o‘zgarmaganini tekshirish uchun mavjud bosh STL’ini belgilaydi.
