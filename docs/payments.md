# Click, Payme va boshqa to‘lov provayderlari (`billo_pay`)

Reja bosqichi: B09. Holat: **faqat DEMO** — haqiqiy pul yechilmaydi. Provayder protokoli shartnoma va provayder bilan sinovdan keyin ulanadi.

## 1. Rahbar uchun: ulash

1. “Integratsiyalar” → “Click / Payme” → kerakli filial qatorida “Ulash”.
2. Rejim: hozircha faqat “DEMO”. “Provayderning sinov muhiti” va “Haqiqiy” protokol ulangach ochiladi.
3. Shartnoma kalitlari (ixtiyoriy, hozirdan saqlab qo‘yish mumkin):
   - Click: Merchant ID, Service ID, Merchant user ID, maxfiy kalit;
   - Payme: kassa ID (merchant ID), kalit, sinov kaliti.
4. “Saqlash va yoqish”. Filialning barcha kassalarida “Click” va “Payme” to‘lov usullari paydo bo‘ladi. Kuni ochiq turgan kassada sahifani bir marta yangilash kerak.

Har bir filial (yuridik shaxs, STIR) o‘z shartnomasi va kalitlariga ega. “O‘chirib qo‘yish” provayderni to‘xtatadi, kalitlar qoladi; “Kalitlarni o‘chirish” kalitlarni ham o‘chiradi.

## 2. Kassir uchun: to‘lov

1. “To‘lovga o‘tish” → “Click” yoki “Payme”.
2. Mijoz ilovasida to‘lov kodini ochadi, kassir uni skaner bilan o‘qiydi (skaner kodni maydonga yozib, Enter bosadi).
3. Provayder tasdiqlasa, savdo o‘zi yakunlanadi; chekda va “Kun sotuvlari”da to‘lov “Click” yoki “Payme” bo‘lib ko‘rinadi.
4. Javob kelmasa — “Natija noma’lum”: boshqa to‘lov usulini tanlab bo‘lmaydi va qayta pul yechilmaydi. “Holatini tekshirish”ni bosing. Aniqlanmasa, menejer “Integratsiyalar”da to‘lovni izoh bilan yopadi.
5. Qaytarish: savdo qaysi provayder orqali to‘langan bo‘lsa, pul o‘sha orqali qaytadi.
6. Internet bo‘lmasa bu to‘lov usullari ko‘rinmaydi.

Kun yopilganda har bir provayder bo‘yicha “provayder tasdiqlagan summa” va “kassa yozgan summa” solishtiriladi.

## 3. Xavfsizlik

- Maxfiy kalitlar faqat serverda (`billo_pay_account.secrets`, faqat tizim guruhi o‘qiydi). Brauzerga qaytarilmaydi: sahifa faqat “saqlangan” belgisini ko‘radi.
- Mijozning to‘lov kodi bazaga ham, tarixga ham yozilmaydi.
- Har bir urinish o‘zgarmas operatsiya ID bilan alohida yozuv; holatlar `created → pending → approved / declined / unknown`; yakuniy holat o‘zgarmaydi; bitta savdoda bir vaqtda bitta tugallanmagan urinish bo‘ladi.
- Boshqa bazadan nusxa olinganda (`tenant.sh import`, `--live` siz) provayder hisoblari o‘chirib qo‘yiladi.

## 4. Dasturchi uchun: yangi provayder qo‘shish

`addons/billo_pay/models/providers.py` ga bitta klass qo‘shiladi; model, sahifa yoki kassa kodi o‘zgarmaydi:

```python
@provider
class UzumAdapter(PayAdapter):
    code = "uzum"            # ichki kod
    label = "Uzum"           # tugma va chekdagi nom
    journal_code = "UZUM"    # jurnal kodi, 5 belgigacha
    sequence = 30            # tartibi
    amount_unit = "tiyin"    # yoki "som"
    environments = ("demo",)  # protokol ulangach: ("demo", "test", "live")
    fields = (
        {"key": "merchant_id", "label": _lt("Merchant ID"), "secret": False, "required": True},
        {"key": "secret_key", "label": _lt("Secret key"), "secret": True, "required": True},
    )

    def _start(self, payment, code):   # mijoz kodi bilan pul yechish
        ...
    def _status(self, payment):        # holatni so‘rash
        ...
    def _refund(self, payment):        # qaytarish
        ...
```

Javob: `{"state": "approved" | "declined" | "pending", "provider_tx_id": ..., "message": ...}`. Javob yo‘qolsa `TerminalTimeout` ko‘tariladi (urinish `unknown` bo‘ladi). Sozlamalar `self.value("merchant_id")` orqali o‘qiladi.

## 5. Hali qilinmagan

- Click va Payme ning haqiqiy protokoli (`_start`, `_status`, `_refund`) — shartnoma, test kalitlari va provayder hujjati bo‘yicha.
- Mijoz kassadagi QR ni skanerlaydigan yoki telefoniga hisob keladigan usul: provayder serverga murojaat qiladi, ochiq HTTPS manzil (VPS) kerak.
- Naqd + Click aralash to‘lov.
- Provayder talab qiladigan fiskal ma’lumot (MXIK) — B10 bilan birga.
