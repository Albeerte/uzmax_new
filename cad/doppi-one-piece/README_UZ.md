# Do‘ppi — bitta oq karkas va unga mos qora asos

Bu versiyada oq bezak **haqiqatan bitta ulanib turgan detal**. Qora asos ham bitta detal. 128 ta mayda bo‘lakni alohida yopishtirish kerak emas.

**[Tayyor STL to‘plamini yuklab olish](RoboMed_Doppi_ONE_WHITE_PIECE_54mm.zip)**

![Bitta butun oq karkas](white-preview.png)

## Naqsh va moslash

- Asosiy do‘ppi tashqi shakli 144 × 167 × 54,079 mm bo‘lib qoldi. Bosh va kamera fayllari o‘zgarmadi.
- Oq naqshlar 0,95 mm ingichka ulovchi chiziqlar, 1,3 mm ustki hoshiya va to‘rtta 1,6 mm yon chiziq orqali birlashtirildi. Shu sabab ko‘rinadigan bezak avvalgi 128 bo‘lakli versiyadan biroz farq qiladi.
- Oq karkas ichkariga 1,2 mm joylashadi va nominal ravishda qora sirt bilan bir tekis turadi. Qora chuqurcha chuqurligi 1,4 mm: tagida yelim uchun 0,2 mm joy bor; yonlardan 0,15 mm oralig‘i qoldirilgan.
- Orqa oq hoshiyada 3 mm ochiq oraliq bor. Bu uning kengayib joylashishiga yordam beradi; oq qismning qolgan joylari ustki hoshiya orqali bir-biriga ulangan.
- Termal sensor teshigi va uning atrofidagi qism ochiq qolgan.

## Qaysi fayllarni chop etish kerak?

1. **`White_ONE_PIECE_Print_Orientation.stl`** — oq karkasni bitta detal qilib chop etish uchun, ustki tekis naqsh tomoni plastinaga qaratilgan.
2. **`Black_Base_Print_Orientation.stl`** — shu karkasga mos yangi qora asos, chop etish uchun aylantirilgan.
3. Avval **`Fit_Test_White_One_Piece.stl`** va **`Fit_Test_Black.stl`** kichik namunalarini sinang.

`RoboMed_Doppi_White_ONE_PIECE_54mm.stl` va `RoboMed_Doppi_Black_ONE_PIECE_Base_54mm.stl` yig‘maning umumiy koordinatalaridagi asosiy fayllardir. `RoboMed_Doppi_Two_Parts_54mm.3mf` ikkala detalning to‘g‘ri joylashuvini ko‘rsatadi. Printer profili yoki G-code kiritilmagan.

## Yopishtirish

Faqat ushbu **yangi qora asos** bilan foydalaning: avvalgi 128 bo‘lakli qora asosda qo‘shimcha ulovchi chiziqlar uchun izlar yo‘q.

Hozirgi variant oddiy PLA/PETG uchun tayyorlangan. Ingichka va egri detallarni slicer ko‘rinishida tekshiring; oq karkasning yon hoshiyasi uchun tayanchlar kerak bo‘lishi mumkin. Masshtab 100%, birlik mm.

Avval yelimsiz joylashtirib ko‘ring. Oq karkasni orqa oralig‘i tomondan ehtiyotkorlik bilan moslab, naqshlarni qora izlarga tushiring. Zo‘rlab cho‘zmang: qattiq filament va bosma yo‘nalishi moslashuvchanlikka ta’sir qiladi. Plastigingizga mos yelimni yupqa surting, sirtlarni tekis tutib yelim qotguncha mahkamlang. Kichik namuna mosligi butun karkasning o‘rnatish sinovini almashtirmaydi.

**STL geometriyasi tekshirilgan; haqiqiy chop etish, elastiklik va yopishtirish sinovi hali bajarilmagan.**

Mavjud model studiyasida [yig‘ilgan va alohida oq detalni 3D ko‘rish](http://127.0.0.1:1325/fabrication/doppi-one-piece/).

## Qayta yaratish va tekshirish

```bash
python -m pip install -r cad/doppi-one-piece/requirements.txt
python cad/doppi-one-piece/build_one_piece.py
python cad/doppi-one-piece/verify_one_piece.py cad/doppi-one-piece/exports
```

`--out` boshqa chiqish katalogini, `--head-check` esa o‘zgarmaganini tekshirish uchun mavjud bosh STL’ini belgilaydi. Manba qopqoq `source_doppi.stl` ichida saqlangan. Oldingi 128 bo‘lakli to‘plam o‘zgartirilmagan.
