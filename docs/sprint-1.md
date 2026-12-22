# Sprint 1 hisoboti (B00–B05)

Sana: 2026-12-21. Test natijalari: [testing.md](testing.md). Muhit: [environment.md](environment.md).

## B00 — muhitni aniqlash va xavfsiz sinov bazasi

- **O‘zgargan fayllar:** `.gitignore`, `.env.example`, `config/odoo.conf.example`, `docs/environment.md`.
- **Buyruqlar:** `pg_dump -Fc mirik0722`, filestore arxivi, `createdb billo_test` + `pg_restore`,
  `odoo neutralize -d billo_test`, `database.uuid` almashtirish, `ru_RU` tilini yuklash,
  sinov serveri `billo-test-odoo` (127.0.0.1:8071, faqat `billo_test`, cron’siz).
- **Testlar:** backup’dan tiklash; `database.is_neutralized = true`.
- **Qolgan:** master parol belgisi (`__MASTER_PASSWORD__`), 5-kompaniya, `GA-W` ombori egasi.

## B01 — `billo_core`: rollar va xavfsiz server API

- **Fayllar:** `billo_core/security/*`, `models/billo_workspace.py`, `models/billo_request.py`,
  `tools/request_key.py`, `views/res_company_views.xml`, `tests/*`, `i18n/*`.
- **Nima qilindi:** "Billo" toifasi, 4 ta rol tanlovi (`res.groups.privilege`), 8 guruh ([roles.md](roles.md));
  `billo.workspace.get_bootstrap()` — foydalanuvchi, ruxsatli kompaniyalar, tillar, rollar;
  `billo.request` — brauzer so‘rov kaliti bo‘yicha takroriy bosishdan himoya (unique index + `ON CONFLICT`);
  `billo_code` kompaniya formasida (faqat administrator).
- **Testlar:** `test_workspace.py`, `test_request.py`.

## B02 — `billo_web`: Billo menyusi va OWL layout

- **Fayllar:** `billo_web/` (manifest `application: True`, ikonka, `views/billo_menus.xml`,
  `static/src/{core,components,layout,pages/home,styles}`, `models/billo_workspace.py`, testlar, `i18n`).
- **Nima qilindi:** Apps’dan o‘rnatiladigan "Billo" ilovasi; `ir.actions.client` tegi `billo.app`
  (OWL registry kaliti bilan bir xil), URL `/odoo/billo`; header (filial = kompaniya tanlovi
  `user.activateCompanies` orqali, ombor tanlovi, UZ/RU/EN, profil), yon menyu (server qaytargan
  ruxsatli menyular), footer; umumiy komponentlar (holatlar, jadval, qidiruv, sahifalash, KPI);
  barcha uslublar `.billo-app` ichida; telefon uchun drawer va kartochkali jadval.
- **Testlar:** `test_menus.py`; `ui_smoke.mjs` (3 o‘lcham, til almashish).

## B03 — `billo_branch`: filial va ombor tanlovi

- **Fayllar:** `billo_branch/models/billo_workspace.py`, `security/billo_branch_security.xml`, testlar.
- **Nima qilindi:** faqat faol kompaniyalarga tegishli va o‘qish huquqi bor omborlar; har bir server
  metodi `warehouse_id` ni qayta tekshiradi (`_billo_get_warehouse`).
- **Testlar:** `test_branch.py`, RPC T03.

## B04 — `billo_product`: mahsulot katalogi

- **Fayllar:** `billo_product/` (MXIK va qadoq kodi maydonlari, `billo.catalog`, atributlar
  ma’lumoti, mahsulotlar sahifasi va tezkor forma).
- **Nima qilindi:** qidiruv (shtrix-kod aniq mosligi birinchi), toifa filtri, arxiv, sahifalash,
  import (standart `base_import`), tezkor forma; shtrix-kod matn sifatida, DB darajasida unique
  index + advisory lock + so‘rov kaliti (parallel takrorlanmaydi); tannarx faqat ruxsatli rollarga;
  harakati bor mahsulotda o‘lchov birligini o‘zgartirish taqiqlangan.
- **Testlar:** `test_catalog.py`, RPC T04, UI’da ikki marta bosish.

## B05 — `billo_inventory` va `billo_dashboard`

- **Fayllar:** `billo_inventory/` (qoldiq, hujjatlar, inventarizatsiya, kirim va boshlang‘ich qoldiq
  dialogi), `billo_dashboard/` (formulalar — [dashboard.md](dashboard.md), sahifa, CSV).
- **Nima qilindi:** kirim faqat `stock.picking` + `button_validate()` orqali; boshlang‘ich qoldiq
  faqat tarixi yo‘q mahsulotga, `inventory_mode` quant + `action_apply_inventory()` orqali
  (ikkalasi birga emas); `stock.quant` ga SQL bilan yozilmaydi; panel serverda agregatsiya qiladi.
- **Testlar:** `test_inventory.py`, `test_dashboard.py`, RPC T05.

## Tarjima (UZ/RU)

Har bir modulda `i18n/<modul>.pot`, `uz.po`, `ru.po` (≈330 matn). Yangilash:

```bash
docker compose run --rm --no-deps odoo odoo -d billo_test -u <modullar> --i18n-overwrite --stop-after-init --no-http
```

## Ochiq savollar / blokerlar

1. **Dizayn:** Figma fayli olindi va [design.md](design.md) ga yozildi (31 ekran). Kod hali vaqtinchalik ko‘k tokenlarda — dizaynga moslash keyingi ish.
2. **5-kompaniya** va **markaziy ombor egasi** (qaysi STIR) aniqlanmagan.
3. **`GA-W` ombori** Buxoro kompaniyasiga biriktirilgan; Romitan va Vobkent’da ombor yo‘q.
4. **Kassalar (`pos.config`)** yo‘q — POS savdo oqimi faqat Python testida sinalgan.
5. **Tannarx** standart Odoo RPC orqali kassirga ochiq ([roles.md](roles.md), "Ma’lum cheklov").
6. **Master parol** `config/odoo.conf` da haqiqiy emas — `scripts/setup.sh` bilan yangilash kerak.
7. **UZS belgisi** `лв` — administrator `so‘m` ga o‘zgartirishi tavsiya etiladi.
8. Hali qilinmagan: mahsulot variantlarini Billo formasida yaratish (hozir Odoo formasida),
   importda dublikat siyosati (hozir standart `base_import`), partiya/yaroqlilik muddati (FEFO),
   kompaniyalararo ko‘chirish, OWL uchun JS unit testlari.
9. `mirik0722` ga modullar o‘rnatilmagan. Asosiy server `-u` siz ishga tushirilsa, eski `billo_core`
   bazasi yangi kod bilan mos kelmasligi mumkin: avval backup, keyin
   `scripts/module.sh update mirik0722 billo_core` va qolgan modullarni o‘rnatish.
