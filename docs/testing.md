# Sprint 1 — testlar va natijalar

Barcha testlar **faqat** neytrallangan `billo_test` (va bo‘sh `billo_fresh`) bazalarida ishga tushirildi.
`mirik0722` ga tegilmadi.

| Maydon | Qiymat |
|---|---|
| Sana | 2026-12-21 |
| Odoo | 19.0-20261215 Community |
| Kod versiyasi | `billo_core` 19.0.1.1.0, qolgan Billo modullari 19.0.1.0.0 (Git’da hali commit yo‘q) |
| Bazalar | `billo_test` (mijoz bazasi nusxasi), `billo_fresh` (bo‘sh) |

## Natijalar

| Test | Tavsif | Qanday tekshirildi | Natija |
|---|---|---|---|
| T01 | Modullar o‘rnatiladi, qayta yangilanadi, menyu/kompaniya/ombor/kassa takrorlanmaydi | `billo_fresh` ga noldan o‘rnatish + `-u`; `billo_test` da ko‘p marta `-u`; Billo ildiz menyusi 1 ta, ichki menyular 4 ta | ✅ ogohlantirish/xatosiz |
| T02 | Har bir rol faqat o‘z bo‘limlarini ko‘radi | `acceptance_rpc.py` (T02 bo‘limi) + `ui_smoke.mjs` (kassir menyusi, panel URL → "Ruxsat yo‘q") | ✅ |
| T03 | Begona `company_id`/`warehouse_id`/`config_id` RPC orqali rad etiladi | `acceptance_rpc.py` (T03): AccessError, 0 qator | ✅ |
| T04 | Bir xil shtrix-kod parallel yuborilsa bitta mahsulot | 6 parallel so‘rov (har xil kalit) → 1 mahsulot, 5 ValidationError; 4 parallel so‘rov (bir kalit) → 1 mahsulot; UI’da "Saqlash" ikki marta bosildi → 1 mahsulot, 1 kirim; oldidagi nollar saqlanadi | ✅ |
| T05 | 100 dona kirim, qayta o‘qishda qoldiq to‘g‘ri | kirim tasdiqlanadi, takroriy so‘rov o‘sha hujjatni qaytaradi, qoldiq 100, boshqa omborda 0; tarixli mahsulotga boshlang‘ich qoldiq rad etiladi | ✅ |
| Panel | Formulalar, Toshkent chegarasi, draft/cancel, qaytarish bir marta | Python testlari (`test_dashboard.py`) | ✅ |
| UI | 1366×768, 1440×900, 390 px; konsol xatolari; UZ↔RU | `ui_smoke.mjs`: 69 tekshiruv | ✅ |

Raqamlarda:

- Python testlari (`--test-tags`): **36 test, 0 failed, 0 error**.
- RPC qabul testlari (`scripts/acceptance_rpc.py`): **26 tekshiruv, 0 xato**.
- Brauzer testlari (`scripts/ui_smoke.mjs`): **69 tekshiruv, 0 xato**, skrinshotlar 17 ta.

## Ishga tushirish

```bash
# 1) Python testlari (Odoo serveri shu bazada ishlamayotgan bo‘lishi kerak)
docker stop billo-test-odoo
docker compose run --rm --no-deps odoo odoo -d billo_test \
  -u billo_core,billo_web,billo_branch,billo_product,billo_inventory,billo_dashboard \
  --test-tags /billo_core,/billo_web,/billo_branch,/billo_product,/billo_inventory,/billo_dashboard \
  --stop-after-init --no-http
docker start billo-test-odoo

# 2) Sinov foydalanuvchilari (faqat neytrallangan baza; parollar .env.test-users ga yoziladi)
bash scripts/seed-test-users.sh billo_test

# 3) RPC qabul testlari (sinov serveri 127.0.0.1:8071 da)
python3 scripts/acceptance_rpc.py

# 4) Brauzer testlari (Google Chrome + Node 22)
node scripts/ui_smoke.mjs --out /tmp/billo-ui
```

Testlar `T04`, `T05`, `UI smoke` nomli mahsulotlar va kirim hujjatlarini `billo_test` bazasida qoldiradi —
bu sinov bazasi uchun normal.

## Test paytida topilib tuzatilgan xatolar

- Billo roli yo‘q foydalanuvchiga ichki menyular qaytarilardi → ildiz menyu ko‘rinishi tekshiriladi.
- Arxivdan tiklashda variant faollashmasdi → variantlar ham yoziladi.
- Parallel yaratishda PostgreSQL "bad query" log’lari → `INSERT … ON CONFLICT` va advisory lock.
- Mahsulotlar va panel sahifalari brauzerda ochilmasdi (`String()` OWL shablonida yo‘q) → komponent metodi.
- Telefonda header elementlari ekrandan chiqib ketardi, kartalar 1 ustunga tushmasdi → CSS tuzatildi.
- Panel "Cheklar" yorlig‘i ombordagi "Kirimlar" tarjimasini olardi → alohida matn.

## Qolgan bo‘shliqlar

- OWL komponentlari uchun alohida JS unit (hoot) testlari yozilmagan; UI qamrovi `ui_smoke.mjs` orqali.
- Haqiqiy POS savdosi brauzer orqali sinalmadi (bazada kassa yo‘q); panel formulalari Python testida
  `TestPoSCommon` bilan sinalgan.
- Planshet o‘lchami (768–1024 px) alohida skrinshot qilinmagan.

---

# B06–B13 — T06–T20 sinovlari (2026-12-21)

Hammasi neytrallangan `billo_test` bazasida yoki undan olingan nusxalarda bajarildi:
`billo_load` (T17), `billo_restore` (T18), `tenant_qa1`/`tenant_qa2` (T19). `mirik0722` ga tegilmadi.
Kod hali Git’ga commit qilinmagan.

| Maydon | Qiymat |
|---|---|
| Sana | 2026-12-21 |
| Odoo | 19.0 Community (Docker `odoo:19.0`) |
| Python testlari | 18 ta Billo moduli, **139 test, 0 failed, 0 error** |
| Brauzer testlari | `scripts/ui_smoke.mjs`: **264 tekshiruv, 0 xato** |
| Mas’ul | Claude (avtomatik), natijani rahbar tasdiqlaydi |

| ID | Sinov | Qanday tekshirildi | Natija |
|---|---|---|---|
| T06 | 3 dona sotish, 1 dona qaytarish | `billo_pos/tests/test_stock_flow.py::test_t06_sale_and_return`: 100 → 97 → 98, qaytarish asl savdoga bog‘langan, sotilganidan ko‘p qaytarish serverda rad etiladi | ✅ |
| T07 | A dan B ga qisman jo‘natish | `billo_inventory/tests/test_lots_transfers.py`: bitta STIR ichida 10 jo‘natildi → 7 + 1 qabul → 2 yetishmovchilik tranzitda ko‘rinadi; boshqa STIRga faqat buxgalter tasdig‘idan keyin, partiyalar FEFO bo‘yicha ko‘chadi; qoldiq yetmasa jo‘natilmaydi | ✅ |
| T08 | Shu telefonni boshqa filialda izlash | `billo_crm` (telefon formati, kassada topish), `billo_loyalty::test_one_balance_for_the_network` | ✅ |
| T09 | Ikki kassada parallel bonus yechish | `billo_loyalty::test_two_desks_cannot_spend_the_same_points` + `scripts/loyalty_concurrency.mjs` | ✅ |
| T10 | Terminal javobi yo‘qolishi | `billo_terminal::test_lost_answer_blocks_new_charge`, `test_lost_answer_declined_by_status` (DEMO adapter) | ✅ (real bank protokoli kutilmoqda) |
| T11 | Fiskal so‘rov takrorlanishi | `billo_fiscal::test_sale_is_registered_once`, `test_lost_answer_asks_status_first` (DEMO) | ✅ (provayder kutilmoqda) |
| T12 | Chekni 58/80 mm da qayta chiqarish | 58/80 mm shablon va namuna — smoke; qayta chiqarish yangi savdo yoki fiskal hujjat yaratmaydi (bitta operatsiya ID). Fiskal QR faqat tasdiqlangan provayderdan keyin | ⏳ fizik printer va provayder bilan |
| T13 | Telegram uzilishi, boshqa filial savdosi | `billo_telegram::test_branch_message_goes_to_its_chat`, `test_telegram_down_keeps_the_sale` | ✅ |
| T14 | Smena yopish va solishtirish | `billo_terminal::test_shift_reconcile`, `billo_fiscal::test_shift_checks`, smoke: smena oynasida tekshiruv bloki | ✅ |
| T15 | 1C eksportini qayta import qilish | `billo_1c::test_package_once_then_new_version`: o‘zgarishsiz qayta tayyorlash o‘sha paketni beradi, satr ID lari barqaror | ✅ (1C konfiguratsiyasi kutilmoqda) |
| T16 | Tilni almashtirish, kichik ekran | smoke: UZ↔RU, 390 px, 1366, 1440 | ✅ |
| T17 | 25 parallel kassa va rahbar paneli | `scripts/load_t17.py` (`billo_load` nusxasi, 4 worker): 25 kassa, 501 buyurtma (qayta yuborilgan va bir vaqtda yuborilgan dublikatlar bilan) | ✅ quyida |
| T18 | Database va filestore tiklash | `scripts/restore_t18.py`: rasmli mahsulot va kirim → `pg_dump` + filestore → yangi `billo_restore` bazasi → alohida serverda kirish, mahsulot, rasm (bir xil SHA-256), hujjat, qoldiq | ✅ zaxira 5 s / 42 MB, tiklash 11 s |
| T19 | Ikkinchi SaaS bazasi | `scripts/saas/acceptance.py`: 17/17 (host → baza, sessiya, ma’lumot, blok, tiklash) — `docs/saas.md` | ✅ |
| T20 | Muddati o‘tgan partiyani sotish | `billo_pos/tests/test_stock_flow.py::test_t20_expired_lot_is_not_sold`: kassa muddati o‘tgan partiyani taklif qilmaydi, FEFO tartibi, kassada partiya “o‘ylab topib” bo‘lmaydi; offline sotilgan bo‘lsa buyurtma saqlanadi va belgilanadi | ✅ |

## T17 natijasi (lokal MacBook, Docker, 4 worker)

| Ko‘rsatkich | Qiymat |
|---|---|
| Kassalar / buyurtmalar | 25 / 501 (har kassa 20 ta + qayta yuborilgan + bir vaqtda yuborilgan dublikat) |
| Dublikat / yo‘qolgan | 0 / 0; summa va ombor harakati aynan bir marta |
| Buyurtma sinxronlash | p50 856 ms, p95 2,2 s, p99 3,4 s, maks. 24 s (bitta, ishga tushishdagi kesh) |
| Rahbar paneli (yuklama paytida) | p50 147 ms, p95 1,3 s, p99 2,5 s |
| Xatolar | 0 / 525 (0 %) |
| Ruxsat sizishi | boshqa STIR kassiri 0 ta buyurtma ko‘radi; begona `company_id` → AccessError |

Chegaralar (p95, xato ulushi) pilotdan oldin real VPS da kelishiladi. Lokal natija faqat yo‘nalish beradi.

## Ishga tushirish (qo‘shimcha)

```bash
python3 scripts/load_t17.py --url http://127.0.0.1:8073 --db billo_load   # test bazasi nusxasida, alohida serverda
python3 scripts/restore_t18.py                                            # billo_test → billo_restore
python3 scripts/saas/acceptance.py --url http://127.0.0.1:8072 --domain billo.test
```
