# Billo custom addonlar

Odoo 19 Community uchun. Odoo yadrosi o‘zgartirilmaydi; hamma narsa shu papkadagi modullarda.

| Modul | Vazifasi | Bog‘liqlik |
|---|---|---|
| `billo_core` | Billo rollari, `billo.workspace` (bootstrap API), `billo.request` (takroriy so‘rovdan himoya), kompaniya `billo_code` maydoni, so‘m belgisi `so‘m` | `base`, `web` |
| `billo_web` | "Billo" ilovasi: menyu, OWL layout (header, yon menyu, footer), umumiy komponentlar, bosh sahifa | `billo_core` |
| `billo_branch` | Ruxsatli filial va ombor tanlovi, server tomonda ombor tekshiruvi | `billo_core`, `stock` |
| `billo_product` | Mahsulotlar sahifasi, tezkor forma, kategoriyalarni boshqarish, Excel/CSV import, shtrix-kod unikalligi, MXIK/qadoq kodi | `billo_web`, `billo_branch`, `product`, `stock`, `barcodes`, `base_import` |
| `billo_inventory` | Qoldiq, ombor hujjatlari, kirim, boshlang‘ich qoldiq; partiya va yaroqlilik muddati (FEFO, “Partiya va muddat” tabi); filiallararo ko‘chirish (tranzit, qisman qabul, yetishmovchilik; boshqa STIRga buxgalter tasdig‘i bilan) | `billo_product`, `stock`, `product_expiry` |
| `billo_dashboard` | Boshqaruv paneli (savdo, qaytarish, to‘lovlar, kam qolgan), CSV | `billo_web`, `billo_branch`, `point_of_sale` |
| `billo_brand` | Billo login sahifasi (Odoo belgilarisiz), UZ/RU tanlovi, kirgandan keyin Billo’ga yo‘naltirish, ommaviy ro‘yxatdan o‘tish o‘chiq; kirish qoidasi: faqat rahbar (admin) va buxgalter email + parol bilan, filial menejeri, omborchi va kassir faqat takrorlanmaydigan 6 xonali PIN bilan (ro‘yxatdan o‘tgan qurilmada) kiradi | `web`, `auth_signup`, `billo_web` |
| `billo_crm` | Mijozlar (B06): telefonni yagona formatga keltirish, bitta raqam — bitta mijoz (parallel ro‘yxatga olishda ham), kassa uchun telefon bo‘yicha qidirish va ro‘yxatga olish, "Mijozlar" sahifasi (KPI, tarix faqat o‘z filiallari bo‘yicha, birlashtirish, eksport). Batafsil: `docs/crm.md` | `billo_web`, `billo_branch`, `point_of_sale` |
| `billo_pos` | Kassalar va Billo ePOS (B07): kassalarni qo‘shish, “Shu kompyuterni ulash”, kassa ekrani Billo dizaynida (qidiruv/skaner, kategoriyalar, qoldiq, savat, mijoz telefon bo‘yicha, naqd/terminal/aralash to‘lov, qaytim, qator chegirmasi kassir limiti bilan, Billo chek 58/80 mm va “Chek dizayni” sahifasi, smena oynalari, offline ogohlantirish, ochiq smenada arxivlash taqiqi, Qulflash → PIN). Odoo POS assetlari orqali kengaytirilgan: offline, smena va bitta savdo = bitta to‘lov Odoo’dan | `billo_staff`, `billo_inventory`, `billo_crm`, `point_of_sale` |
| `billo_loyalty` | Billo Bonus (B08): butun tarmoq uchun mijozning yagona bonus hisobi, o‘zgarmas operatsiyalar jurnali (hisoblash, rezerv, yechish, bo‘shatish, qaytarish, muddat o‘tishi, tuzatish), parallel yechishdan himoya (hisob qatori qulflanadi), kassada “Bonus bilan to‘lash” (alohida to‘lov usuli; offline’da bloklanadi), qaytarishda proporsional qayta hisoblash, “Sodiqlik dasturi” sahifasi: qoidalar, KPI, filiallar hisoboti, mijoz bonusi. Odoo `loyalty`/`pos_loyalty` ishlatilmaydi (kompaniyaga bog‘langan, rezervsiz) | `billo_pos`, `billo_crm` |
| `billo_staff` | Xodimlar va huquqlar: ro‘yxat, yangi xodim, rol, filiallar, kassa, PIN (menejer, omborchi, kassir uchun majburiy), boshlang‘ich parol (rahbar, buxgalter), arxivlash. Filial menejeri faqat kassir va omborchi qo‘sha oladi, tarmoq rahbari esa menejer va buxgalter ham qo‘sha oladi | `billo_brand`, `billo_branch`, `point_of_sale` |
| `billo_integrations` | “Integratsiyalar” sahifasi (B09–B11): fiskal, terminal, Telegram, onlayn to‘lov, printer, skaner kartalari; boshqa modullar o‘z kartasini qo‘shadi | `billo_web` |
| `billo_terminal` | Bank terminali (B09): kassa uchun terminal, operatsiya ID, takroriy to‘lovdan himoya, noma’lum holat va holatni tekshirish, qo‘lda hal qilish (menejer + izoh), qaytarish, smena yopilishida solishtirish, imzolangan callback. Faqat sinov uchun DEMO adapter; karta raqami, PIN, CVV jurnalga yozilmaydi | `billo_pos`, `billo_integrations` |
| `billo_fiscal` | Fiskal chek (B10): har bir savdo/qaytarish uchun bitta hujjat, navbat, kechikkan va noma’lum holatlar, qayta urinish, chekda holat, smena yopilishida solishtirish. Production faqat sertifikat va real qurilma sinovidan keyin | `billo_pos`, `billo_product`, `billo_integrations` |
| `billo_telegram` | Telegram bildirishnomalari (B11): savdo va qaytarish xabarlari (telefon raqamisiz), navbat va qayta urinish, sinov bazasida yuborilmaydi, token frontend va jurnalda ko‘rinmaydi | `billo_pos`, `billo_integrations` |
| `billo_accounting` | “Buxgalteriya” sahifasi (B12): yuridik shaxs va oy bo‘yicha umumiy ko‘rinish, provodkalar, hisob-fakturalar, kassa va bank, balans va foyda, soliq qoralamalari, oy yakuni tekshiruvi, CSV. Batafsil: `docs/accounting.md` | `billo_pos`, `account` |
| `billo_1c` | 1C almashuv (B12): STIR + oy bo‘yicha ZIP paket (CSV), barqaror tashqi ID, versiyalar, takroriy paket yaratilmaydi, buxgalter importni tasdiqlaydi | `billo_accounting` |
| `billo_saas` | SaaS mijoz bazasi (B13): holat (faol / bloklangan / arxiv), bloklanganda kirish yopiladi. Boshqaruv: `scripts/saas/tenant.sh`, batafsil: `docs/saas.md` | `base`, `web` |

O‘rnatish: Apps → "Billo" yoki `billo_dashboard`, `billo_inventory`, `billo_staff`, `billo_pos`, `billo_crm` va `billo_loyalty` ni o‘rnatish qolganlarini ham o‘rnatadi.

Har bir modulda `tests/` (Python) va `i18n/` (`uz.po`, `ru.po`, `.pot`) bor.
Hujjatlar: `docs/roles.md`, `docs/dashboard.md`, `docs/design.md`, `docs/testing.md`, `docs/sprint-1.md`, `docs/crm.md`, `docs/accounting.md`, `docs/saas.md`, `docs/production.md`.
