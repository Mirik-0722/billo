# Boshqaruv paneli formulalari

Modul: `billo_dashboard`, server metodi `billo.dashboard.get_data()`. Hamma hisob-kitob serverda,
joriy foydalanuvchi huquqlari bilan bajariladi (record rule’lar qo‘llanadi, `sudo()` yo‘q).

## Davr

- Vaqt zonasi: **Asia/Tashkent** (foydalanuvchi sozlamasidan qat’i nazar).
- Davrlar: bugun, kecha, shu hafta (dushanbadan), shu oy, ixtiyoriy oraliq.
- Kun chegarasi — Toshkent vaqti bilan 00:00; serverda UTC ga o‘giriladi, oxirgi chegara kirmaydi.
- Ixtiyoriy oraliq: boshlanish ≤ tugash, eng ko‘pi 366 kun.

## Qaysi buyurtmalar hisoblanadi

- `pos.order.state` ∈ {`paid`, `done`}. `draft` va `cancel` hisobga olinmaydi.
- Filtrlar: kompaniyalar (faqat sessiyada faol bo‘lganlari), kassalar (`pos.config`, shu kompaniyalardan).

## Ko‘rsatkichlar

| Ko‘rsatkich | Formula |
|---|---|
| To‘langan savdo | musbat miqdorli satrlar `price_subtotal_incl` yig‘indisi (QQS bilan) |
| Qaytarishlar | manfiy miqdorli satrlar `price_subtotal_incl` yig‘indisining moduli |
| Sof savdo | savdo − qaytarishlar (= barcha satrlar yig‘indisi) |
| Cheklar | jami summasi musbat buyurtmalar soni |
| Qaytarish cheklari | jami summasi manfiy buyurtmalar soni |
| O‘rtacha chek | savdo / cheklar (cheklar 0 bo‘lsa 0) |
| QQS | barcha satrlar bo‘yicha (`price_subtotal_incl − price_subtotal`) |
| To‘lov usullari | `pos.payment.amount` yig‘indisi, usul bo‘yicha |
| Yangi mijozlar | davrda xarid qilgan va undan oldin to‘langan buyurtmasi bo‘lmagan mijozlar |
| Kam qolgan | ruxsat berilgan omborlardagi erkin qoldiq ≤ chegara (`billo_inventory.low_stock_threshold`, standart 5), eng kami 10 ta |

Qaytarish satr darajasida ayiriladi, shuning uchun almashtirish (bitta chekda qaytarish + sotuv)
ham, alohida qaytarish cheki ham **bir marta** ayiriladi.

Bir nechta valyutali kompaniya tanlansa, summalar konvertatsiya qilinmaydi va ekranda ogohlantirish chiqadi.

## Batafsil ko‘rish (Billo ichida)

Kartalar, filial grafigi va "Oxirgi savdolar" Odoo ekraniga o‘tkazmaydi: Billo oynasi ochiladi.

- `get_orders(kind, company_id, offset, limit, ...filtrlar)` — kartaning ortidagi buyurtmalar, 20 tadan sahifa.
  `kind`: `orders` (barchasi), `sales` (jami > 0), `refunds` (jami < 0). `company_id` filialni toraytiradi.
- `get_order(order_id)` — bitta chek: satrlar, to‘lovlar, kassir, QQS, qaytarish bog‘lanishlari
  (asl chek ↔ qaytarish cheklari, oynada bosib o‘tiladi).
- "Kam qolgan" kartasi Ombor bo‘limini ochadi (SPA, qayta yuklanmaydi).

Ikkala metod ham `get_data` bilan bir xil ruxsat va kompaniya tekshiruvidan o‘tadi; sessiyada faol bo‘lmagan
kompaniya buyurtmasi rad etiladi.

## CSV eksport

`export_csv()` shu filtrlar bilan buyurtmalarni beradi (UTF-8 BOM, Excel uchun), eng ko‘pi 20 000 qator.

## Testlar

`billo_dashboard/tests/test_dashboard.py`: 3 dona sotuv + 1 dona qaytarish → savdo 300, qaytarish 100,
sof 200, qoldiq 98; draft/cancel e’tiborsiz; Toshkent kun chegarasi; noto‘g‘ri oraliq; ruxsatlar; batafsil ko‘rish (ro‘yxat, chek, begona kompaniya rad etiladi).
