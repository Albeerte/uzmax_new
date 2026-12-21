# Do‘ppi — uzun bog‘ichlarsiz alohida qismlar

**[STL to‘plamini yuklab olish](RoboMed_No_Bridges_Kit.zip)**

![Ustki bezakka mos qora asos](top-preview.png)

Rasmda belgilangan, ustki naqshni yon hoshiyaga ulovchi uzun chiziqlar olib tashlandi. Qora asoslarda ham ularning uzun izlari yo‘q. Ustki to‘rtta naqshni birga ushlab turadigan ichki ingichka chiziqlar va yumaloq hoshiya saqlangan: ustki oq detal bitta butun bo‘lak.

## Faqat ustki bezak kerak bo‘lsa

- **`White_Top_Flat.stl`** — 125,9 × 148,9 × 0,6 mm, bitta yassi oq detal.
- **`Black_Top_Only.stl`** — shu ustki bezakka mos qora do‘ppi, yonlari bezaksiz. Ustki naqsh izlaridan boshqa yon yoki bog‘ich izlari yo‘q. Termal sensor teshigi saqlangan.
- `Top_Only_Assembly.3mf` — ikkala detalning to‘g‘ri joylashuvi.

Ustki oq detalni bukish kerak emas: do‘ppining tekis ustki yuzasiga moslab yaratilgan.

## Yon hoshiyalar ham kerak bo‘lsa

- `White_Front_Band_Flat.stl`: old hoshiya, sensor uchun bo‘shliq bilan.
- `White_Back_Band_Flat.stl`: orqa hoshiya.
- `White_Left_Band_Flat.stl`, `White_Right_Band_Flat.stl`: chap va o‘ng hoshiyalar.
- **`Black_Top_And_Bands.stl`** — ustki va yon bezaklarning barchasiga mos qora asos.
- `Full_Assembly_Reference.3mf` — yon hoshiyalar shaklga moslangandagi mo‘ljal.

Qora asosning ikkita fayli **muqobil variantlar**. Yon hoshiyalarni ishlatsangiz `Top_And_Bands`, faqat ustki bezakni ishlatsangiz `Top_Only` ni tanlang. Eski bog‘ichli variantning qora asosini ishlatmang.

Har bir yon hoshiya bitta yassi detal, 128 ta mayda bo‘lak emas. Yon qismlarni egri sirtga moslash talab qilinadi; PLA/PETG’da bu moslash hali amalda sinalmagan. Burchakda qismlar ustma-ust tushmasligi uchun old/orqa hoshiyalarning eng pastki ikki chizig‘i uchlari qisqartirilgan.

## Chop etish va yopishtirish

Barcha oq fayllar orqa yuzi tekis, Z=0..0,6 mm. O‘lchov mm, masshtab 100%. Har bir oq detalning eng katta tomoni 150 mm dan kichik. `White_All_5_Parts_Print_Plate.stl` beshta oq bo‘lakni alohida joylashtiradi: taxminan 143,3 × 219,7 mm maydon va printeringiz talab qiladigan chet oralig‘i kerak. Kichikroq plastinada individual fayllarni chop eting.

Qora asos STL’lari chop etish uchun aylantirilgan; 3MF’lar yig‘ilgan joylashuvni ko‘rsatadi. Printer profili yoki G-code berilmagan.

Oq detal 0,6 mm; qora iz chuqurligi 0,8 mm, tagida 0,2 mm yelim joyi va yonlarida 0,15 mm oralig‘i bor. Avval yelimsiz moslab ko‘ring, so‘ng plastigingizga mos yelimni yupqa surting. **Haqiqiy bosma va yopishtirish sinovi bajarilmagan.**

## Tekshiruv va manba

Eksport qilingan beshta oq detal yassi va har biri bitta yopiq hajm. Ikkala qora asos ham bittadan yopiq hajm. Shakllangan mo‘ljalda oq/qora va oq qismlar orasida kesishish yo‘q. Oltita eski bog‘ich joyida qora devor asl manba bilan solishtirildi; uzun izlar olib tashlangan. `Top_Only` variantining pastki va yon devorlari asl shaklga teng. Bosh fayli o‘zgarmagan.

```bash
python -m pip install -r cad/doppi-no-bridges/requirements.txt
python cad/doppi-no-bridges/build_no_bridges.py
python cad/doppi-no-bridges/verify_no_bridges.py cad/doppi-no-bridges/exports
```

`--out` chiqish katalogini, `--head-check` o‘zgarmaganini tekshirish uchun bosh STL’ini belgilaydi. Manba qopqoq `source_doppi.stl` ichida. Oldingi to‘plamlar o‘zgartirilmagan.
