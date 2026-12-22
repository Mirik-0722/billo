# B00 — topilgan muhit

Tekshirilgan sana: 2026-12-21. Bu faylda parollar, tokenlar va `.env` qiymatlari yo‘q.

## Versiyalar

| Komponent | Qiymat |
|---|---|
| Odoo | 19.0 Community, build `19.0-20261215` (Docker image `odoo:19.0`, linux/arm64) |
| Python (Odoo konteyneri ichida) | 3.12.3 |
| PostgreSQL | 16.16 (Docker image `postgres:16`) |
| Docker / Compose | 28.3.2 / v5.8.0, Docker Desktop (macOS, Apple Silicon) |
| Brauzer testlari | Google Chrome (headless), Node.js 22 |

## Ishga tushirish usuli

- Docker Compose loyihasi: `billo-erp` (`docker-compose.yml`), servislar `postgres` va `odoo`.
- Odoo porti faqat lokal: `127.0.0.1:${ODOO_PORT:-8069}`; `.env` da `ODOO_PORT=8070`. Sinov serveri shuning uchun 8071 da.
- Konfiguratsiya: hostda `config/odoo.conf` (Git’ga kirmaydi, namunasi `config/odoo.conf.example`),
  konteynerda `/etc/odoo/odoo.conf`.
- Addons yo‘li: hostdagi `./addons` → konteynerda `/mnt/extra-addons` (read-only).
  Odoo’ning standart addonlari image ichida (`/usr/lib/python3/dist-packages/odoo/addons`).
- Volume’lar: `billo-erp_postgres_data` (barcha bazalar), `billo-erp_odoo_data`
  (`/var/lib/odoo`: filestore, sessiyalar).
- DB foydalanuvchisi `odoo`; paroli `.env` dagi `POSTGRES_ODOO_PASSWORD` orqali beriladi
  (entrypoint `--db_password` sifatida qo‘shadi).
- Muhim konfiguratsiya qiymatlari: `workers = 0`, `max_cron_threads = 5`, `dbfilter = .*`,
  `list_db = True`, `proxy_mode = False`. Bu faqat lokal development uchun.

## Bazalar

| Baza | Holati | Izoh |
|---|---|---|
| `mirik0722` | mavjud ish bazasi (≈77 MB) | **Tegilmagan.** Unda modul o‘rnatish/yangilash qilinmadi. |
| `billo_test` | `mirik0722` nusxasidan tiklangan | Neytrallangan (`odoo neutralize`), `database.uuid` almashtirilgan, `ru_RU` qo‘shilgan. Barcha Billo modullari shu yerda sinaldi. |
| `billo_fresh` | bo‘sh, demo ma’lumotsiz | T01: modullarni noldan o‘rnatish va qayta yangilash testi. |

`mirik0722` ichidagi holat (B00 vaqtida):

- O‘rnatilgan modullar: 95 ta, jumladan `point_of_sale`, `stock`, `l10n_uz`, `billo_core` (eski versiya).
- Tillar: `en_US`, `uz_UZ`.
- Kompaniyalar (4 ta, spetsifikatsiyada 5 ta):
  1. Baby Shop - Buxoro (id 1)
  2. Baby Shop - Gala Osiyo (id 2)
  3. Baby Shop - Romitan (id 3)
  4. Baby Shop - Vobkent (id 4)
  Hammasining valyutasi UZS.
- Omborlar: `BU-W` (id 1) va `GA-W` (id 2) — **ikkalasi ham kompaniya 1 (Buxoro) ga tegishli.**
  Romitan va Vobkent uchun ombor yo‘q.
- Kassalar (`pos.config`): yo‘q.
- Mahsulotlar: 2 ta; `stock.quant` yozuvlari yo‘q.
- Chiquvchi pochta serverlari: yo‘q.
- Ishlatuvchilar: administrator (4 kompaniya) va yana bitta foydalanuvchi (kompaniya 1 va 2).

## Backup

- `backups/mirik0722_20261221_004125.dump` — `pg_dump -Fc` (≈9.5 MB).
- `backups/mirik0722_20261221_004125_filestore.tgz` — filestore (≈7.8 MB).
- `backups/*.sha256` — nazorat summalari.
- `backups/` papkasi `chmod 700` va `.gitignore` da. Restore tekshirildi: `billo_test` shu dumpdan yaratilgan.

## Sinov serveri

Asosiy `odoo` konteyneri to‘xtatilgan holda topildi va shunday qoldirildi. Sinov uchun alohida konteyner:

```bash
docker compose run -d --name billo-test-odoo --no-deps -p 127.0.0.1:8071:8069 odoo \
  odoo -d billo_test --db-filter='^billo_test$' --max-cron-threads=0
```

- Faqat `billo_test` bazasini ko‘radi, cron ishlamaydi, tashqi xabar yuborilmaydi (baza neytrallangan).
- To‘xtatish: `docker stop billo-test-odoo && docker rm billo-test-odoo`.

## Topilgan muammolar (B00)

1. `config/odoo.conf` ichida `admin_passwd` hali `__MASTER_PASSWORD__` belgisi bilan turibdi —
   ya’ni master parol haqiqiy emas. `scripts/setup.sh` ni qayta ishlatib kuchli parol yarating
   (yoki `list_db = False` qiling). Kod bilan o‘zgartirilmadi.
2. `scripts/setup.sh` `config/odoo.conf.example` faylini kutardi, u yo‘q edi — qo‘shildi.
3. Gala Osiyo ombori (`GA-W`) Buxoro kompaniyasiga biriktirilgan. Filial bo‘yicha qoldiq va
   ruxsatlar to‘g‘ri ishlashi uchun uni Gala Osiyo kompaniyasiga o‘tkazish kerakmi — tasdiqlash kerak.
4. Beshinchi kompaniya (STIR) va markaziy ombor egasi aniqlanmagan.
5. Odoo’ning UZS valyutasi belgisi standart `лв`. Ekranlarda `so‘m` ko‘rinishi uchun administrator
   Settings → Currencies → UZS → Symbol qiymatini `so‘m` ga o‘zgartirishi mumkin (kod bilan o‘zgartirilmadi).
6. Git repozitoriyasida hali commit yo‘q; `.gitignore` qo‘shildi (`.env`, `config/odoo.conf`,
   `backups/`, `.env.test-users` va h.k. kirmaydi).
