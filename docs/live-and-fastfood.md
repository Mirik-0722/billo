# Jonli yangilanish va fast food rejimi

## Jonli yangilanish (real-time)

**Muammo.** Kassa (ePOS) mahsulot, narx va qoldiqni faqat ochilganda yuklardi.
Ofisda kirim qilinsa, narx o‘zgarsa yoki yangi mahsulot qo‘shilsa, kassir
sahifani qayta ochmaguncha ko‘rmasdi. Ofis sahifalari ham (bosh sahifa,
mahsulotlar, ombor, kassalar) faqat qo‘lda yangilanardi.

**Yechim.** Server nima o‘zgarganini Odoo bus (websocket) orqali e’lon qiladi.
Xabarda biznes ma’lumot yo‘q, faqat "nima o‘zgardi" belgisi; har bir ekran
ma’lumotni o‘zining odatdagi, ruxsat tekshiriladigan so‘rovi bilan qayta oladi.

| Hodisa | Mavzu | Kim eshitadi |
|---|---|---|
| Mahsulot yaratildi / o‘zgardi (nom, narx, shtrix-kod, faollik…) | `products` | ochiq kassalar, Mahsulotlar, Ombor |
| Ombor harakati bajarildi (kirim, sotuv, ko‘chirish, hisobdan chiqarish) | `stock` | shu ombor kassalari, Mahsulotlar, Ombor |
| Sotuv yoki qaytarish saqlandi | `sales` | Bosh sahifa, Mijozlar, Bonus |
| Smena ochildi / yopildi | `shifts` | Kassalar |

- Server: `billo_web/models/billo_live.py` (`billo.live`), kassa qismi
  `billo_pos/models/billo_live.py`. Xabarlar tranzaksiya ichida yig‘iladi va
  commit bilan birga ketadi; bekor qilingan tranzaksiya xabar yubormaydi.
- Kanal: filial bo‘yicha yopiq kanal `(res.company, "billo.live")`; faqat shu
  filialga ruxsati bor ichki Billo xodimi ulanadi. Kassa o‘z `pos.config`
  kanalida `BILLO_LIVE` xabarini oladi.
- Ofis: `billo_web/static/src/core/live.js`, `useBilloLive(topics, callback)`.
  Yangilanish 0,7 s ga yig‘iladi; yashirin tab ochilganda yangilanadi.
- Kassa: `billo_pos/static/src/epos/live.js`. Websocket uzilgan bo‘lsa ham
  ishlaydi: har 45 soniyada, internet qaytganda va oynaga qaytilganda
  `billo.live.pos_changes` orqali o‘zgargan mahsulotlar so‘raladi.

## Kassa ekranida kundalik ish (do‘kon va fast food)

- **Miqdor.** Savatdagi satrda `−` / `+` yoki miqdor raqamining o‘zini bosib, kerakli sonni terish mumkin
  (24 ta — 24 marta bosish emas; kilogramm uchun kasr ham yoziladi). Qaytarish satrida miqdor o‘zgartirilmaydi.
- **Skaner.** Skaner ekranning istalgan joyida ishlaydi. Kursor qidiruv maydonida tursa ham, skanerlangan
  shtrix-kod mahsulotni darhol savatga qo‘shadi va maydon tozalanadi. Nom bo‘yicha qidiruv avvalgidek.
- **To‘lov.** To‘lov ekrani ochilganda kursor “Olingan naqd pul” maydonida turadi: summa teriladi, `Enter`
  to‘lovni yakunlaydi. `200 000`, `200.000` va `200,000` bir xil — ikki yuz ming so‘m.
- **Kassaga kirim / chiqim** (menyu ☰). Inkassatsiya, mayda xarajat yoki kassaga qo‘yilgan pul: summa va sabab.
  Odoo buni faqat o‘z POS menejeri va buxgalteriga beradi; Billo’da kassada ishlaydigan har bir xodim yozadi
  (`res.users._has_cash_move_permission`). Har bir harakat kassir nomi va sababi bilan saqlanadi va
  Buxgalteriya → Xarajatlar bo‘limida rahbar uni belgilamaguncha kutadi (`docs/accounting.md`, 2.4).
- **Savdolar va qaytarish** (menyu ☰). To‘langan savdolar ro‘yxati bilan ochiladi; chek nusxasi va qaytarish
  shu yerdan. Odoo back-office’ga olib kiradigan “Tafsilotlar” va Odoo hisob-fakturasi tugmalari yashirilgan.
- **Aloqa uzilsa.** Kassa ishlayveradi: savdo shu kompyuterda saqlanadi va aloqa tiklanganda yuboriladi;
  xabarlar Billo nomidan chiqadi (`epos/error_handlers.js`), mijoz “Odoo” so‘zini ko‘rmaydi.
- **Qoldiq.** Mahsulot kartasidagi qoldiq — kassirga ko‘rsatma. Qoldiq 0 yoki manfiy bo‘lsa ham savdo
  to‘xtatilmaydi (ombor hisobi hali kiritilmagan do‘kon sotishdan to‘xtab qolmasin); bunday qoldiqlar
  Ombor sahifasida ko‘rinadi.

## Fast food rejimi

Billo do‘konlar bilan birga fast food va kafelarda ham ishlatiladi. Farq
**kassa turi**da (`pos.config.billo_mode`): "Do‘kon" yoki "Fast food, kafe".
Kassalar → kassani tahrirlash → "Kassa turi".

Fast food kassasida:

- qidiruvda shtrix-kod so‘zi yo‘q ("Taom nomini yozing"), kartada taom belgisi;
- savat "Buyurtma" deb ataladi;
- har bir buyurtmada **Shu yerda / Olib ketish** tanlanadi
  (`pos.order.billo_order_type`);
- har bir taomga **izoh** yoziladi (satrdagi izoh tugmasi: “piyozsiz”, “sous alohida”). Izoh oshxona
  ekranida va chekda taom ostida chiqadi; shu kassada avval yozilgan izohlar bir bosishda tanlanadi.
  Izohli va izohsiz bir xil taom alohida satr bo‘ladi;
- to‘lovdan keyin ekranda va chekda katta **buyurtma raqami** va buyurtma turi
  chiqadi (mijozni chaqirish uchun);
- sarlavhadagi **“Buyurtmalar”** tugmasi oshxonadagi buyurtmalarni ko‘rsatadi (quyiga qarang);
- Chek sozlamalari sahifasidagi namuna taomlar bilan ko‘rsatiladi.

Taomlar uchun mahsulot formasida "Qoldiq hisobini yuritish" belgisini olib
tashlang: shunda kartada qoldiq ko‘rsatilmaydi va kirim talab qilinmaydi.
Ichimlik kabi tayyor mahsulotlarni qoldiq bilan yuritish mumkin.

Umumiy matnlar ham moslashtirildi: kirish sahifasi "Billo’ga xush kelibsiz!",
misollar neytral (ichimliklar).

Hali yo‘q (keyingi bosqich uchun): stollar, oshxona cheki (printer),
retsept bo‘yicha xomashyo hisobdan chiqarish, kombo to‘plamlar.

## Oshxona ekrani va buyurtmalar tablosi (`billo_kitchen`)

Fast food kassasida to‘langan buyurtma o‘z raqami bilan oshxonaga tushadi va to‘rt holatdan o‘tadi:
**Yangi → Tayyorlanmoqda → Tayyor → Berildi**. Do‘kon kassasi savdolari va qaytarishlar oshxonaga tushmaydi.

| Ekran | Kim uchun | Nima ko‘rsatadi |
|---|---|---|
| **Oshxona ekrani** (`/billo/kitchen/<kalit>`) | Oshpazlar, oshxonadagi planshet | Uch ustun: yangi, tayyorlanmoqda, tayyor. Har bir chiptada raqam, “shu yerda / olib ketish”, taomlar va izohlar, kutish vaqti. Bitta bosish chiptani keyingi holatga o‘tkazadi; “Orqaga” xato bosishni qaytaradi. |
| **Buyurtmalar tablosi** (`/billo/board/<kalit>`) | Mijozlar, zaldagi televizor | Ikki ustun: “Tayyorlanmoqda” va “Tayyor” raqamlari. Yangi tayyor bo‘lgan raqam miltillaydi. |

- **Havolalar.** Kassalar → “Oshxona ekranlari” (faqat fast food kassasi bor bo‘lsa ko‘rinadi). Har bir filial uchun
  ikkita maxfiy havola beriladi; ular tizimga kirmasdan ochiladi. Havola tarqalib ketsa, “Havolalarni almashtirish”
  eskisini darhol o‘chiradi.
- **Xavfsizlik.** Ekranlarda mijoz ma’lumoti va pul summasi yo‘q — faqat raqam va taomlar. Tablo havolasi chiptani
  o‘zgartira olmaydi. Sahifalar keshlanmaydi va `Referer` yubormaydi.
- **Vaqt.** 10 daqiqadan ortiq kutayotgan chipta sariq, 20 daqiqadan ortig‘i qizil bo‘ladi. “Tayyor” raqam tabloda
  15 daqiqa turadi; oshxona ekranida “Berildi” bosilguncha qoladi.
- **Kun.** Faqat ochiq kunlarning buyurtmalari ko‘rinadi: kun yopilganda ekranlar tozalanadi.
- **Yangilanish.** Ekranlar har 4 soniyada serverdan so‘raydi; aloqa uzilsa, yuqorida ogohlantirish chiqadi va
  o‘zi qayta ulanadi. Oshxona ekranida “Ovoz” yoqilsa, yangi buyurtmada signal chalinadi.
- **Kassada.** Fast food kassasi sarlavhasidagi “Buyurtmalar” tugmasi topshirishga tayyor buyurtmalar sonini
  ko‘rsatadi va ro‘yxatni ochadi: raqam, holat, taomlar va izohlar, kutish vaqti. Kassir tayyor buyurtmani
  **“Berildi”** deb belgilaydi; oshxonada planshet bo‘lmasa, buyurtmani o‘zi **“Tayyor”** qiladi. Kassa holatni
  faqat oldinga suradi. Ro‘yxat filialning barcha fast food kassalari buyurtmalarini ko‘rsatadi.
- **Kassa qanday xabar oladi.** Oshxonada yoki boshqa kassada holat o‘zgarsa, server ochiq fast food kassalariga
  jonli xabar (`BILLO_KITCHEN`, faqat hisoblagichlar) yuboradi: belgi va ochiq ro‘yxat darhol yangilanadi.
  Websocket ishlamasa, kassa har 45 soniyada va oynaga qaytilganda o‘zi so‘raydi. Oshxona ekrani va tablo
  tizimga kirmasdan ochilgani uchun jonli kanalga ulanmaydi va 4 soniyalik so‘rov bilan ishlaydi.
- **Hozircha yo‘q:** bir nechta oshxona bo‘limi (masalan, bar va grill alohida), mijozga SMS/Telegram xabari.

