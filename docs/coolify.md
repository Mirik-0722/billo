# Billo SaaS — Coolify orqali deploy va CI/CD

Bu hujjat Billo SaaS serverini (har bir firma — alohida baza, `docs/saas.md`) Coolify bilan ishga tushirish
tartibi. `docs/saas.md` ning 7-bo‘limidagi “VPS + nginx + systemd” yo‘li ham o‘z kuchida: ikkalasidan bittasi tanlanadi.

> **Holati (2026-12-27).** Fayllar Coolify hujjatlari asosida yozildi va **lokal Docker’da** to‘liq sinaldi
> (2-bo‘lim). Haqiqiy Coolify serverida hali ishga tushirilmagan: birinchi deployda 5-bo‘limdagi tekshiruvlarni
> bajaring. Proksi (Traefik) qoidalari faqat haqiqiy Coolify’da tekshiriladi.

## 1. Nima qayerda

| Narsa | VPS yo‘li (`docs/saas.md`, 7) | Coolify yo‘li |
|---|---|---|
| Kod | serverdagi `git clone`, `addons` papkasi konteynerga ulanadi | **image ichida** (`Dockerfile`): har bir deploy yangi image |
| Proksi, TLS | nginx | Coolify proksisi (Traefik), qoidalar compose faylidagi `labels` da |
| Worker (panel navbati) | systemd xizmati, hostda | `worker` konteyneri |
| Tungi zaxira | systemd timer | `backup` konteyneri |
| Yangilash | `git pull`, `platform.sh update`, panelda “Hammasini yangilash” | deploydan keyin `worker` o‘zi bajaradi |
| Parollar | `scripts/setup.sh` → `.env` | Coolify yaratadi (`SERVICE_PASSWORD_…`), Git’da yo‘q |

Fayllar:

- `Dockerfile` — Odoo (qotirilgan yig‘ma) + Billo modullari + SaaS skriptlari. Faqat kod: baza, fayllar, sirlar
  va zaxiralar volume’larda.
- `deploy/coolify/docker-compose.yml` — to‘rt xizmat: `postgres`, `odoo`, `worker`, `backup`.
- `deploy/coolify/postgres.Dockerfile` — PostgreSQL 16 + `odoo` rolini yaratuvchi skript.
- `deploy/coolify/bin/entrypoint.sh` — har ishga tushishda `odoo.conf` ni muhit o‘zgaruvchilaridan yozadi
  (`dbfilter`, `list_db = False`, `proxy_mode`, `workers`). Baza paroli faylga yozilmaydi.
- `deploy/coolify/bin/worker.sh` — panelni yaratadi, deploydan keyin bazalarni yangilaydi, navbat ishchisini yuritadi.
- `deploy/coolify/bin/backup-loop.sh` — har tunda `scripts/saas/backup-all.sh`.
- `deploy/coolify/bin/ci-test.sh` — toza bazada barcha modullar va testlar (CI shu skriptni yuritadi).
- `.github/workflows/ci.yml` — testlar, keyin Coolify’ga “deploy qil” so‘rovi.
- `scripts/saas/tenant.sh`, `platform.sh`, `backup-all.sh` — endi ikki rejimda ishlaydi: hostda `docker compose`
  orqali (avvalgidek) va `BILLO_RUNTIME=container` bilan image ichida to‘g‘ridan-to‘g‘ri (Coolify).

## 2. Lokal sinovda tekshirilgani

Alohida loyiha (`billo-cfy`, o‘z volume’lari, 8073-port) sifatida, asosiy va test serverlarga tegmasdan:

- image yig‘ildi; `odoo.conf` 600 huquq bilan yozildi; `pg_dump` 16 (server bilan bir xil);
- birinchi ishga tushishda `worker` panel bazasini yaratdi, operator paroli va worker tokeni
  `/var/lib/billo/secrets` ga (600) yozildi, ishchi panelga ulandi;
- `admin.<domen>` → kirish sahifasi; noma’lum subdomen bazani ochmaydi; baza menejeri o‘chiq;
- konteyner ichida: firma yaratish, ro‘yxat, zaxira, bloklash / ochish, bitta modulni yangilash,
  zaxiradan tiklash (eski baza `…_pre_…` nomi bilan saqlanadi), `backup-all.sh`;
- yangi firma so‘m, O‘zbekiston va milliy hisoblar rejasi (`l10n_uz`) bilan ochiladi (`docs/saas.md`, 2);
- qayta deploy: volume’lar saqlandi, o‘zgargan ikki modul aniqlandi, panel va firma (avval zaxira) yangilandi.
- panel orqali firma ochish: navbatdagi ishni `worker` konteyneri bajardi;
- `ci-test.sh`: toza bazada 21 modul, **194 test — 0 xato**.

Sinov stendini qayta ko‘tarish (maxfiy qiymatlar Git’dan tashqaridagi `env` faylida):

```bash
docker compose -p billo-cfy --project-directory . --env-file <papka>/env \
  -f deploy/coolify/docker-compose.yml -f <papka>/override.yml up -d --build
```

`override.yml` da faqat lokal uchun: `odoo` ga `ports: ["127.0.0.1:8073:8069"]`, `ODOO_CRON_THREADS: "0"` va
`worker` ga `BILLO_URL_TEMPLATE: "http://%s.localhost:8073"`.

## 3. Tayyorgarlik (bir marta)

**Cloudflare** (`docs/saas.md`, 7-bo‘limdagi kabi):

1. DNS: `admin` va `*` uchun Coolify serverining IP manziliga A yozuvi (Proxied).
2. SSL/TLS rejimi — **Full (strict)**.
3. SSL/TLS → Origin Server → sertifikat (`billo.uz`, `*.billo.uz`). Sertifikat va kalit chatga, Git’ga,
   jurnalga tushmasin.

**Coolify serverida** — Origin sertifikatni proksiga o‘rnatish:

1. Fayllarni `/data/coolify/proxy/certs/` ga qo‘ying (`billo-origin.pem`, `billo-origin.key`; papka 700, kalit 600).
2. Servers → server → Proxy → **Dynamic Configurations** → yangi fayl:

   ```yaml
   tls:
     certificates:
       - certFile: /traefik/certs/billo-origin.pem
         keyFile: /traefik/certs/billo-origin.key
   ```

Boshqa yo‘l (Cloudflare proksisiz): Traefik’da DNS-challenge bilan Let’s Encrypt wildcard sertifikati
(Coolify hujjati: “Wildcard certificates”); unda `billo-web`, `billo-ws`, `billo-closed` routerlariga
`tls.certresolver=letsencrypt` qo‘shiladi.

## 4. Coolify’da ilova

1. **New Resource** → GitHub repozitoriy (GitHub App), branch **`main`**.
2. Build pack: **Docker Compose**. Base Directory: `/`. Docker Compose Location: `/deploy/coolify/docker-compose.yml`.
3. **Environment Variables**:

   | O‘zgaruvchi | Qiymat |
   |---|---|
   | `BILLO_DOMAIN` | `billo.uz` (majburiy) |
   | `BILLO_OPERATOR_EMAIL` | panel operatorining emaili (majburiy, faqat birinchi ishga tushishda ishlatiladi) |
   | `ODOO_WORKERS` | 4 (standart); 6 — yuqori yuklama uchun (`docs/saas.md`, 8) |
   | `BILLO_AUTO_UPDATE` | `all` (standart) / `panel` / `off` — 6-bo‘lim |
   | `BILLO_BACKUP_AT`, `BILLO_BACKUP_KEEP_DAYS` | `03:30`, `14` |
   | `TZ` | `Asia/Tashkent` |

   `SERVICE_PASSWORD_64_PGADMIN`, `…_ODOODB`, `…_ODOOMASTER` ni Coolify o‘zi yaratadi. **Birinchi deploydan
   keyin ularni o‘zgartirmang**: PostgreSQL volume’i shu parollar bilan yaratiladi.
4. Domenlar maydonini bo‘sh qoldiring: `admin.<domen>` va barcha `<kod>.<domen>` bitta `odoo` xizmatiga
   compose faylidagi Traefik `labels` orqali boradi. Buning uchun ilovada **label’larni qo‘lda boshqarish**
   yoqilgan bo‘lishi kerak (Coolify: “Managed manually (edit labels yourself)”), aks holda Coolify ularni
   o‘z label’lari bilan almashtiradi.
5. **Deploy.** Birinchi ishga tushish: `postgres` → `worker` panel bazasini yaratadi (1–3 daqiqa) → `odoo`.
6. Operator paroli: Coolify → Terminal → `worker` konteyneri → `cat /var/lib/billo/secrets/platform.env`.
   Birinchi kirishdan keyin parolni almashtiring.

Hech bir xizmat port ochmaydi (`ports:` yo‘q): tashqaridan faqat proksi orqali kiriladi.

## 5. Birinchi deploydan keyin tekshirish

```bash
curl -s -o /dev/null -w '%{http_code}\n' https://admin.billo.uz/web/login            # 200
curl -s -o /dev/null -w '%{http_code}\n' https://admin.billo.uz/web/database/manager # 403
curl -s -o /dev/null -w '%{http_code}\n' https://yoqfirma.billo.uz/web/login         # 200 emas (baza ochilmaydi)
curl -s -o /dev/null -w '%{http_code}\n' -X POST https://admin.billo.uz/billo/platform/worker/claim  # 403
```

- Panelda sinov firmasi yarating (masalan `qa1`), kiring, kassada jonli yangilanish ishlashini ko‘ring
  (`/websocket` — brauzer konsolida xato bo‘lmasligi kerak).
- `worker` jurnalida: `connected to the panel`.
- Agar sahifalar ochilmasa: proksi ilova tarmog‘iga ulanmagan bo‘lishi mumkin. Vaqtincha `odoo` xizmatiga
  Domains maydonida `https://admin.billo.uz:8069` kiriting (Coolify tarmoq va o‘z label’larini qo‘shadi),
  keyin label’larni solishtiring.
- Cloudflare ortida mijozning haqiqiy IP manzili jurnalda ko‘rinishi uchun Traefik’da Cloudflare manzillari
  ishonchli deb belgilanishi kerak (`forwardedHeaders.trustedIPs`) — server darajasidagi sozlama.
- Panelni (`admin.<domen>`) faqat o‘z manzillaringizga ochish tavsiya etiladi (Cloudflare Access / WAF qoidasi).

## 6. CI/CD — push’dan deploygacha

```
git push main → GitHub Actions: testlar → Coolify deploy → worker: bazalarni yangilash
```

1. **Testlar** (`.github/workflows/ci.yml`, har bir push va pull request): Coolify yig‘adigan image’ning o‘zi
   yig‘iladi, yangi firma ochilgandagi kabi baza yaratiladi (`deploy/coolify/bin/ci-test.sh`), barcha Billo
   modullari o‘rnatiladi va testlari yuritiladi. Bitta test yiqilsa yoki jurnalda xato bo‘lsa — deploy yo‘q.
2. **Deploy** — faqat `main` ga push va faqat testlar o‘tgach. GitHub → Settings → Secrets and variables →
   Actions:
   - `COOLIFY_WEBHOOK` — ilovaning deploy webhook manzili (Coolify → ilova → Webhooks);
   - `COOLIFY_TOKEN` — deploy huquqiga ega Coolify API tokeni.

   Shu yo‘lni ishlatsangiz, Coolify’da **Auto deploy → “Manual deployments only”** qiling: aks holda Coolify
   testlarni kutmasdan har push’da o‘zi deploy qiladi. Sirlar kiritilmagan bo‘lsa, Actions hech narsa deploy
   qilmaydi (testlar baribir ishlaydi).
3. **Deploy paytida.** Coolify yangi image yig‘adi va `docker compose up` qiladi. Compose ilovalarida
   “rolling update” yo‘q: konteynerlar almashayotganda sayt **qisqa vaqt** (odatda bir daqiqagacha) ochilmaydi.
   Kassalar bu vaqtda offline rejimda sotishda davom etadi va aloqa qaytganda savdolarni yuboradi.
4. **Bazalarni yangilash.** `worker` ishga tushganda image’dagi modullarning nazorat yig‘indisini
   (`/opt/billo/modules.sha256`) oxirgi qo‘llanganiga (`/var/lib/billo/state/applied.sha256`) solishtiradi va
   faqat **o‘zgargan modullarni** yangilaydi: avval panel, keyin har bir firma — **har biri oldin zaxiralanadi**.
   Bitta firmada xato bo‘lsa qolganlari davom etadi; xato bo‘lgan yangilash keyingi ishga tushishda qayta uriniladi
   (jurnal: `backups/tenants/<kod>/update-<vaqt>.log`).

   | `BILLO_AUTO_UPDATE` | Nima yangilanadi |
   |---|---|
   | `all` (standart) | panel va barcha firmalar |
   | `panel` | faqat panel; firmalar panelda “Hammasini yangilash” bilan |
   | `off` | hech narsa; hammasi qo‘lda |

   Model maydoni qo‘shilgan deployda firma o‘z navbati kelguncha yangi maydonli sahifalarda xato ko‘rishi mumkin
   (bir firma — bir necha soniya). Katta o‘zgarishlarni tunda deploy qiling.

## 7. Zaxira va tiklash

- `backup` xizmati har tunda panel va har bir firmani `billo_backups` volume’iga yozadi
  (`/var/lib/billo/backups`). `BILLO_BACKUP_KEEP_DAYS` dan eski tungi zaxiralar o‘chiriladi, firmaning eng
  oxirgi zaxirasi doim qoladi.
- Volume bazalar bilan **bir diskda**: uni boshqa mashinaga ham nusxalang (masalan, serverda `rsync` yoki
  S3’ga yuklash). Coolify’ning o‘z “Backups” bo‘limi bu volume’ni olmaydi.
- Qo‘lda (Coolify → Terminal → `worker`):

  ```bash
  /opt/billo/scripts/saas/tenant.sh list
  /opt/billo/scripts/saas/tenant.sh backup  babyshop
  /opt/billo/scripts/saas/tenant.sh restore babyshop backups/tenants/babyshop/<vaqt> --yes
  ```

  Tiklashda joriy baza o‘chirilmaydi: `tenant_<kod>_pre_<vaqt>` nomi bilan qoladi.

## 8. Mavjud do‘kon bazasini ko‘chirish

Do‘kon kompyuteridagi baza (masalan `mirik0722`) firmaga aylanadi (`docs/saas.md`, 7): manbada sotuv
to‘xtatilgan holda `pg_dump -Fc` va filestore arxivi olinadi, fayllar `worker` konteyneriga ko‘chiriladi
(serverda `docker cp`), so‘ng:

```bash
/opt/billo/scripts/saas/tenant.sh import-file babyshop /var/lib/billo/backups/import/mirik0722.dump \
    /var/lib/billo/backups/import/mirik0722-filestore.tgz --live
```

Keyin panelda **Sinxronlash**. Ko‘chirilgach eski kompyuterda sotuv davom etmasligi kerak.

## 9. Bilish kerak

- `SERVICE_PASSWORD_…` qiymatlari va `billo_secrets` volume’i yo‘qolsa: worker tokeni yangidan yoziladi
  (`worker` o‘zi bajaradi), operator paroli esa panelda almashtiriladi. PostgreSQL parolini yo‘qotmang.
- Image hajmi ≈ 3,3 GB (Odoo’ning o‘zi); birinchi yig‘ish bir necha daqiqa, keyingilari kesh bilan tez.
- Odoo yig‘masi `Dockerfile` da digest bilan qotirilgan. Yangi yig‘maga o‘tish: digestni almashtirish →
  CI testlari → deploy.
- `billo.uz` landing sahifasi bu stekka kirmaydi (alohida joylashtiriladi).
- Fiskal qurilma, bank terminali, Click/Payme — har bir firma sozlamasida; deployga bog‘liq emas.
