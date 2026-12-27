# Billo ERP MVP — local starter

Bu MVP infratuzilmasining boshlang'ich fayllari, to'liq tayyor savdo tizimi emas.
MacBook Apple Silicon uchun Docker Desktop ishlayotgan bo'lishi kerak.

## 1. Ishga tushirish

ZIPni ochib terminalda shu papkaga o'ting.

```bash
bash scripts/setup.sh
docker compose up -d
docker compose ps
docker compose logs -f odoo
```

Brauzer: http://localhost:8069 (yoki .env ichidagi ODOO_PORT).
Master passwordni local terminalda `cat config/.master-password` orqali ko'ring.
Database Manager uchun ishlatiladi; Odoo login paroli emas.

## 2. Birinchi tenant

Odoo'ning Database Manager sahifasi yopiq (`list_db = False`): mijoz Odoo'ni ko‘rmasligi kerak.
Baza buyruq qatorida yaratiladi. Avval `config/odoo.conf` da baza nomini yozing
(`db_name` va `dbfilter`, masalan `babyshop` va `^babyshop$`), keyin:

```bash
docker compose run --rm --no-deps odoo odoo -d babyshop -i base --without-demo=all \
  --load-language=uz_UZ,ru_RU --stop-after-init
bash scripts/install-core.sh babyshop
```

`install-core.sh` faqat lokal development uchun. Ishlayotgan bazada avval backup oling.
Kompaniya nomi, administrator emaili va paroli bazani yaratgandan keyin Billo'da kiritiladi.

## 3. Saqlash

Named volume postgres_data barcha tenant databazalarini saqlaydi.
odoo_data esa filestore va Odoo runtime fayllarini saqlaydi.
`docker compose down` containerlarni to'xtatadi, volume saqlanadi.
PostgreSQL init skripti faqat yangi bo'sh volumeda ishga tushadi.
Parolni .env da o'zgartirish mavjud PostgreSQL rolini avtomatik o'zgartirmaydi.
`docker compose down -v` barcha local database va filestore'ni o'chiradi — backup bo'lmasa ishlatmang.

## 4. Cheklov
Bu local development konfiguratsiyasi. Database Manager internetga ochilmasin.
Production deployment, Telegram/fiskal/terminal/loyalty va custom UI hali yozilmagan.
Docker Compose ishga tushirilishi mahalliy MacBook'da tekshiriladi.

## 5. Odoo'ni birinchi sozlash

1. babyshop database: birinchi sinov kompaniyasi.
2. Alohida demo tenant: market_test (bitta Odoo install, boshqa database).
3. Har ikkisida turli test mahsuloti yaratib, login va ma'lumotlar ajralganini tekshiring.
   Tenantlarni bir xil brauzer sessionda aralashtirmaslik uchun Incognito oynasi ham ishlating.
4. babyshop ichida Settings > Users & Companies > Companies: beshta alohida STIR
   uchun beshta company. Avval 1 ta company, 1 ta warehouse, 1 ta POS bilan sinov.
   Markaziy ombor egasi qaysi STIRligi tasdiqlanmaguncha 6-kompaniyani yaratmang.
5. Inventory > Configuration > Warehouses: kerakli company warehouse.
6. Point of Sale ilovasida kassani sozlang, bitta stockable test mahsulotini
   kirim qiling, test cash savdosi va stock chiqimini tekshiring.
7. Bu test soliq/fiskal chek yoki haqiqiy terminal tranzaksiyasi emas.

## 6. Custom Python kodini o'rganish

billo_core/models/res_company.py standart res.company modeliga ixtiyoriy
billo_code maydonini qo'shadi (ichki kod, STIR emas); u kompaniya formasida
faqat administratorga ko'rinadi. Barcha Billo modullari ro'yxati: `addons/README.md`.
PyCharm'da loyihaning ildiz papkasini oching.

Install:

```bash
bash scripts/module.sh install babyshop billo_core
```

Python yoki XML model kodini o'zgartirgandan so'ng, yangilash:

```bash
bash scripts/module.sh update babyshop billo_core
```

Bu servisni vaqtincha to'xtatadi, barcha test tenantlarga ta'sir qiladi.
Production'da backup, staging va tenantga mos migration zarur.

ORM'ni o'qish uchun Odoo shell:

```bash
docker compose run --rm odoo odoo shell -d babyshop
```

Shell ichida:

```python
env['res.company'].search([]).read(['name', 'billo_code'])
```

Odoo source code'ni o'zgartirmang. Custom modullar shu repositoryda saqlanadi.

## 7. Billo modullari (Sprint 1)

Modullar: `billo_core`, `billo_web`, `billo_branch`, `billo_product`, `billo_inventory`,
`billo_dashboard` (batafsil: `addons/README.md`). Hisobot: `docs/sprint-1.md`.

Ish bazasida sinamang. Avval backup oling va neytrallangan nusxada sinang
(`docs/environment.md` dagi `billo_test` va `billo-test-odoo` sinov serveri):

```bash
# o'rnatish / yangilash (tarjimalar bilan)
docker compose run --rm --no-deps odoo odoo -d billo_test \
  -i billo_dashboard,billo_inventory --i18n-overwrite --stop-after-init --no-http

# sinov foydalanuvchilari (faqat neytrallangan baza), parollar .env.test-users da
bash scripts/seed-test-users.sh billo_test

# testlar: docs/testing.md
python3 scripts/acceptance_rpc.py
node scripts/ui_smoke.mjs --out /tmp/billo-ui
```

Billo ekrani: `/odoo/billo` (yoki Odoo menyusidagi "Billo" ilovasi).

## 8. SaaS va serverga chiqarish

- Har bir firma — alohida baza, boshqaruv paneli, firma ochish / bloklash / zaxira: `docs/saas.md`.
- Coolify orqali deploy va CI/CD (`Dockerfile`, `deploy/coolify/`, `.github/workflows/ci.yml`): `docs/coolify.md`.
- Production talablari va ochiq qarorlar: `docs/production.md`.
