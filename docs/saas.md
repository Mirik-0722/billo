# Billo SaaS — har bir mijoz uchun alohida baza (B13)

## 1. Tuzilma

| Narsa | Qanday ajratilgan |
|---|---|
| Ma’lumotlar bazasi | Har bir mijoz uchun alohida baza: `tenant_<kod>` |
| Fayllar (filestore) | `/var/lib/odoo/filestore/tenant_<kod>`: baza nomi bo‘yicha alohida |
| Manzil | `<kod>.billo.uz` faqat `tenant_<kod>` bazasini ochadi (`dbfilter = ^tenant_%d$`) |
| Maxfiy ma’lumotlar | Mijoz admini paroli `secrets/tenants/<kod>.env` faylida (600, Git’ga kirmaydi) |
| Baza menejeri | O‘chirilgan: `list_db = False`, nginx `/web/database/*` ni yopadi |
| Holat | `billo_saas` moduli: `active` / `blocked` / `archived`. Uni faqat platforma o‘zgartiradi |

Mijozning bazasi **boshqa mijozning bazasidan nusxa olinmaydi**: har bir yangi baza Billo modullaridan noldan
o‘rnatiladi, demo ma’lumotlarsiz.

Domen sxemasi `<kod>.billo.uz` — **taklif**. DNS sozlashdan oldin tasdiqlang (task-2.md, B13).

Fayllar:
- `config/odoo.saas.conf.example` — SaaS serverining `odoo.conf` namunasi.
- `docs/saas/nginx.conf.example` — TLS va host→baza yo‘naltirish.
- `scripts/saas/tenant.sh` — mijozni boshqarish.
- `scripts/saas/acceptance.py` — izolyatsiya bo‘yicha qabul sinovi.

## 2. Mijozni boshqarish

```bash
scripts/saas/tenant.sh create  babyshop admin@babyshop.uz   # yangi baza, admin paroli secrets/tenants/babyshop.env da
scripts/saas/tenant.sh block   babyshop "to‘lov kechikdi"   # kirish yopiladi, ochiq sessiyalar keyingi so‘rovda tugaydi
scripts/saas/tenant.sh unblock babyshop
scripts/saas/tenant.sh archive babyshop                     # avval zaxira, keyin doimiy blok. Baza O‘CHIRILMAYDI
scripts/saas/tenant.sh list
```

- Bloklangan mijozning foydalanuvchisi tizimga kira olmaydi. Boshqa mijozlarga bu ta’sir qilmaydi.
- Bazani o‘chirish obuna jarayoniga **bog‘lanmagan**. Arxivlangan bazani o‘chirish uchun alohida qaror kerak, u qo‘lda bajariladi:
  1. zaxira tekshiriladi;
  2. qonuniy saqlash muddati o‘tgani tasdiqlanadi;
  3. ikki kishi tasdiqlaydi.
- Yangi mijoz yaratilgach, `tenant_<kod>` nomini SaaS `odoo.conf` faylidagi `db_name` ro‘yxatiga qo‘shing. Shunda uning rejalashtirilgan ishlari ishlaydi: fiskal navbat, Telegram, terminal holati.

## 3. Zaxira va tiklash (bitta mijoz)

```bash
scripts/saas/tenant.sh backup  babyshop                     # backups/tenants/babyshop/<vaqt>/: dump + filestore + SHA256SUMS
scripts/saas/tenant.sh restore babyshop backups/tenants/babyshop/<vaqt> --yes
```

- Tiklashdan oldin joriy baza o‘chirilmaydi. U `tenant_<kod>_pre_<vaqt>` nomi bilan saqlanib qoladi, fayllari ham.
- Tiklash faqat shu mijozga ta’sir qiladi. Qabul sinovi buni tekshiradi.
- Zaxiralarni boshqa serverga ham nusxalang (masalan, kunlik `rsync`), va oyda bir marta sinov serverida tiklab ko‘ring.

## 4. Yangilash (bazama-baza)

```bash
scripts/saas/tenant.sh update babyshop             # bitta mijoz
scripts/saas/tenant.sh update --all                # hammasi, bittadan
scripts/saas/tenant.sh update --all billo_pos      # faqat bitta modul
```

- Har bir baza oldin zaxiralanadi, keyin yangilanadi.
- Bitta bazada xato bo‘lsa, qolganlari davom etadi. Jurnal: `backups/tenants/<kod>/update-<vaqt>.log`.
- Yangi versiyani avval sinov mijozida (`tenant_qa1`) tekshiring.

## 5. Monitoring

- Odoo jurnalining har bir satrida baza nomi bor. Bitta mijozni kuzatish uchun: `grep tenant_<kod> /var/log/odoo/odoo.log`.
- Kuzatiladigan narsalar:
  - `/web/login` sog‘liq tekshiruvi (har bir host uchun);
  - disk joyi (filestore va zaxiralar);
  - PostgreSQL ulanishlar soni;
  - xatolar: ERROR / CRITICAL;
  - fiskal navbatda `failed` hujjatlar;
  - Telegram xabarlarida `failed`.

## 6. Qabul sinovi (izolyatsiya)

`scripts/saas/acceptance.py` ikki sinov mijozda (`qa1`, `qa2`) quyidagilarni tekshiradi:
- host faqat o‘z bazasini ochadi; noma’lum host hech qanday bazani ochmaydi;
- baza menejeri va bazalar ro‘yxati yopiq;
- A mijozning admini B hostida kira olmaydi; A sessiyasi B hostida ishlamaydi;
- B mijoz A ning ma’lumotlarini ko‘rmaydi;
- A bloklanganda A kira olmaydi va ochiq sessiyasi tugaydi, B esa ishlashda davom etadi;
- A ni zaxiradan tiklash B ni o‘zgartirmaydi.

2026-12-21 natijasi: **17/17 PASS**. Sinov vaqtinchalik server orqali o‘tkazildi: `dbfilter=^tenant_%d$`, `list_db=False`, 8072-port.
