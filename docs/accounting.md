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
| Tannarx | Ombor baholash (Odoo, real-time valuation) | Sotilgan tovar tannarxi | Tovar zaxirasi | Mahsulot kategoriyasida baholash usuli tanlanadi |
| Yetkazib beruvchidan kirim | Ombor / xarid hisob-fakturasi | Tovar zaxirasi | Yetkazib beruvchi qarzi | |
| Terminal komissiyasi | Bank ko‘chirmasi solishtirilganda | Bank xizmatlari xarajati | Bank | Bank tushumi savdodan kam keladi; farq komissiya |

POS uchun kassalar debitor schyoti — **4011 “Kassalar debitor qarzi (POS)”**. U `billo_pos` tomonidan bosh
kompaniyada bir marta yaratiladi, filiallar shu schyotdan foydalanadi.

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
3. Terminal komissiyasi: foizi, qaysi schyot, bank ko‘chirmasi qanday keladi.
4. Kompaniyalararo savdo (bitta mijoz bonusi A filialda yig‘ilib, B filialda sarflanganda): hisob-kitob qoidasi va jamlanmada eliminatsiya.
5. 1C: konfiguratsiya, versiya, asosiy tizim (hozir 1C deb belgilangan), import shabloni.
6. Foyda solig‘i stavkasi va aylanmadan soliq rejimidagi kompaniyalar ro‘yxati.
