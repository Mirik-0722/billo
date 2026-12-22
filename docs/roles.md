# Billo rollari

Rollar `billo_core/security/billo_security.xml` da yaratiladi. Foydalanuvchi formasida
(Settings → Users) "Billo" bo‘limidagi to‘rtta tanlov orqali beriladi:
**Billo: Boshqaruv**, **Billo: Kassa**, **Billo: Ombor**, **Billo: Buxgalteriya**.

Qaysi filial (kompaniya) ko‘rinishi rol bilan emas, foydalanuvchining **ruxsat berilgan kompaniyalari**
(`company_ids`) bilan belgilanadi. Ombor ruxsati Odoo’ning standart record rule’lari orqali tekshiriladi.

## Guruhlar va meros

| Guruh (xmlid) | Kim uchun | O‘z ichiga oladi |
|---|---|---|
| `billo_core.group_billo_user` | Billo interfeysini ochish | `base.group_user`; `product.group_product_variant` (billo_product) |
| `billo_core.group_billo_cost_viewer` | Tannarxni ko‘rish | — |
| `billo_core.group_billo_cashier` | Kassir | Billo user; `point_of_sale.group_pos_user` (billo_dashboard) |
| `billo_core.group_billo_storekeeper` | Omborchi | Billo user; `stock.group_stock_user` (billo_branch) |
| `billo_core.group_billo_accountant` | Buxgalter | Billo user, tannarx; Billo dashboard |
| `billo_core.group_billo_branch_manager` | Filial menejeri | Kassir, omborchi, tannarx; `stock.group_stock_manager`, `product.group_product_manager`, Billo dashboard |
| `billo_core.group_billo_network_head` | Tarmoq rahbari | Filial menejeri |
| `billo_core.group_billo_admin` | Administrator | Tarmoq rahbari, buxgalter, `base.group_system` |
| `billo_dashboard.group_billo_dashboard` | Boshqaruv paneli | — (menejer va buxgalterga meros orqali) |

## Bo‘limlar matritsasi

| Bo‘lim / amal | Kassir | Omborchi | Buxgalter | Filial menejeri | Tarmoq rahbari | Admin |
|---|---|---|---|---|---|---|
| Umumiy ko‘rinish | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Mahsulotlar ro‘yxati | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Mahsulot yaratish/tahrirlash | — | — | — | ✓ | ✓ | ✓ |
| Tannarxni ko‘rish/kiritish | — | — | ✓ (ko‘rish) | ✓ | ✓ | ✓ |
| Ombor: qoldiq, hujjatlar | — | ✓ | — | ✓ | ✓ | ✓ |
| Kirim hujjati | — | ✓ | — | ✓ | ✓ | ✓ |
| Boshlang‘ich qoldiq | — | — | — | ✓ | ✓ | ✓ |
| Boshqaruv paneli | — | — | ✓ | ✓ | ✓ | ✓ |
| Odoo sozlamalari | — | — | — | — | — | ✓ |

Server tomonda har bir metod rolni, kompaniyani (`env.companies` ichida bo‘lishi) va omborni qayta tekshiradi;
brauzerdan kelgan `company_id`/`warehouse_id`/`config_id` ga ishonilmaydi.

## Sinov foydalanuvchilari (faqat neytrallangan bazada)

`scripts/seed-test-users.sh billo_test` quyidagilarni yaratadi; parollar tasodifiy va faqat
`.env.test-users` fayliga yoziladi (Git’ga kirmaydi):

| Login | Rol | Kompaniyalar |
|---|---|---|
| `billo.admin@test.local` | Administrator | hammasi |
| `billo.head@test.local` | Tarmoq rahbari | hammasi |
| `billo.manager@test.local` | Filial menejeri | Buxoro |
| `billo.store@test.local` | Omborchi | Buxoro |
| `billo.cashier@test.local` | Kassir | Romitan |
| `billo.accountant@test.local` | Buxgalter | Buxoro, Gala Osiyo |

## Ma’lum cheklov

Billo ekranlari tannarxni faqat `group_billo_cost_viewer` a’zolariga qaytaradi, lekin Odoo’ning
standart `product.template` modelida `standard_price` maydoni guruh bilan cheklanmagan: kassir
to‘g‘ridan-to‘g‘ri JSON-RPC orqali o‘qiy oladi. To‘liq yopish uchun alohida qaror kerak
(maydonga `groups` qo‘shish POS va ombor hisob-kitoblariga ta’sir qiladi).
