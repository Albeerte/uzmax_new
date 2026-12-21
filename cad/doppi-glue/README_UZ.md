# Do‘ppi: oq bezaklar alohida yopishtiriladigan variant

Oxirgi 54 mm K2 Pro do‘ppi shakli saqlangan: 144 × 167 × 54,079 mm. Oq bezaklar sirt bilan bir tekis turadi. Bosh, ko‘zlar, kamera va boshning biriktirish qismlari o‘zgartirilmagan.

**[Tayyor STL va 3MF to‘plamini yuklab olish](RoboMed_Doppi_Oq_Qora_Yelim_54mm.zip)**

![Oq bezaklar ajratilgan ko‘rinish](preview.png)

## To‘plam

- `RoboMed_Doppi_Black_Glue_Base_54mm.stl`: qora asos. Bitta yopiq, butun detal; bezaklar ostida yopiq tubli chuqurchalar bor.
- `RoboMed_Doppi_White_Glue_Inlays_54mm.stl`: 128 ta oq bo‘lakning yig‘ilgan holatdagi joylashuvi. Bu faylni yolg‘iz holatda avtomatik tekislab chop etmang.
- `White_Parts_128/`: har bir oq bo‘lak alohida, plastina ustiga joylashtirilgan STL. Nomlari ustki/old/orqa/chap/o‘ng/hoshiya bo‘yicha berilgan.
- `RoboMed_White_Plate_01.stl`, `RoboMed_White_Plate_02.stl`: oq bo‘laklarning tayyor joylashuvi. Mos ravishda taxminan 169 × 142 mm va 279 × 258 mm maydon kerak; slicer tayanchlari va brim uchun qo‘shimcha joyni tekshiring.
- `RoboMed_Doppi_Glue_Assembly_54mm.3mf`: qora va oq qismlarning umumiy koordinatalardagi yig‘masi. Printer profili va G-code kiritilmagan.
- `assembly.glb`: oq detallar o‘z nomlari bilan saqlangan 3D yig‘ma.
- `Fit_Test_Black.stl`, `Fit_Test_White.stl`: to‘liq do‘ppidan oldin moslikni sinash uchun kichik namunalar.
- `fit-checks.json`: detallar ro‘yxati, joylashuv koordinatalari va plastina raqamlari.

## Moslash va yopishtirish

1. Avval ikkala `Fit_Test` detalini o‘z printeringiz va ishlatiladigan filament bilan chop etib, mosligini sinang. Real printerdagi moslik hali tekshirilmagan.
2. Aynan shu to‘plamdagi **yangi qora asos** bilan foydalaning. Avvalgi ko‘p rangli bosma uchun chiqarilgan qora asosning yelim oralig‘i boshqacha.
3. Barcha fayllar millimetrda, masshtab 100%. Oq plastinalarni yoki kerakli individual oq STL’larni chop eting. 0,6 mm ingichka chiziqlar slicer ko‘rinishida yo‘qolmaganini, egri bo‘laklar uchun kerakli tayanchlarni tekshiring. Individual fayllar bo‘yicha kichikroq plastinalarga qayta joylashtirish mumkin.
4. Oq bo‘lakni avval yelimsiz o‘z chuqurchasiga solib ko‘ring. Qora chuqurcha oq naqshdan har tomonda 0,10 mm kengroq. Oq qalinligi 0,60 mm, chuqurcha chuqurligi 0,80 mm; tagdagi 0,20 mm yelim uchun.
5. Plastigingizga mos yelimni juda yupqa surting, detalni joylashtirib, tashqi yuzasini qora sirt bilan bir tekis ushlab turing. Yelim qotguncha yengil lenta bilan ushlab turish mumkin. Kichik halqa va nuqtalar ham alohida bo‘laklar; ularni qo‘lda joylashtirish kerak.

Asl oq naqshni saqlash va qora asos ichidagi halqalarni tayanchsiz qoldirmaslik uchun ko‘rinadigan naqshni o‘zgartiruvchi umumiy oq taglik qo‘shilmadi. Termal sensor teshigi saqlangan.

Mavjud RoboMed model studiyasi ishlayotgan kompyuterda: [3D ko‘rish va nomi bo‘yicha STL tanlash](http://127.0.0.1:1325/fabrication/doppi-glue-kit/).

## Qayta yaratish

Python muhiti va kerakli kutubxonalar bilan:

```bash
python -m pip install -r cad/doppi-glue/requirements.txt
python cad/doppi-glue/build_glue_doppi.py
python cad/doppi-glue/verify_glue_doppi.py cad/doppi-glue/exports
```

Asl shakl `source_doppi.stl` ichida. Generator faqat ko‘rsatilgan chiqish katalogiga yozadi. `--out` bilan boshqa joyni, `--head-check` bilan o‘zgarmaganini tekshirish uchun mavjud bosh STL’ini ko‘rsatish mumkin. Natija mexanik press-fit yoki snap-fit deb belgilanmaydi: bu yelim bilan o‘rnatiladigan to‘plam.

## Tekshiruv

Eksport qilingan qora STL bitta yopiq hajm; oq yig‘mada 128 ta yopiq hajm. Har bir individual STL va ikkala plastina tekshirildi. 3MF birliklari mm, termal teshik va bosh faylining nazorat yig‘indisi saqlangan. STL float32 yumaloqlashi sabab o‘lchangan eng katta tashqi og‘ish 0,000006 mm dan kichik. Jismoniy chop etish va yopishtirish sinovi bajarilmagan.
