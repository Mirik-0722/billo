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

Domen sxemasi **tasdiqlangan** (egasi, 2026-12-23): `<kod>.billo.uz` — har bir firma, `admin.billo.uz` — boshqaruv
paneli, `billo.uz` — landing. DNS: `billo.uz` va `*.billo.uz` uchun server IP manziliga A yozuvi.
Wildcard TLS sertifikat (`*.billo.uz`) Let’s Encrypt’da faqat DNS-01 tekshiruvi bilan olinadi.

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

## 2a. Boshqaruv paneli (veb)

Firmalarni terminal o‘rniga brauzerdan boshqarish: `admin.<domen>` → **Firmalar** sahifasi
(`billo_platform` moduli, alohida `platform_admin` bazasi; mijoz bazalariga o‘rnatilmaydi).

| Amal | Nima bo‘ladi |
|---|---|
| Yangi firma | Nom, **subdomen** (kod), administrator emaili, tarif, oylik to‘lov, to‘langan muddat. Firma `tenant_<kod>` bazasini va `<kod>.<domen>` manzilini oladi |
| Parol | Rahbarning boshlang‘ich paroli. Topshirilgach "o‘chirish" bosiladi; rahbar birinchi kirishda o‘z parolini o‘rnatadi |
| Bloklash / blokdan chiqarish | Sabab bilan. Xodimlar kira olmaydi, ochiq sessiyalar tugaydi |
| Zaxira, Yangilash, Hammasini yangilash | `tenant.sh backup` / `update` (yangilashdan oldin zaxira) |
| Arxivlash | Zaxira + doimiy blok. Baza **o‘chirilmaydi**; panelda o‘chirish amali yo‘q |
| Sinxronlash | Serverda skript bilan yaratilgan firmalarni ro‘yxatga qo‘shadi |
| Mavjud bazani qo‘shish | Panelda yo‘q, serverda: `scripts/saas/tenant.sh import <kod> <manba-baza>`, keyin **Sinxronlash**. Manba baza faqat o‘qiladi, firma uning **nusxasini** oladi (foydalanuvchilar, parollar va PIN’lar manbadagidek). `--live` bo‘lmasa nusxa tashqariga hech narsa yubormaydi (pochta, Telegram, fiskal, terminal o‘chiq) |
| Tarix | Firma bo‘yicha barcha amallar: kim, qachon, natija |

To‘lov muddati o‘tgan firma ro‘yxatda belgilanadi, lekin **o‘zi bloklanmaydi**: bloklash operator qarori.

**Qanday ishlaydi.** Panel faqat buyruqni navbatga qo‘yadi. Serverdagi ishchi jarayon
(`scripts/saas/worker.py`) navbatni o‘qib, `scripts/saas/tenant.sh` ni ishga tushiradi va natijani qaytaradi.
Shu sabab veb-server baza yaratish yoki nusxalash huquqiga ega bo‘lmaydi. Ishchi jarayon token bilan
tanitiladi (bazada faqat xeshi saqlanadi); token va operator paroli `secrets/` papkasida (600, Git’ga kirmaydi).

```bash
scripts/saas/platform.sh init operator@billo.uz   # panel bazasi, operator hisobi (secrets/platform.env), worker tokeni
scripts/saas/worker.py                            # ishchi jarayon (doimiy ishlashi kerak: systemd / launchd)
scripts/saas/platform.sh update                   # panel modulini yangilash
scripts/saas/platform.sh token                    # yangi worker tokeni
```

SaaS serverining `dbfilter` qiymati: `^(tenant|platform)_%d$` (`config/odoo.saas.conf.example`).
`admin`, `www`, `app`, `api`, `mail` va shunga o‘xshash nomlar firma subdomeni bo‘la olmaydi.
Production’da `admin.<domen>` ga kirishni IP bo‘yicha cheklash tavsiya etiladi (nginx `allow` / `deny`).

**Lokal sinov (domensiz).** Brauzerlar `*.localhost` ni shu kompyuterga yo‘naltiradi:

```bash
export BILLO_URL_TEMPLATE='http://%s.localhost:8072'
scripts/saas/platform.sh init operator@billo.uz
scripts/saas/platform.sh serve 8072               # http://admin.localhost:8072, firmalar: http://<kod>.localhost:8072
scripts/saas/worker.py
```

Sinov serveri rejalashtirilgan ishlarsiz (`--max-cron-threads=0`) ishlaydi: tashqariga hech narsa yubormaydi.
Haqiqiy subdomenlar uchun domen, `*.domen` DNS yozuvi, TLS sertifikat va nginx kerak (`docs/saas/nginx.conf.example`).

Hali yo‘q: to‘lovlar tarixi va avtomatik hisob-faktura, firma subdomenini o‘zgartirish, firmaning o‘z domeni.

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
