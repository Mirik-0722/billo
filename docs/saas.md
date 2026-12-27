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
DNS Cloudflare’da boshqariladi: TLS uchun Cloudflare “Origin Certificate” (`billo.uz`, `*.billo.uz`) ishlatiladi,
SSL rejimi — **Full (strict)**. O‘rnatish tartibi: 7-bo‘lim.

Fayllar:
- `config/odoo.saas.conf.example` — SaaS serverining `odoo.conf` namunasi.
- `deploy/saas/nginx/` — nginx: panel va firmalar uchun sayt, Cloudflare va proxy sozlamalari.
- `deploy/saas/systemd/` — worker xizmati va tungi zaxira taymeri.
- `deploy/saas/docker-compose.override.yml` — server uchun qo‘shimcha (websocket porti, jurnal hajmi).
- `scripts/saas/server.sh` — serverni tekshirish va o‘rnatish.
- `scripts/saas/backup-all.sh` — panel va barcha firmalarning zaxirasi.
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

Yangi firma **O‘zbekiston** firmasi sifatida ochiladi: valyuta so‘m, hisoblar rejasi — milliy reja (`l10n_uz`),
tillar o‘zbek va rus. Buning uchun `create` avval bo‘sh bazaga mamlakatni yozadi (`scripts/saas/country.py`),
keyin modullarni o‘rnatadi. Boshqa mamlakat: `BILLO_COUNTRY=KZ scripts/saas/tenant.sh create …`.
(2026-12-27 gacha `create` bilan ochilgan firmalar USD va umumiy hisoblar rejasi bilan yaratilgan — ular faqat
lokal sinovda bo‘lgan; bunday bazani tuzatish emas, qayta ochish kerak.)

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
Haqiqiy subdomenlar uchun domen, `*.domen` DNS yozuvi, TLS sertifikat va nginx kerak (7-bo‘lim).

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

- Odoo jurnalining har bir satrida baza nomi bor. Bitta mijozni kuzatish uchun: `docker compose logs odoo | grep tenant_<kod>`.
- Umumiy holat: `scripts/saas/server.sh status`.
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

## 7. Serverga o‘rnatish (VPS, Cloudflare)

> Coolify ishlatilsa — `docs/coolify.md` (image, compose, CI/CD). Quyidagi yo‘l Coolify’siz, nginx + systemd bilan.

Server: Ubuntu, Docker va nginx. Serverda boshqa saytlar bo‘lishi mumkin: Billo ularning fayllariga tegmaydi,
`default_server` qo‘shmaydi, Odoo faqat `127.0.0.1` da tinglaydi.

**Cloudflare’da (qo‘lda):**
1. DNS: `admin` va `*` uchun server IP manziliga A yozuvi (Proxied). `billo.uz` va `www` landing uchun o‘zgarmaydi.
2. SSL/TLS → rejim **Full (strict)**.
3. SSL/TLS → Origin Server → sertifikat yaratish (`billo.uz`, `*.billo.uz`). Sertifikat va kalitni serverga
   saqlang (masalan `/etc/ssl/billo/origin.pem`, `/etc/ssl/billo/origin.key`, kalit 600). Kalit chatga, Git’ga
   yoki jurnalga tushmasin.

**Serverda:**

```bash
git clone https://github.com/Mirik-0722/billo.git /opt/billo && cd /opt/billo
scripts/saas/server.sh check                         # faqat o‘qiydi: RAM, disk, portlar, mavjud saytlar, DNS
scripts/saas/server.sh app operator@billo.uz         # .env, odoo.conf, konteynerlar, panel bazasi
scripts/saas/server.sh nginx /etc/ssl/billo/origin.pem /etc/ssl/billo/origin.key
scripts/saas/server.sh services                      # worker + tungi zaxira (03:30)
scripts/saas/server.sh status
```

- 8069 yoki 8072 port band bo‘lsa: `ODOO_PORT=… ODOO_GEVENT_PORT=… scripts/saas/server.sh app …`.
- `nginx` qadami avval `nginx -t` qiladi; xato bo‘lsa Billo sayti yoqilmaydi va nginx qayta yuklanmaydi.
- Operator paroli: `secrets/platform.env`. Panelni faqat o‘z manzillaringizga ochish:
  `/etc/nginx/snippets/billo-admin-allow.conf`.
- Odoo versiyasi `.env` da qotirilgan (`ODOO_IMAGE`): sinovdan o‘tgan yig‘ma.
- Rejalashtirilgan ishlar serverdagi **har bir** bazada ishlaydi (`db_name` bo‘sh). `restore` dan keyin
  saqlangan eski nusxa (`tenant_<kod>_pre_…`) ulanishga yopiladi: kirib bo‘lmaydi, ishlari ham yurmaydi.

**Zaxira.** `backup-all.sh` har tunda panel va har bir firmani `backups/` ga yozadi. Eski zaxiralar o‘zi
o‘chirilmaydi; o‘chirish kerak bo‘lsa `BILLO_BACKUP_KEEP_DAYS=14` (firmaning eng oxirgi zaxirasi doim qoladi).
`backups/` ni boshqa mashinaga ham nusxalang.

**Yangilash.** `git pull` → `scripts/saas/platform.sh update` → `docker compose restart odoo` → panelda
“Hammasini yangilash” (har bir firma oldin zaxiralanadi).

**Mavjud bazani boshqa serverdan ko‘chirish** (masalan, do‘kon kompyuteridagi baza):

```bash
# manba kompyuterda (sotuv to‘xtatilgan holda): pg_dump -Fc va filestore arxivi
# serverda:
scripts/saas/tenant.sh import-file babyshop mirik0722.dump mirik0722-filestore.tgz --live
```

Keyin panelda **Sinxronlash**. `--live` bo‘lmasa nusxa tashqariga hech narsa yubormaydi. Ko‘chirilgach, eski
serverda sotuv davom etmasligi kerak: ikki joyda yuritilgan ma’lumot birlashtirilmaydi.

## 8. Yuklama sinovi (20 firma, 100 kassa)

`scripts/saas/stress.py` — har bir firmada mahsulot va kassalarni tayyorlaydi, so‘ng barcha kassalar bir vaqtda
kiradi, kassa ma’lumotini yuklaydi va sotadi (`pos.order.sync_from_ui`); har firmada bitta rahbar bosh sahifani
ochiq tutadi. Faqat **bir martalik** stendda ishlatiladi (o‘z PostgreSQL’i bilan): mijozlar bor serverda emas.

```bash
scripts/saas/stress.py --secrets <stend>/secrets/tenants --firms 20 --desks 5 \
    --phases 180:20,180:5 --containers <odoo>,<postgres>
```

Natija (2026-12-24, MacBook, Docker: 12 CPU / 7,6 GB; 20 firma × 5 kassa; har bosqich 3 daqiqa):

| Ko‘rsatkich | 2 jarayon, PostgreSQL 100 ulanish | 6 jarayon, 400 ulanish |
|---|---|---|
| 100 kassa bir soniyada kirishi (o‘rtacha / eng sekin) | 10,1 s / 32,3 s | 3,4 s / 7,4 s |
| Kassa ma’lumotini yuklash, p95 | 3,1 s | 2,9 s |
| Sotuv, har kassa 20 s da bitta (4,8 / s): p95 | 0,25 s | 0,16 s |
| Sotuv, har kassa 5 s da bitta (17–19 / s): p95 / p99 | 1,53 s / 2,30 s | 0,16 s / 1,15 s |
| Xato | 6201 dan 1 | 6490 dan 0 |
| PostgreSQL ulanishlari (eng ko‘pi) | 82 | 124 |
| Xotira: Odoo / PostgreSQL | 0,9 GB / 1,0 GB | 2,0 GB / 1,7 GB |

Ikkala holatda ham har bir sotuv o‘z firmasida aniq bir marta saqlandi, boshqa firmaga tushmadi.

Xulosa va sozlamalar:
- PostgreSQL’ning standart 100 ulanishi yetmaydi: `max_connections=400`, Odoo’da `db_maxconn = 32`.
- Jarayonlar soni (`workers`) protsessor yadrolariga qarab: 4 — standart, 6 — yuqori yuklama uchun.
- Bir firmadagi kassalar bir xil mahsulotni bir vaqtda sotganda qoldiq satri uchun to‘qnashuv bo‘ladi; Odoo
  bunday sotuvni o‘zi qayta bajaradi (3342 sotuvdan 106 marta), shu sabab p99 bir soniyadan oshadi.
- Sinov brauzersiz, server chaqiruvlari darajasida: websocket va PIN bilan kirish o‘lchanmagan; har kassa
  firma administratori nomidan ishlagan. Haqiqiy server (VPS) boshqa natija beradi: u yerda qayta o‘lchang.

