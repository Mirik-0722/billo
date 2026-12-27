# Billo — production va ishga tushirish (task-2.md, 8-bo‘lim)

Holat 2026-12-21: kod va sinovlar **faqat test serverida** (8071, `billo_test`) tayyor.
Asosiy server (8070, `mirik0722`) rahbarning alohida ruxsati va zaxiradan keyin yangilanadi (6-bo‘lim).

SaaS serverini Coolify orqali chiqarish va CI/CD (GitHub Actions → Coolify): `docs/coolify.md`.

## 1. Tayyor narsalar va qaror kutayotganlar

| Talab | Holat | Fayl / qaror |
|---|---|---|
| Lokal, staging, production uchun alohida baza, filestore, kalitlar | ✅ sxema tayyor: har mijozga alohida baza (`tenant_<kod>`), alohida filestore, `secrets/tenants/<kod>.env` | `docs/saas.md`, `scripts/saas/tenant.sh` |
| Nginx orqali HTTPS, proxy, real vaqt ulanishi; PostgreSQL ommaga yopiq | ✅ namuna tayyor: `proxy_mode`, `/websocket`, baza menejeri yopiq; compose’da Postgres portsiz, Odoo faqat `127.0.0.1` da | `deploy/saas/nginx/`, `scripts/saas/server.sh`, `config/odoo.saas.conf.example` · ⏳ VPS va domen |
| Worker va DB ulanishlari | ⏳ T17 lokal natijasi bor (4 worker, 25 kassa, xato 0 %). VPS da qayta o‘lchanadi | `docs/testing.md` (T17) |
| Monitoring | ✅ ro‘yxat tayyor: xatolar, javob vaqti, disk, zaxira yoshi, cron, navbatlar, noma’lum to‘lov va fiskal holatlar | 3-bo‘lim · ⏳ vosita tanlanadi |
| Kunlik va reliz oldidan zaxira, boshqa joyda nusxa, tiklash sinovi | ✅ skriptlar bor, T18 o‘tdi (zaxira 5 s, tiklash 11 s, 42 MB) | `tenant.sh backup/restore`, `scripts/restore_t18.py` · ⏳ RPO/RTO va ikkinchi saqlash joyi |
| Reliz tartibi va orqaga qaytish | ✅ 2-bo‘lim | — |
| Pilot: bitta filialning bitta kassasi | ⏳ 4-bo‘lim, filial va sana rahbar bilan | — |
| Kassir yo‘riqnomasi, uzilishda harakat, mas’ul kontakt | ✅ 5-bo‘lim (qisqa yo‘riqnoma) · ⏳ kontakt | — |

## 2. Reliz tartibi

1. Relizdan oldin quyidagilar yoziladi:
   - Git commit (tag `billo-YYYY.MM.DD`);
   - yangilanadigan modullar ro‘yxati;
   - migratsiya bormi yoki yo‘qmi (`version` manifestda oshgan modullar).
2. Sinov: `billo_test` da to‘liq Python testlari va `ui_smoke.mjs`, 0 xato bilan.
3. Production zaxirasi (baza va filestore), keyin SHA-256 tekshiruvi:
   ```bash
   scripts/saas/tenant.sh backup <kod>     # SaaS
   # yoki joriy asosiy server uchun: pg_dump -Fc mirik0722 + filestore/mirik0722 (6-bo‘lim)
   ```
4. Kam savdo vaqtida Odoo to‘xtatiladi va `-u <modullar> --stop-after-init` bajariladi. Keyin Odoo ishga tushiriladi.
5. Tekshiruv: kirish (rahbar parol bilan, kassir PIN bilan), kassa ochiladi, bitta sinov savdosi qilinadi (filial mas’uli bilan), panel ochiladi.
6. **Orqaga qaytish:** kod oldingi commit’ga qaytariladi va zaxiradan tiklanadi.
   - Tiklashdan oldin zaxiradan keyin bo‘lgan yangi savdolar, bank va fiskal holatlar alohida yozib olinadi va solishtiriladi.
   - Ular yo‘qolmasligi kerak: kassalar offline navbatini qayta yuboradi, terminal va fiskal operatsiya ID lari takrorni oldini oladi.

## 3. Monitoring ro‘yxati

| Nima | Chegara (taklif) | Qayerdan |
|---|---|---|
| Odoo xatolari | har bir `ERROR` / `CRITICAL` | jurnal (`logfile`) |
| Javob vaqti | `/web/login` > 2 s 5 daqiqa davomida | tashqi tekshiruv |
| Disk | 80 % | server |
| Zaxira yoshi | 26 soatdan katta | `backups/` |
| Cron | fiskal, Telegram, terminal tekshiruvi 15 daqiqadan ko‘p ishlamasa | `ir_cron.lastcall` |
| Fiskal navbat | `failed` > 0 yoki `queued` 30 daqiqadan eski | `billo_fiscal_document` |
| Terminal | `unknown` yoki `needs_review` > 0 | `billo_terminal_payment` |
| Click / Payme | `unknown` yoki `needs_review` > 0 | `billo_pay_payment` |
| Telegram | `failed` > 0 | `billo_telegram_message` |
| Muddati o‘tgan partiya sotildi | har bir belgi | `pos_order.billo_expired_lots` |
| Ko‘chirish yetishmovchiligi | har biri | `billo_transfer.has_shortage` |

## 4. Pilot

1. Bitta filialning bitta kassasida: real skaner, printer, terminal (bank tasdiqlagan), fiskal provayder (tasdiqlangan).
2. Har smena yakunida quyidagilar solishtiriladi:
   - savdo (panel);
   - bank (terminal hisoboti);
   - fiskal (provayder kabineti);
   - ombor (qoldiq);
   - bonus (Sodiqlik dasturi).
3. Pilot tasdiqlansa, avval shu filialning qolgan kassalariga, keyin boshqa filiallarga bosqichma-bosqich yoyiladi.

**Ishga tushirishni to‘xtatadigan holatlar:**
- boshqa STIR ma’lumoti ochilishi;
- takroriy pul yechish;
- tasdiqsiz fiskal holatni muvaffaqiyatli ko‘rsatish;
- izohlanmagan hisob tafovuti;
- tiklab bo‘lmaydigan zaxira.

## 5. Kassir uchun qisqa yo‘riqnoma

1. **Kirish.** Kassa kompyuterida 6 xonali PIN kiriting.
   - “Kompyuter ro‘yxatdan o‘tmagan” chiqsa, rahbarni chaqiring. U “Kassalar” sahifasida “Shu kompyuterni ulash”ni bosadi.
2. **Kun.** Ertalab “Kunni ochish”da kassadagi naqd pulni kiriting. Sarlavhadagi “Kun · 09:12” tugmasi kun ochilgandan beri shu kassadagi barcha sotuv va qaytarishlarni, to‘lov turlari bo‘yicha jamini ko‘rsatadi. Ish tugagach shu oynadan “Kunni yopish”ni bosing, naqd pulni sanang va farqni izoh bilan yozing. Yopilgach kassa qulflanadi, ertasi kun yana “Kunni ochish” bilan boshlanadi.
3. **Internet uzilsa.** Oddiy naqd savdo davom etadi va keyin o‘zi yuboriladi. Bonus bilan to‘lash va terminal kutadi.
4. **Terminal javob bermasa.** Qayta pul yechmang. “Holatni tekshirish”ni bosing. Noma’lum bo‘lsa, menejer hal qiladi.
5. **Muddati o‘tgan mahsulot** kassada tanlanmaydi. Uni menejerga bering.
6. **Yordam.** ⏳ mas’ul telefon / Telegram (rahbar belgilaydi).

## Indekslar

Indekslar modul kodida e’lon qilinadi (`index=`, `models.Index`), shuning uchun har bir firma bazasida modul yangilanganda o‘zi yaratiladi. Bazaga qo‘lda `CREATE INDEX` yozilmaydi.

| Jadval | Indeks | Qaysi so‘rov uchun |
|---|---|---|
| `pos_order` | `(id) WHERE billo_loyalty_done IS NOT TRUE` | bonus cron: hali hisoblanmagan to‘langan savdolar |
| `pos_order` | `(company_id) WHERE billo_kitchen_state IN ('new', 'cooking', 'ready')` | oshxona ekrani va tablo: har 4 soniyada faol chiptalar |
| `billo_terminal_payment`, `billo_pay_payment` | `(pos_config_id, create_date)` | kun yopilishidagi solishtirish |
| `billo_terminal_payment`, `billo_pay_payment` | `(company_id) WHERE needs_review IS TRUE` | Integratsiyalar: e’tibor talab qiladigan to‘lovlar |
| `billo_terminal_payment`, `billo_pay_payment` | `(refund_of_id)` | qaytarishda avval qaytarilgan summa |
| `billo_fiscal_document`, `billo_telegram_message` | `(company_id, state)` | filial bo‘yicha holat hisoblagichlari |
| `billo_telegram_message` | `(order_id)` | qoralama savdo o‘chirilganda tashqi kalit tekshiruvi |
| `billo_loyalty_move` | `(create_date) WHERE kind = 'reserve' AND reserve_state = 'active'` | unutilgan bandlovlarni bo‘shatish croni |
| `billo_loyalty_move` | `(company_id, create_date)` | davr bo‘yicha bonus hisoboti |
| `res_partner` | trigram: `name`, `billo_phone` (faqat Billo mijozlari) | mijozni ism yoki telefon qismi bo‘yicha qidirish (`pg_trgm` bo‘lsa) |
| `stock_move` | `(date) WHERE is_inventory IS TRUE` | inventarizatsiya harakatlari ro‘yxati |

Qoida: Odoo mantiqiy shartni `x IS TRUE` deb yozadi, shuning uchun qisman indeks sharti ham `IS TRUE` bilan yoziladi, aks holda PostgreSQL indeksni ishlatmaydi. Yangi indeksni `EXPLAIN` bilan tekshiring.

