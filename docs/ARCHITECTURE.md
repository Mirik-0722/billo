# MVP arxitekturasi

- Bitta Odoo 19 Community instance; PostgreSQL 16 instance.
- Har bir mustaqil mijoz guruhi uchun alohida database.
- Bitta tenant ichida Multi-Company orqali alohida STIRlar; har kompaniyaning ombori,
  kassalari va fiskal rekvizitlari. Umumiy loyalty uchun custom ledger va firmalararo
  kelishuv/settlement kerak.
- Bitta custom addon repository; Odoo Core kodiga bevosita o'zgartirish kiritilmaydi.
- Telegram konfiguratsiyasi har bir tenantning o'z database'ida; outbox va Odoo cron.
  Tokenlarni browserga yoki logga bermaslik kerak.

## Keyingi bosqichlar
1. Local Odoo va PostgreSQL.
2. babyshop database, native Point of Sale, Inventory, Sales, Purchase, CRM, Contacts.
3. 5 ta yuridik shaxs, markaziy ombor egasi STIRni aniqlash, kassalar va rollar.
4. Custom OWL UI va receipt.
5. Loyalty, terminal, fiskal integratsiya va MXIK.
6. Telegram notifications.
7. SaaS provisioning, tenants, subscriptions.
8. Production Nginx/HTTPS, dbfilter, backup, monitoring, CI/CD, test.

## Production oldidan majburiy
Local database manager ochiq (faqat localhost). Production uchun yopish, host
allowlist va aniq dbfilter, DB userdan CREATEDB olish, alohida boshqaruv
provisioning credentials, HTTPS va secret management. Bitta shared Odoo runtime
DB role bir necha tenant bazalariga kira oladi; bu dedicated instancedagi kabi
credential izolatsiyasi emas. Har bir DB va filestore birgalikda backup qilinadi.
Load test va restore test talab qilinadi.
