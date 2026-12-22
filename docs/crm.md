# Billo mijozlari (B06 — `billo_crm`)

## Telefon raqami
- Raqam yagona formatda (E.164) saqlanadi: `+998931234567`. Ekranda `+998 93 123 45 67` ko‘rinishida chiqadi.
- O‘zbekiston raqamini kodsiz yozish mumkin: `93 123 45 67`, `(93) 123-45-67`, `998931234567`, `+998 93 123 45 67` va `00998931234567` — hammasi bitta raqam.
- Boshqa davlat raqami faqat o‘z kodi bilan qabul qilinadi (`+7 916 …`). Kodsiz noaniq raqam (`8 916 …`) rad etiladi, uni majburan +998 ga aylantirmaymiz.

## Bitta raqam — bitta mijoz
- Mijoz `res.partner` yozuvi bo‘lib, `company_id` bo‘sh. Shuning uchun u barcha filiallarda ko‘rinadi va bonus profili umumiy bo‘ladi.
- `res_partner(billo_phone)` ustida qisman unikal indeks bor (`WHERE billo_phone IS NOT NULL`). U faqat Billo mijozlariga ta'sir qiladi; yetkazib beruvchi va boshqa kontaktlar cheklanmaydi.
- Ikki kassa bir vaqtda bitta raqamni ro‘yxatga olsa:
  - ro‘yxatga olishdan oldin shu raqam uchun `pg_try_advisory_xact_lock` olinadi;
  - lock band bo‘lsa, `ConcurrencyError` chiqadi va Odoo so‘rovni yangi tranzaksiyada qayta bajaradi; ikkinchi urinishda mavjud mijoz topiladi;
  - lock ham chetlab o‘tilsa, unikal indeks ikkinchi yozuvni rad etadi va u ham qayta urinishga aylanadi.
- Qabul sinovi: `node scripts/crm_concurrency.mjs` (sinov serveri 8071): 6 ta parallel so‘rov → 1 ta profil.

## Kim nimani ko‘radi
| Amal | Kassir | Filial menejeri | Tarmoq rahbari |
|---|---|---|---|
| Telefon bo‘yicha qidirish, FIO bilan ro‘yxatga olish (`find_customer`, `register_customer`) | ✅ qisqa ism (`Madina E.`) va yashirin telefon (`+998 93 ••• 45 67`) | ✅ | ✅ |
| "Mijozlar" sahifasi, xaridlar tarixi | — | ✅ faqat o‘z filiallaridagi savdolar | ✅ o‘z filiallari |
| Ism va telefonni o‘zgartirish, yangi mijoz | — | ✅ | ✅ |
| Takroriy profillarni birlashtirish | — | — | ✅ |
| CSV eksport | — | ✅ | ✅ |

Savdoni mijozsiz ham yakunlash mumkin, chunki mijoz majburiy emas.

## Keyingi bosqichlar bilan bog‘liqlik
- Kassa ekranidagi "+ Mijoz qo‘shish" tugmasi B07 (Billo ePOS) da shu API'ga ulanadi. Hozirgi standart Odoo POS ekranida kassir kontakt yaratsa, `billo_phone` to‘ldirilmaydi. Bu ekran B07 da almashtiriladi.
- Bonus balansi B08 (`billo_loyalty`) da `billo.crm._bonus_balances()` orqali to‘ldiriladi. Unga qadar "—" ko‘rsatiladi.
