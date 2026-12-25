# Billo — buxgalteriya, fiskal va 1C (B10–B12)

Bu hujjat **taklif**. Har bir STIR uchun schyotlar rejasi, soliqlar, jurnallar va provodka qoidalari
buxgalter tasdig‘idan keyin kuchga kiradi (task-2.md, B12).

## 1. Kim nimani ko‘radi

| Rol | Buxgalteriya sahifasi | 1C paket | Importni tasdiqlash |
|---|---|---|---|
| Tarmoq rahbari | ✅ har bir filial va “Barcha filiallar” jamlanmasi | ✅ tayyorlash, yuklab olish | ❌ |
| Buxgalter | ✅ o‘z filiallari (bittadan) | ✅ | ✅ |
| Filial boshqaruvchisi, omborchi, kassir | ❌ | ❌ | ❌ |

## 2. Provodkalar qayerdan keladi

Billo **o‘zi provodka yaratmaydi**: sahifa Odoo’ning tasdiqlangan (`posted`) yozuvlarini o‘qiydi.
Bitta operatsiya ikki marta provodka qilinmaydi.

| Operatsiya | Kim yaratadi | Debet | Kredit | Izoh |
|---|---|---|---|---|
| Naqd savdo | POS smena yopilganda (Odoo) | Kassa (Naqd pul jurnali) | Savdo tushumi | QQS bo‘lsa — QQS majburiyati alohida satr |
| Terminal (karta) savdo | POS smena yopilganda | Bank (“Card” jurnali, CARD) | Savdo tushumi | Terminal komissiyasi — bank ko‘chirmasi bilan (quyida) |
| Bonus bilan to‘lov | POS smena yopilganda | Bonus jurnali (BNS) | Savdo tushumi | Bonus — oldindan berilgan chegirma majburiyati; schyotni buxgalter tasdiqlaydi |
| Qaytarish | POS (manfiy buyurtma) | Savdo tushumi | Kassa / Bank / Bonus | Asl to‘lov usuli bo‘yicha |
| Tannarx | POS kun yopilganda (Odoo), “Hisob siyosati”da yoqilgan bo‘lsa | Sotilgan tovar tannarxi (9120) | Tovar zaxirasi (2920) | 2.1-bo‘limga qarang; yoqilmagan bo‘lsa provodka yo‘q, sahifa hisob-kitobni ko‘rsatadi |
| Yetkazib beruvchidan kirim | “Hisob-fakturani kiritish” oynasi → Odoo xarid hisob-fakturasi | Tovar zaxirasi (2920) + kiritilgan QQS (4411) | Yetkazib beruvchi qarzi (6010) | Ombor kirimi faqat tovarni harakatlantiradi; provodkani hisob-faktura beradi. 2.3-bo‘limga qarang |
| Bank tushumi va komissiya (karta, Click, Payme) | “Bank tushumi” oynasi → Odoo bank ko‘chirmasi satri | Bank (tushgan summa) + komissiya xarajati (9430) | To‘lanmagan tushumlar (5112) | 2.2-bo‘limga qarang; tushum savdodan kam keladi, farq — komissiya |

POS uchun kassalar debitor schyoti — **4011 “Kassalar debitor qarzi (POS)”**. U `billo_pos` tomonidan bosh
kompaniyada bir marta yaratiladi, filiallar shu schyotdan foydalanadi.

### 2.1. Sotilgan tovar tannarxi — “Hisob siyosati”

Buxgalteriya sahifasining yuqorisidagi **“Hisob siyosati”** oynasi yuridik shaxs (bosh kompaniya va uning
filiallari) uchun bitta tanlovni saqlaydi. Uni tarmoq rahbari yoki bosh kompaniya buxgalteri o‘zgartiradi.

| Tanlov | Nima bo‘ladi |
|---|---|
| **O‘tkazmaslik** (boshlang‘ich holat) | Kun provodkasida tannarx yo‘q. Sahifa savdo satrlaridagi tannarxni (miqdor × mahsulot tannarxi) “hisob-kitob” belgisi bilan ko‘rsatadi; “Oy yakuni”da “Tekshirish” turadi. |
| **Har yopilgan kun bilan o‘tkazish** | Odoo kun provodkasiga “Dt sotilgan tovar tannarxi, Kt tovar zaxirasi” satrlarini qo‘shadi. Hisob-fakturali savdoda shu satrlar hisob-fakturaga tushadi. Billo provodka yaratmaydi. |

- Schyotlar oynada tanlanadi; `l10n_uz` uchun birinchi taklif — **2920** va **9120**. Tanlovni buxgalter tasdiqlaydi.
- Yoqilgunga qadar yopilgan kunlar qayta provodka qilinmaydi: ular uchun sahifada hisob-kitob qoladi, ikki marta sanalmaydi.
- Tannarxi kiritilmagan mahsulot 0 tannarx bilan sotiladi; oyna shunday mahsulotlar sonini ko‘rsatadi.
- Omborda yuritilmaydigan mahsulot (masalan, tayyor taom) uchun provodka bo‘lmaydi, faqat hisob-kitob.
- **Cheklov:** zaxira schyoti faqat sotuvda kamayadi. Boshlang‘ich qoldiq va yetkazib beruvchidan kirimlar
  schyotlarga tushmaguncha balansda zaxira manfiy ko‘rinadi. Oyna “ombor bo‘yicha” va “schyotlar bo‘yicha”
  zaxirani yonma-yon ko‘rsatadi. Kirimlar 2.3-bo‘limdagi xarid hisob-fakturasi bilan schyotga tushadi;
  boshlang‘ich qoldiqni buxgalter alohida provodka bilan kiritadi.

### 2.2. Bank tushumi — karta, Click va Payme pullari

Kun yopilganda karta, Click va Payme savdolari **5112 “To‘lanmagan tushumlar”** schyotida qoladi: pul hali bankka
tushmagan. “Kassa va bank” bo‘limidagi **“Bankdan kutilayotgan tushumlar”** ro‘yxati ularni to‘lov turi bo‘yicha ko‘rsatadi.

Pul kelganda tarmoq rahbari yoki buxgalter **“Tushumni kiritish”** ni bosadi:

1. Bank qaysi kassa kunlari uchun to‘laganini belgilaydi (bitta tushum — bitta to‘lov turi).
2. Tushum sanasi, bank hisobi va **hisobga tushgan summani** kiritadi; ko‘chirma yoki reyestr raqami ixtiyoriy.
3. Farq avtomatik **komissiya** bo‘ladi va tanlangan xarajat schyotiga yoziladi (birinchi taklif — 9430; tanlov eslab qolinadi).

Natijada Odoo bitta bank ko‘chirmasi satrini yaratadi: “Dt bank (tushgan summa), Dt komissiya xarajati,
Kt 5112 (savdo summasi)” va uni o‘sha kunlarning POS to‘lovlari bilan solishtiradi. Billo alohida provodka yaratmaydi.

- Tushgan summa tanlangan kunlar savdosidan katta bo‘lishi mumkin emas; bir kun ikki marta qabul qilinmaydi.
- Komissiya 5% dan yuqori chiqsa, oyna ogohlantiradi (kunlar yoki summa xato bo‘lishi mumkin), lekin taqiqlamaydi.
- Xato kiritilgan tushum **“Qaytarib olish”** bilan bekor qilinadi: provodka olib tashlanadi, kunlar yana kutiladi.
- Bonus bilan to‘lov bu ro‘yxatga kirmaydi: bonus bankdan kelmaydi (6-bo‘lim, 2-savol).
- 3 kundan ortiq kutilayotgan savdo bo‘lsa, “Oy yakuni”da “Kassa va bank” satri “Tekshirish” bo‘ladi.
- Bank ko‘chirmasini fayldan import qilish hali yo‘q: summa qo‘lda kiritiladi.

### 2.3. Xarid hisob-fakturasi — yetkazib beruvchidan kirim

Ombordagi kirim hujjati tovarni omborga qo‘shadi, lekin buxgalteriyada hech narsa yozmaydi. Buxgalteriya →
**Hisob-fakturalar** → “Hisob-fakturasiz kirimlar” ro‘yxatida yetkazib beruvchidan qabul qilingan va hali
hisob-fakturasi kiritilmagan kirimlar turadi (filiallararo ko‘chirishlar bu yerga tushmaydi).

- **“Hisob-fakturani kiritish”**: yetkazib beruvchi (ro‘yxatdan yoki yangi: nom va STIR), hisob-faktura raqami va
  sanasi, QQS stavkasi, har bir mahsulotning xarid narxi. Miqdor kirimdan olinadi va o‘zgartirilmaydi; narx
  sifatida mahsulot tannarxi taklif qilinadi.
- **Provodkani Odoo yaratadi** (xarid hisob-fakturasi, `HISOB` jurnali): Dt tovar, Dt kiritilgan QQS,
  Kt yetkazib beruvchi qarzi. Billo o‘zi provodka yozmaydi. Bir kirimga bitta hisob-faktura.
- **Tovar qaysi schyotga tushadi** — “Hisob siyosati”ga bog‘liq:
  - tannarx o‘tkazish **yoqilgan** bo‘lsa: tovar zaxirasi (2920) — balansdagi zaxira to‘g‘rilanadi;
  - **o‘chirilgan** bo‘lsa: Odoo xaridni xarajat schyotiga (9120) yozadi va zaxira davr oxiridagi provodka bilan
    to‘g‘rilanadi. Sahifadagi foyda hisobi bu xaridni tannarx sifatida ikkinchi marta sanamaydi (sotilgan tovar
    tannarxi savdo satrlaridan olinadi), ammo bosh kitobda u xarajat bo‘lib turadi. Shuning uchun xaridlarni
    kiritishdan oldin tannarx o‘tkazishni yoqish tavsiya etiladi.
- **“Hisob-faktura yo‘q”** — boshlang‘ich qoldiq yoki hisob-fakturasiz kelgan tovar kirimini ro‘yxatdan olib tashlaydi.
- **“Qaytarib olish”** — xato kiritilgan hisob-fakturani bekor qiladi; kirim yana ro‘yxatga qaytadi.
- Davrda hisob-fakturasiz kirim qolgan bo‘lsa, “Oy yakuni”da “Hisob-fakturalar” satri “Tekshirish” bo‘ladi.
- **Hozircha yo‘q:** yetkazib beruvchiga to‘lovni kiritish (qarz 6010 da ochiq turadi), hisob-faktura narxidan
  mahsulot tannarxini avtomatik yangilash, har bir satrga alohida QQS stavkasi, elektron hisob-fakturani (EHF)
  operatordan yuklab olish.

### 2.4. Xarajatlar — ijara, kommunal, ish haqi va boshqalar

Buxgalteriya → **Xarajatlar**. Xarajat — Odoo’ning kassa yoki bank jurnalidagi ko‘chirma satri, qarshi tomoni
xarajat schyoti: Dt xarajat, Kt kassa yoki bank. Billo o‘zi provodka yozmaydi.

- **Xarajat turi** — egasi tushunadigan nom (ijara, kommunal, ish haqi, transport, reklama…). Har bir tur bitta
  xarajat schyotiga bog‘langan: egasi xarajatni turlar bo‘yicha ko‘radi, bosh kitob esa buxgalter schyotlar
  rejasida qoladi. Yangi yuridik shaxsga 9 ta boshlang‘ich tur beriladi (`l10n_uz`: 9410, 9420, 9430);
  oynada “+ Yangi tur” bilan nom va schyot tanlab qo‘shiladi. Schyotlarni buxgalter tasdiqlaydi.
- **“Xarajat qo‘shish”**: filial, tur, summa, sana, qayerdan to‘langani (kassa yoki bank hisobi), izoh.
  Xarajat tanlangan filialga yoziladi, hisob yuridik shaxsniki bo‘lsa ham.
- **Kassalardan olingan naqd pul.** Kassir kassadan pul olsa (“Kirim / chiqim”), Odoo o‘zi ko‘chirma satrini
  yaratadi, lekin u nima uchun olingani noma’lum bo‘lib turadi. Ro‘yxatda har bir summa **belgilanadi**:
  - **“Xarajat bo‘lgan”** → tur tanlanadi; Odoo yaratgan provodkaning noma’lum tomoni xarajat schyotiga
    almashtiriladi, ikkinchi provodka yaratilmaydi;
  - **“Bankka topshirilgan”** (inkassatsiya) → bank hisobi tanlanadi; pul kassadan “yo‘ldagi pul” schyoti (5710)
    orqali shu kuni bankka tushadi. Bu xarajat emas va foydaga ta’sir qilmaydi.
- **“Qaytarib olish”**: sahifada kiritilgan xarajat o‘chiriladi; kassa chiqimi esa qoladi (uni kassir qilgan) va
  yana belgilanishini kutadi.
- **Yuqoridagi to‘rt ko‘rsatkich**: davr xarajatlari (xarajat schyotlari bo‘yicha jami), shu yerda kiritilgani,
  boshqa hujjatlardan kelgani (bank komissiyasi, xarajat schyotiga yozilgan hisob-fakturalar) va
  belgilanmagan kassa chiqimi.
- **Hozircha yo‘q:** QQSli xarajat hisob-fakturasi (masalan, ijara uchun QQS bilan — bu yetkazib beruvchi
  hisob-fakturasi sifatida keyin qo‘shiladi), to‘lanmagan (qarzga) xarajat, ish haqi hisob-kitobi (soliqlar,
  6710 orqali hisoblash — hozir faqat to‘langan summa xarajatga yoziladi), kassaga kirimni (masalan, egasi
  qo‘ygan mayda pul) belgilash, xarajat turini qayta nomlash yoki arxivlash.

## 3. Uch alohida jarayon

1. **Fiskal chek** (`billo_fiscal`) — har bir savdo/qaytarish uchun bitta hujjat, provayder operatsiya ID, navbat va tiklash.
   - Faqat sinov uchun DEMO provayder bor. U “SINOV” belgisini qaytaradi, QR yaratmaydi.
   - Production uchun rasmiy tasdiq va real qurilmada sinov kerak.
2. **EHF (elektron hisob-faktura)** — operatorga yuborish kompaniya imzosi bilan alohida jarayon. Hozircha sahifa faqat holatni ko‘rsatadi: “yuborilmagan”.
3. **Soliq deklaratsiyasi** — sahifada faqat provodkalardan olingan **qoralama** ma’lumot bor: QQS, foyda solig‘i bazasi, aylanma.
   - Rasmiy yuborish uchun vakolat, tasdiqlangan format, imzo va soliq idorasining kvitansiyasi kerak.

## 4. 1C almashuv (`billo_1c`)

- Paket = **bitta yuridik shaxs (STIR) + bitta oy**. ZIP ichida quyidagi fayllar bor:
  - `package.csv` (kompaniya, STIR, davr, versiya, satrlar soni, debet/kredit, xesh);
  - `entries.csv`, `invoices.csv`, `cash_bank.csv` (`;` ajratuvchi, UTF-8 BOM).
- Har bir satrda barqaror **tashqi ID** bor (`billo-<db>-line-<id>`, `billo-<db>-move-<id>`). Qayta import qilinganda 1C yozuvni yangilaydi, dublikat yaratmaydi.
- Bir xil ma’lumot uchun qayta “Paket tayyorlash” bosilsa, o‘sha paket qaytariladi. Ma’lumot o‘zgargan bo‘lsa, yangi versiya chiqadi va eskisi “almashtirilgan” bo‘ladi.
- Debet ≠ kredit bo‘lsa, paket tayyorlanmaydi.
- Buxgalter 1C’da tekshirgach, paketni “Import qilindi” deb belgilaydi.
- REST almashuv 1C konfiguratsiyasi va versiyasi kelishilgandan keyin qo‘shiladi.

## 5. Kun (smena) yopilishida solishtirish

“Kunni yopish” oynasida quyidagilar ko‘rsatiladi:
- **Bank terminali:** terminal tasdiqlagan summa POS karta to‘lovlari bilan solishtiriladi. Noma’lum va ziddiyatli javoblar soni ham chiqadi.
- **Fiskal cheklar:** ro‘yxatdan o‘tgan summa POS summasi bilan solishtiriladi. Kutilayotgan va to‘xtagan cheklar soni ham chiqadi.

## 6. Buxgalter bilan tasdiqlanadigan ochiq savollar

1. Har STIR uchun schyotlar rejasi (`l10n_uz`), QQS stavkalari va qaysi mahsulotlar QQSsiz.
2. Bonus majburiyati qaysi schyotda turadi va bonus bilan to‘langan qism tushumga qanday kiradi.
3. Terminal, Click va Payme komissiyasi: xarajat schyoti (hozir 9430 taklif qilinadi) va bank ko‘chirmasi qaysi formatda keladi (fayldan import uchun).
4. Kompaniyalararo savdo (bitta mijoz bonusi A filialda yig‘ilib, B filialda sarflanganda): hisob-kitob qoidasi va jamlanmada eliminatsiya.
5. 1C: konfiguratsiya, versiya, asosiy tizim (hozir 1C deb belgilangan), import shabloni.
6. Foyda solig‘i stavkasi va aylanmadan soliq rejimidagi kompaniyalar ro‘yxati.
7. Xarid: tovar (2920), kiritilgan QQS (4411) va yetkazib beruvchi qarzi (6010) schyotlari; yetkazib beruvchiga to‘lov qaysi hujjat bilan kiritiladi; boshlang‘ich qoldiq provodkasi.
8. Xarajat turlari qaysi schyotlarga yoziladi (hozir 9410 / 9420 / 9430 taklif qilinadi), ish haqi va soliqlar qanday hisoblanadi, inkassatsiya uchun “yo‘ldagi pul” schyoti (5710).
