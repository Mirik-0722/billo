# Billo ERP — Odoo’da amalga oshirish rejasi

**Holat** — ishlab chiqish uchun topshiriq. Belgilanmagan bandlar hali bajarilgan deb hisoblanmaydi.  
**Maqsad** — bolalar tagliklari, bo‘tqalari va boshqa mahsulotlarni sotuvchi tarmoqda mahsulot qabul qilishdan kassa smenasini yopishgacha bo‘lgan jarayonni Billo interfeysida bajarish.

## 1. Loyiha chegarasi

| Parametr | Qaror |
|---|---|
| Platforma | Odoo 19 Community. Ish boshlashdan oldin lokal versiyani tekshirish |
| Backend | Odoo Python modullari, ORM va PostgreSQL |
| Frontend | OWL, XML shablonlar, SCSS, o‘zbek va rus tillari |
| Infratuzilma | Docker Compose, Nginx, HTTPS, bitta Odoo o‘rnatmasi va bitta PostgreSQL klasteri |
| SaaS | Har bir mustaqil mijoz tarmog‘iga alohida database. Barcha mijozlar uchun umumiy kod |
| Birinchi mijoz | 5 savdo nuqtasi, har biri alohida STIR va Odoo kompaniyasi. Har filialda 3–5 kassa, jami 15–25 kassa |
| Ombor | Markaziy ombor va filial omborlari. Tovar egasi alohida aniqlanadi |
| Mijozlar | Tarmoq ichida telefon va FIO orqali yagona profil hamda umumiy bonus balansi |
| Ommaviy sayt | billo.uz — mavjud UZ/RU landing. ERP kabineti alohida joylashtiriladi |

Odoo yadro fayllarini o‘zgartirmang. Maxsus funksiyalarni addons ichida yozing. Oddiy CRUD uchun OWL orm servisidan, bir nechta obyektni qamrab oluvchi operatsiyalar uchun tekshiruvli Python model metodlaridan foydalaning. Spring Boot yoki alohida frontend server talab qilinmaydi.

### Dizayn manbalari

- [Billo ichki kabineti](https://billo-ui-prototip.sparsevale9.chatgpt.site) — ekranlar va navigatsiya uchun asos.
- [Buxgalteriya ekranlari](https://billo-ui-prototip.sparsevale9.chatgpt.site/#accounting) — 7 ta bo‘lim.
- [Ommaviy bosh sahifa](https://billo-main-page.sparsevale9.chatgpt.site) — brend, rang va aloqa uchun manba. Oldin berilgan landing ZIP ichida ERP modullari yo‘q.

Havolalar kirish huquqini talab qilishi mumkin. Ish boshlashda tasdiqlangan ekranlarni loyiha hujjatlariga saqlang. Marketing sahifasidagi integratsiya tavsifi texnik sinovdan o‘tganini anglatmaydi.

## 2. Birinchi sprint

**Natija** — administrator Billo menyusini ochadi, filialni tanlaydi, mahsulotni kiritadi, omborga qabul qiladi va sahifani yangilaganda haqiqiy qoldiqni ko‘radi. Kassir boshqa filial hujjatini ocholmaydi.

- [ ] B00. Muhitni tekshirish va zaxira yaratish.
- [ ] B01. Kompaniyalar, ombor egaligi va rollarni aniqlash.
- [ ] B02. Billo menyusi, umumiy sahifa va tilni ishga tushirish.
- [ ] B03. Mahsulot qidirish va yaratishni ulash.
- [ ] B04. Birinchi kirimni tasdiqlash va qoldiqni tekshirish.
- [ ] B05. Boshqaruv panelida real ma’lumot ko‘rsatish.
- [ ] T01–T05 sinovlarini bajarish va natijani saqlash.

Birinchi sprint bilan parallel ravishda terminal, fiskal provayder va 1C bo‘yicha texnik hujjatlarni olishni boshlang. Provayder mavjud bo‘lmaganda test adapteri faqat ishlab chiqish va sinov muhitida ishlasin.

## 3. Muhit va repozitoriy

### B00 — lokal muhit

Mavjud billo katalogida quyidagilarni bajaring.

```bash
pwd
ls -la
docker compose config --services
docker compose ps
docker compose images
```

Quyidagi qiymatlarni haqiqiy servis va faqat sinov bazasi nomiga moslang.

```bash
ODOO_SERVICE=odoo
TEST_DB=billo_test
docker compose exec "$ODOO_SERVICE" odoo --version
docker compose exec "$ODOO_SERVICE" sh -c 'grep -E "^[[:space:]]*addons_path" /etc/odoo/odoo.conf'
docker compose logs --tail=80 "$ODOO_SERVICE"
```

- [ ] Odoo versiyasi, image tegi, konfiguratsiya yo‘li, PostgreSQL versiyasi va volume bog‘lanishlarini qayd eting. Konfiguratsiya yo‘li farq qilsa buyruqni moslang.
- [ ] Mavjud beshta kompaniya, foydalanuvchilar, o‘rnatilgan modullar va omborlarni tekshiring. Mavjud yozuvlarni qayta yaratmang.
- [ ] Database va unga mos filestore nusxasini bir xil holatda oling. Izolyatsiyalangan test bazasiga tiklang. Tashqi yuborishlar, real to‘lov va fiskal operatsiyalarni o‘chiring.
- [ ] Odoo 19 dan boshqa versiya aniqlansa, avval moslikni baholang. Mavjud bazaga boshqa major versiyani bevosita ulamang.
- [ ] addons katalogini konteynerga ulang. Standart addons yo‘llarini saqlang. Parollar, .env, bot tokenlari va backup fayllarini Git’ga kiritmang.

**Qabul** — test bazasida login ishlaydi, avvalgi kompaniyalar saqlangan, testdan real xizmatlarga xabar ketmaydi.

### Tavsiya etilgan tuzilma

```text
billo/
├── docker-compose.yml
├── Dockerfile
├── .env.example
├── .gitignore
├── config/odoo.conf
├── addons/
│   ├── billo_core/
│   ├── billo_web/
│   ├── billo_product/
│   ├── billo_inventory/
│   ├── billo_dashboard/
│   ├── billo_branch/
│   ├── billo_crm/
│   ├── billo_pos/
│   ├── billo_loyalty/
│   ├── billo_telegram/
│   ├── billo_fiscal/
│   ├── billo_terminal/
│   ├── billo_accounting/
│   ├── billo_reports/
│   ├── billo_1c/
│   └── billo_saas/
├── nginx/
├── landing/
├── scripts/
├── docs/
└── README.md
```

Bu maqsadli tuzilma. Modullarni vazifaga qarab bosqichma-bosqich yarating. Hozirgi repo nomlarini sababsiz o‘zgartirmang.

```text
addons/billo_web/
├── __init__.py
├── __manifest__.py
├── views/menu.xml
├── static/src/
│   ├── layout/                 # layout.js, layout.xml, layout.scss
│   ├── components/             # header, sidebar, footer, table, modal
│   ├── services/
│   └── styles/                 # ranglar, tipografiya, formalar
├── i18n/
└── tests/
```

Biznes modullarida zaruratga qarab models/, security/, data/, views/, tests/ va static/src/ bo‘lsin. Har bir manifestda to‘g‘ridan-to‘g‘ri bog‘liqliklar, versiya, litsenziya, yuklash tartibi va assetlar ko‘rsatiladi. Umumiy UI biznes modullarini import qilmasin. Aylanma bog‘liqlik yaratmang.

## 4. Asosiy vazifalar

### B01 — billo_core va billo_branch

**Bog‘liqlik** — B00. Asosiy obyektlar res.company, res.users, stock.warehouse, stock.location va pos.config.

- [ ] Har bir STIRni alohida kompaniyaga bog‘lang. Kompaniya, ombor, ichki lokatsiya, kassa, to‘lov jurnali va fiskal qurilma mosligini hujjatlashtiring.
- [ ] Markaziy ombor qaysi STIRga tegishli ekanini tasdiqlang. Alohida yuridik shaxs bo‘lsa, qo‘shimcha kompaniya zaruratini aniqlang.
- [ ] Interfeysda faol kompaniya va omborni ko‘rsating. Filial tanlovi o‘zgarganda tegishli qoldiq, narxlar va hisobotlarni yangilang.
- [ ] Har bir yangi model uchun ACL va record rule yozing. Kompaniyaga tegishli yozuvlarda company_id, mos aloqalarda check_company va server tekshiruvlarini qo‘llang.
- [ ] Oddiy foydalanuvchi so‘rovlarida keng sudo() ishlatmang. Berilgan kompaniya, ombor va kassa identifikatorlarini serverda tekshiring.
- [ ] O‘rnatish yoki yangilash mavjud kompaniya, ombor va kassalarni takrorlamasin.

| Rol | Ko‘rish doirasi | Amallar |
|---|---|---|
| Tarmoq rahbari | Ruxsat berilgan barcha kompaniyalar | Hisobot, filiallar kesimi, nazorat |
| Filial menejeri | Biriktirilgan filial | Narx, qoldiq, smena va tasdiqlangan qaytarishlar |
| Kassir | Biriktirilgan filial va kassa | Savdo, mijoz izlash, bonus va chek |
| Omborchi | Biriktirilgan omborlar | Kirim, jo‘natish, qabul, inventarizatsiya |
| Buxgalter | Biriktirilgan STIRlar | Jurnal, solishtirish, hisobot va eksport |
| Administrator | Mijoz bazasi | Sozlamalar, rollar, integratsiyalar |

Matritsa boshlang‘ich taklif. Tannarx, qaytarish, chegirma limiti va bonusni qo‘lda tuzatish vakolatlarini mijoz tasdiqlaydi.

**Qabul** — rahbar 5 kompaniyani tanlaydi. Kassir URL yoki RPC orqali boshqa kompaniya smenasini o‘qiy olmaydi. Kassirga tannarx va integratsiya maxfiy ma’lumotlari qaytmaydi.

### B02 — billo_web

**Bog‘liqlik** — B01 va web.

- [ ] Billo bosh menyusi va ir.actions.client yarating. XML tag qiymati OWL actions registridagi kalitga aynan mos kelsin.
- [ ] JS, XML va SCSS fayllarini web.assets_backend paketiga kiriting. Uslublarni .billo-app ichida chegaralang.
- [ ] Dizayndagi header, chap menyu, footer, faol filial, profil, jadval, modal, qidiruv, bildirishnoma va tasdiqlash oynalarini umumiy komponentlarga ajrating.
- [ ] Har bir sahifa uchun yuklanish, bo‘sh ro‘yxat, xato, takrorlash va ruxsat yo‘q holatlarini yozing.
- [ ] Odoo tarjima mexanizmini ishlating. Bazada o‘rnatilgan til kodlarini tekshiring. UZ/RU tarjimalarini dinamik yozuvlar, xatolar va cheklar uchun ham tayyorlang.
- [ ] Administrator standart Odoo sozlamalariga qayta olsin. Foydalanuvchi uchun faqat o‘rnatilgan va ruxsat berilgan bo‘limlarni ko‘rsating.
- [ ] 1366×768 kassa, 1440×900 noutbuk va 390 px telefon kengligida tekshiring. Telefonda rahbar ko‘rsatkichlari va aloqa elementlari o‘qilishi shart.

**Qabul** — login orqali Billo ochiladi, til va kompaniya almashadi, boshqa Odoo ekranlari dizayni buzilmaydi. Brauzer konsolida OWL yoki asset xatosi yo‘q.

### B03 — billo_product

**Bog‘liqlik** — B02, product va stock. Asosiy katalog product.template, sotiladigan variant product.product.

- [ ] Ro‘yxat, shtrix-kod skaneri, nom bo‘yicha qidiruv, kategoriya, arxivlash va sahifalashni yozing. Birinchi sahifada 50 yozuv yuklang.
- [ ] Tezkor forma yarating. Nom, shtrix-kod, sotuv narxi, kategoriya, o‘lchov birligi, ruxsatga qarab tannarx, MXIK va qadoq kodi ko‘rsatilsin.
- [ ] Ombor va boshlang‘ich miqdor maydonlarini ixtiyoriy kirim qismiga ajrating. Mahsulotni saqlash va omborga qabul qilish holatlari aniq ko‘rinsin.
- [ ] Tagliklar uchun o‘lcham va qadoq soni, bo‘tqa uchun og‘irlik va tur variantlarini qo‘llang. Shtrix-kodni tegishli variantga saqlang.
- [ ] Shtrix-kodni matn sifatida saqlang. Boshidagi nollar yo‘qolmasin. Takroriy yoki parallel so‘rovda ikkinchi mahsulot yaratilmasin.
- [ ] Umumiy katalog yoki kompaniya bo‘yicha alohida katalogni tasdiqlang. Umumiy katalogda filial narxlarini narxlar ro‘yxati orqali boshqaring. Tannarx uchun faol kompaniya kontekstini ishlating.
- [ ] CSV/XLSX importida oldindan tekshirish, xato satri, sabab, qayta yuklash va dublikat siyosatini joriy qiling.

**Qabul** — yangi mahsulot sahifa yangilanganda saqlanadi. Skaner to‘g‘ri variantni topadi. Noto‘g‘ri satr yoki takroriy tugma dublikat yaratmaydi.

### B04 — billo_inventory

**Bog‘liqlik** — B01 va B03.

- [ ] Ombor kesimida mavjud, rezerv va erkin qoldiqni o‘lchov birligi bilan ko‘rsating. stock.quant sonlarini SQL orqali bevosita o‘zgartirmang.
- [ ] Kelgan tovarni qabul hujjati orqali, boshlang‘ich qoldiqni inventarizatsiya orqali kiriting. Bitta miqdorni ikki usulda kiritmang.
- [ ] Kirim, chiqim, qaytarish, inventarizatsiya va hisobdan chiqarish uchun hujjat, mas’ul, sana va sababni saqlang.
- [ ] Partiya va yaroqlilik muddati kerak bo‘lgan mahsulotlarni belgilang. FEFO, muddati yaqin mahsulotlar va muddati o‘tgan partiyani sotish cheklovini sinang.
- [ ] Bir kompaniya ichidagi ichki ko‘chirish bilan boshqa STIRga savdo va qabul hujjatlarini ajrating. Ikkinchi holatda buxgalter tasdiqlagan hujjat oqimini qo‘llang.
- [ ] Qisman qabul, yo‘ldagi tovar va yetishmovchilikni alohida kuzating. Manfiy qoldiq bo‘yicha mijoz siyosatini qo‘llang.

**Qabul** — 100 dona kirim, 3 dona sotuv va 1 dona qayta sotishga yaroqli qaytarishdan keyin tegishli omborda 98 dona qoladi. Boshqa STIR qoldig‘i o‘zgarmaydi.

### B05 — billo_dashboard va billo_reports

**Bog‘liqlik** — B02, stock va point_of_sale. Savdolar mavjud bo‘lmasa, bo‘sh holatni ko‘rsating.

- [ ] Kun, hafta, oy, ixtiyoriy sana, kompaniya va kassa filtrlarini yozing. Sana chegaralarini Asia/Tashkent bo‘yicha hisoblang.
- [ ] To‘langan savdo, qaytarish, sof savdo, cheklar soni, o‘rtacha chek, yangi mijozlar va kam qolgan tovarlarni ko‘rsating.
- [ ] Sof savdo hisobida qaytarishni bir marta ayiring. Bekor qilingan va qoralama buyurtmalarni chiqarib tashlang. O‘rtacha chek formulasi va QQS talqinini hujjatlashtiring.
- [ ] Filiallar bo‘yicha grafik, oxirgi savdolar, to‘lov usullari va CSV eksportini qo‘shing. Har bir ko‘rsatkichdan asosiy hujjatga o‘tish imkonini bering.
- [ ] Agregatsiyani serverda bajaring. Ruxsatlar filtrdan oldin qo‘llansin. Kesh ishlatilsa, baza, ruxsat doirasi, kompaniya, sana va filtrlarni kalitga kiriting.

**Qabul** — panel summalari tanlangan davrdagi kassa yozuvlari bilan mos. Rahbar va filial menejeri bir xil filtrda faqat o‘z vakolatidagi ma’lumotni ko‘radi.

### B06 — billo_crm

**Bog‘liqlik** — B01, B02 va contacts. Asosiy model res.partner.

- [ ] Kassada telefon orqali tezkor qidiruv va FIO bilan ro‘yxatdan o‘tkazishni yozing. Savdoni mijozsiz ham yakunlash mumkin bo‘lsin.
- [ ] Telefonni yagona formatga keltiring. Masalan, 93 123 45 67 va +998931234567 bir xil raqam hisoblanadi. Boshqa mamlakat raqamlarini majburan +998 ga o‘tkazmang.
- [ ] Yagona bonus profili uchun telefon bo‘yicha parallel dublikatni bazada cheklang. Barcha res.partner yozuvlariga global cheklov qo‘ymang.
- [ ] Umumiy mijozning bonus balansi barcha filiallarda ko‘rinsin. Boshqa STIR savdo hujjatlari va ortiqcha shaxsiy ma’lumotlar kassirga ochilmasin.
- [ ] Telefonni o‘zgartirish, bir xil profilni birlashtirish va tarixni ko‘rishni vakolat bilan cheklang.

**Qabul** — ikki kassir bir vaqtda bitta telefonni kiritsa bitta bonus profili yaratiladi. FIO va telefonni qayta kiritmasdan keyingi savdoda mijoz topiladi.

### B07 — billo_pos

**Bog‘liqlik** — B03, B04, B06 va point_of_sale.

- [ ] Odoo POS ekranlarini alohida POS assetlari orqali kengaytiring. O‘rnatilgan versiyadagi paket nomi va kengaytirish nuqtalarini koddan tekshiring.
- [ ] Smena ochish, boshlang‘ich naqd pul, mahsulot qidirish, skaner, savat, miqdor, chegirma, mijoz, bonus, to‘lov, chek va smena yopishni yarating.
- [ ] Har bir kassa uchun kompaniya, ombor, narxlar ro‘yxati, terminal va to‘lov usullarini bog‘lang. 5 filial × 3–5 kassani konfiguratsiya orqali qo‘shish mumkin bo‘lsin.
- [ ] Naqd, karta va aralash to‘lovda jami mosligini tekshiring. Qaytarishni original savdo bilan bog‘lang. Qaytarilgan miqdor sotilgan miqdordan oshmasin.
- [ ] 58 mm va 80 mm chek shablonlari yarating. Filial, sotuvchi, tovar, miqdor, chegirma, bonus, to‘lov va tasdiqlangan fiskal maydonlarni chiqaring.
- [ ] Qayta chop etish yangi savdo yoki fiskal hujjat yaratmasin. Chop etish xatosida xodim qayta chiqarishi mumkin bo‘lsin.
- [ ] Offline rejimda oddiy savdo, terminal, fiskallashtirish va bonus uchun alohida qoidalar belgilang. Tasdiqlanmagan to‘lovni muvaffaqiyatli deb ko‘rsatmang.

**Qabul** — fizik skaner va printerda to‘liq smena sinovi o‘tadi. Ikki marta bosish, oynani yangilash va internet tiklanishi bitta savdoga ikkita to‘lov yaratmaydi.

### B08 — billo_loyalty

**Bog‘liqlik** — B06 va B07. Avval loyalty va pos_loyalty modullarini tekshiring. 5 STIR bo‘yicha umumiy balans uchun yetishmaydigan qismlarni kengaytiring.

- [ ] Bitta mijoz tarmog‘i ichida yagona bonus hisobini yarating. Turli SaaS bazalari o‘rtasida bonus uzatilmasin.
- [ ] Hisoblash foizi, 1 ball qiymati, minimal chek, maksimal ishlatish ulushi, amal muddati, istisno mahsulotlar va yaxlitlash qoidasini sozlamaga chiqaring.
- [ ] O‘zgarmas operatsiyalar jurnalida accrual, reserve, redeem, release, reversal, expire va adjustment holatlarini yuriting. Har bir yozuvda manba kompaniya, kassa, buyurtma, sabab, vaqt va yagona operatsiya kaliti bo‘lsin.
- [ ] Bir hisobga parallel yechishlarni tranzaksiya ichida ketma-ket bajaring. Yetarli qoldiqni tekshiring. Rezervni muvaffaqiyatda yakunlang, bekor qilinganda bo‘shating. Muddati o‘tgan rezervlarni tiklang.
- [ ] Savdo qaytarilganda berilgan va ishlatilgan bonuslarni asl operatsiya bo‘yicha qayta hisoblang. Qisman qaytarish va allaqachon sarflangan bonus bo‘yicha qoida tasdiqlansin.
- [ ] Markaziy servisga ulanish bo‘lmaganda bonus yechishni bloklash MVP uchun tavsiya etiladi. Qayta ulanishda hisoblash operatsiyalari faqat bir marta bajarilsin.
- [ ] Filiallararo berilgan va ishlatilgan bonuslar solishtirma hisobotini yarating. STIRlar o‘rtasidagi moliyaviy hisob usulini buxgalter tasdiqlasin.

**Qabul** — A filialda 10 000 ball yig‘ilgan bo‘lsa, B filialda 4 000 ishlatilgach C filialda 6 000 ko‘rinadi. Ikki kassadan bir vaqtda 8 000 tadan yechishga urinishda 10 000 boshlang‘ich balansdan faqat bittasi o‘tadi.

### B09 — billo_terminal

**Bog‘liqlik** — B07 va bank yoki provayderning tasdiqlangan protokoli.

- [ ] Terminal modeli, bank, ulanish turi, test muhiti, summa birligi, valyuta, qaytarish va status so‘rovi imkoniyatlarini aniqlang.
- [ ] Provayderga mos Python adapter yarating. Terminal lokal tarmoqda bo‘lsa, VPS dan unga qanday ulanilishini aniqlang. Zarurat bo‘lsa, mahalliy himoyalangan agent ishlating.
- [ ] Har bir to‘lov urinishi uchun o‘zgarmas operatsiya ID, buyurtma, kassa, terminal, summa, status va provayder tranzaksiya ID sini saqlang.
- [ ] Holatlar oqimi — created → pending → approved / declined / unknown. Keyingi bekor qilish yoki qaytarish tarixini saqlang.
- [ ] Timeout bo‘lsa unknown holatiga o‘ting. Avval provayderdan statusni so‘rang. Natija aniqlanmaguncha qayta pul yechmang.
- [ ] Karta raqami, PIN, CVV va maxfiy kalitlarni jurnallarga yozmang. Smena oxirida provayder va POS summalarini solishtiring.

**Qabul** — tasdiq, rad javobi, javob yo‘qolishi, takroriy callback va qaytarish sinovlari bank test muhitida o‘tadi.

### B10 — billo_fiscal

**Bog‘liqlik** — B01, B03, B07 va tanlangan fiskal xizmat.

- [ ] Har bir STIR uchun provayder, qurilma, rekvizit, kassa bog‘lanishi va maxfiy kalitni ajrating.
- [ ] MXIK, o‘lchov, qadoq, QQS, chegirma va markirovka talablarini aniq mahsulot bo‘yicha vakolatli manba bilan tekshiring. Barcha taglik yoki bo‘tqaga bir xil kod bermang.
- [ ] Tovar satrlari, bonus, to‘lov bo‘linishi, qaytarish va yakuniy summani provayder sxemasiga moslang. Sinovlarda soxta rekvizitlardan foydalaning.
- [ ] Provider operation ID, holat, fiskal belgi, QR va xato sababini saqlang. Tasdiqlanmagan rekvizit yoki QR yaratmang.
- [ ] Tasdiqlangan to‘lovdan keyin fiskalizatsiya uzilsa, to‘lovni takrorlamang. Alohida tiklash navbati va mas’ulga xabar yarating. Qayta yuborishdan avval asl holatni aniqlang.
- [ ] Sotuv, qisman qaytarish, to‘liq qaytarish va offline tartibini provayder bilan sinang. Chek dizaynida majburiy maydonlar saqlansin.

**Qabul** — chek summasi POS bilan mos, shu savdo uchun qayta so‘rov ikkinchi fiskal hujjat yaratmaydi. Har filial o‘z STIRi bilan ishlaydi. Rasmiy tasdiq va real qurilma sinovisiz production kassasiga yoqilmaydi.

### B11 — billo_telegram

**Bog‘liqlik** — B01 va B07.

- [ ] Har bir kompaniya uchun bot tokeniga himoyalangan havola, chat_id, til, xabar turi va faol holatni sozlang. Bot username yoki URL o‘zi buyurtma yuborish uchun yetarli emas.
- [ ] Administrator uchun sinov xabari, qabul qiluvchi chatni tekshirish va xatoni ko‘rish funksiyalarini yarating.
- [ ] Tasdiqlangan savdo bilan bir tranzaksiyada yuborish navbatiga yozuv qo‘shing. Alohida scheduled action navbatni qayta ishlasin.
- [ ] Xabarda filial, kassa, buyurtma ID, vaqt, summa va to‘lov turi bo‘lsin. Mijoz telefonini standart xabarga qo‘shmang.
- [ ] Retry limiti, kutish oralig‘i, doimiy xatolar ro‘yxati va qo‘lda qayta yuborishni kiriting. Javob yo‘qolgan holatda mumkin bo‘lgan takroriy yetkazishni alohida belgilang.

**Qabul** — A filial buyurtmasi A chatiga ketadi. Telegram ishlamasa ham kassa savdosi saqlanadi. Token frontend va logda ko‘rinmaydi.

### B12 — billo_accounting va billo_1c

**Bog‘liqlik** — B01, B04, B07, account va mos lokalizatsiya.

- [ ] Community’da o‘rnatilgan hisob modullari, O‘zbekiston lokalizatsiyasi, kerakli litsenziyalar va yetishmaydigan hisobotlarni tekshiring.
- [ ] Har STIR uchun schyotlar rejasi, soliqlar, kassa va bank jurnallari, valyuta, davr hamda provodka qoidalarini buxgalter bilan tasdiqlang.
- [ ] Dizayndagi 7 ekran — umumiy ko‘rinish, jurnal, EHF, bank/kassa, balans va foyda-zarar, soliq hisobotlari, 1C almashuv.
- [ ] Savdo, qaytarish, tannarx, terminal komissiyasi va bonuslarni aks ettirish tartibini yozing. Odoo yaratgan provodkani qayta yaratmang.
- [ ] Tarmoq rahbari uchun jamlanma ko‘rsatkichlar va har STIRning alohida hisobotlarini ajrating. Kompaniyalararo savdoni jamlash qoidasini tasdiqlang.
- [ ] 1C konfiguratsiyasi, versiyasi, eksport shabloni va qaysi tizim asosiy manba ekanini aniqlang. Avval kelishilgan CSV almashuvni, so‘ng talab bo‘lsa API ni sinang.
- [ ] Eksport paketiga kompaniya, davr, tashqi ID, summa, yozuvlar soni va status kiriting. Bir paket qayta ishlanganda dublikat paydo bo‘lmasin.
- [ ] Fiskal chek, EHF va soliq deklaratsiyasini uch alohida jarayon sifatida yuriting. Rasmiy yuborish faqat tegishli vakolat, tasdiqlangan format, imzolash va javob kvitansiyasi bilan yakunlansin.

**Qabul** — tanlangan davrda debet va kredit teng, balans mos, savdo va qaytarish hisobotlari POS hujjatlari bilan solishtirilgan. 1C test importi buxgalter tomonidan tekshirilgan.

### B13 — billo_saas

**Bog‘liqlik** — bitta mijozdagi pilot muvaffaqiyatli yakunlangan bo‘lishi kerak.

- [ ] Har bir yangi mijozga alohida baza, filestore, administrator, sozlamalar, maxfiy kalitlar va zaxira siyosatini yarating. Bir mijozning real bazasini boshqa mijoz uchun shablon qilmang.
- [ ] Tavsiya etilgan manzillar — billo.uz landing, babyshop.billo.uz birinchi mijoz, boshqa mijozlar uchun alohida subdomen. Yakuniy domen sxemasini DNS sozlashdan oldin tasdiqlang.
- [ ] Host nomini faqat tegishli bazaga moslang. Begona host, database ro‘yxati va ommaviy database boshqaruviga kirishni cheklang.
- [ ] Barcha bazalarda yangilash, migratsiya, backup, tiklash, cron va loglarni baza bo‘yicha kuzatish tartibini yozing.
- [ ] Yangi mijoz yaratish, bloklash va arxivlashni alohida administrator amali qiling. Baza o‘chirishni avtomatik obuna jarayoniga bog‘lamang.

**Qabul** — birinchi mijoz foydalanuvchisi ikkinchi mijoz ma’lumotlariga kira olmaydi. Bir bazani tiklash ikkinchisiga ta’sir qilmaydi.

## 5. Asosiy savdo jarayoni

1. Kassir o‘z kassasida smena ochadi. Server kompaniya, ombor va ruxsatni tekshiradi.
2. Skaner variantni topadi. Narx va soliq faol kompaniya kontekstida olinadi.
3. Mijoz tanlansa, umumiy bonus tekshiriladi. Ishlatiladigan summa rezerv qilinadi.
4. Yakuniy summa serverda qayta hisoblanadi. Naqd yoki terminal tasdig‘i olinadi.
5. Tasdiqlangan savdo Odoo POS orqali bir marta saqlanadi. Ombor, bonus va hisob yozuvlari tegishli bosqichda shakllanadi.
6. Fiskal hujjat provayder tasdiqlagan ketma-ketlikda rasmiylashtiriladi. Chek chiqariladi.
7. Telegram xabari navbat orqali yuboriladi. Panel yangilanadi.
8. Smena yopilganda naqd pul, terminal, POS va fiskal natijalar solishtiriladi.

Aniq tashqi chaqiruvlar tartibini provayder bilan kelishing. PostgreSQL tranzaksiyasi bankka yuborilgan to‘lovni o‘z-o‘zidan bekor qilmaydi. Uzilishdan keyingi tiklash uchun har bir tizimning alohida holatini saqlang.

| Muammo | Kassa harakati | Tiklash sharti |
|---|---|---|
| Terminal javob bermadi | Qayta yechishni bloklash | Bank statusi yoki qo‘lda solishtirish |
| To‘lov o‘tdi, Odoo javobi yo‘qoldi | Buyurtma kaliti bilan qidirish | Mavjud savdoni ochish yoki tasdiq asosida tiklash |
| Fiskal xizmat uzildi | To‘lov tasdig‘ini saqlash, mas’ulga ko‘rsatish | Provayder bo‘yicha tekshirish va tiklash |
| Printer o‘chdi | Chekni qayta chiqarish tugmasi | Asl chek nusxasi |
| Bonus servisi uzildi | Yangi yechishni cheklash | Rezerv va jurnalni solishtirish |
| Telegram uzildi | Kassa ishini davom ettirish | Navbatdan qayta yuborish |

## 6. Texnik ishga tushirish

Quyidagi buyruqlar Compose servisi odoo, test bazasi billo_test bo‘lgandagi misol. Avval modul fayllari, ulangan volume va test bazasi mavjudligini tekshiring. Ishlayotgan production bazasida bajarmang.

```bash
ODOO_SERVICE=odoo
TEST_DB=billo_test
docker compose stop "$ODOO_SERVICE"
docker compose run --rm "$ODOO_SERVICE" odoo -d "$TEST_DB" -i billo_core,billo_web --stop-after-init --no-http
docker compose up -d "$ODOO_SERVICE"
docker compose logs --tail=100 "$ODOO_SERVICE"
```

Keyingi o‘zgarishlarda allaqachon o‘rnatilgan modullar uchun yangilash buyrug‘i ishlatiladi.

```bash
docker compose stop "$ODOO_SERVICE"
docker compose run --rm "$ODOO_SERVICE" odoo -d "$TEST_DB" -u billo_core,billo_web --stop-after-init --no-http
docker compose up -d "$ODOO_SERVICE"
```

Bu usul lokal Odoo servisidagi barcha bazalarga vaqtincha ta’sir qiladi. Alohida test Compose muhiti tavsiya etiladi. Konteyner entrypoint yoki config yo‘li boshqacha bo‘lsa, buyruqlarni moslang.

## 7. Sinov va qabul jadvali

Har bir sinovga sana, kod versiyasi, test bazasi, natija, dalil va mas’ulni yozing. Shaxsiy ma’lumotlarni dalillardan yashiring.

| ID | Sinov | Kutiladigan natija |
|---|---|---|
| T01 | Toza bazaga install va mavjud test bazasiga update | Xatosiz, menyular takrorlanmaydi |
| T02 | Administrator va kassir bilan kirish | Tegishli menyu va kompaniya ko‘rinadi |
| T03 | Begona kompaniya ID sini RPC bilan berish | Ruxsat rad etiladi yoki yozuv qaytmaydi |
| T04 | Bir shtrix-kodni parallel kiritish | Bitta variant saqlanadi |
| T05 | 100 dona qabul va sahifani qayta ochish | To‘g‘ri omborda 100 dona |
| T06 | 3 dona sotish, 1 dona qaytarish | 98 dona, qaytarish asl savdoga bog‘langan |
| T07 | A kompaniyadan B ga qisman jo‘natish | Hujjatlar mos, tranzit va qabul miqdori aniq |
| T08 | Xuddi shu telefonni boshqa filialda izlash | Yagona mijoz va bonus topiladi |
| T09 | Ikki kassada parallel bonus yechish | Manfiy balans va dublikat yo‘q |
| T10 | Terminal javobi yo‘qolishi | Status aniqlanmaguncha yangi yechish yo‘q |
| T11 | Fiskal so‘rov takrorlanishi | Bitta asl fiskal hujjat |
| T12 | Chekni 58 va 80 mm printerda qayta chiqarish | Matn va QR o‘qiladi, qo‘shimcha savdo yo‘q |
| T13 | Telegram uzilishi va boshqa filial savdosi | Xabarlar tegishli chatlarga yo‘naltiriladi |
| T14 | Smena yopish va qaytarishlarni solishtirish | Tafovut yoki uning sababi ko‘rinadi |
| T15 | 1C eksportini qayta import qilish | Kelishilgan ID bo‘yicha dublikat yo‘q |
| T16 | Tilni almashtirish, kichik ekran | Asosiy oqim ikkala tilda ishlaydi |
| T17 | 25 parallel kassa va rahbar paneli | Dublikat, yo‘qolgan operatsiya va ruxsat sizishi yo‘q |
| T18 | Database va filestore tiklash | Login, mahsulot, rasm va hujjatlar ishlaydi |
| T19 | Ikkinchi SaaS bazasi bilan tekshirish | Mijozlararo ma’lumot aralashmaydi |
| T20 | Yaroqlilik muddati o‘tgan partiyani skanerlash | Tasdiqlangan savdo cheklovi ishlaydi |

- [ ] Python testlari — ORM, kompaniya ruxsatlari, bonus, qaytarish va posting.
- [ ] JS testlari — OWL holatlari, qidiruv, til, skaner va ikki marta bosish.
- [ ] Integratsiya testlari — timeout, 4xx/5xx, takroriy yoki kechikkan javob va aloqa tiklanishi.
- [ ] Yuklama sinovi — haqiqiy katalog hajmiga yaqin ma’lumot, 25 sessiya, p50/p95/p99, xato ulushi, DB locklar va tashqi xizmat vaqtlarini alohida o‘lchash. Chegaralar pilotdan oldin kelishiladi.

## 8. Production va ishga tushirish

- [ ] Lokal, staging va production uchun alohida bazalar, filestore va kalitlar.
- [ ] Nginx orqali HTTPS, Odoo proxy sozlamalari, aktivlar va zarur real vaqt ulanishlarini tekshirish. PostgreSQL portini ommaga ochmaslik.
- [ ] Worker soni va DB ulanishlarini VPS resursi hamda T17 natijasiga qarab sozlash.
- [ ] Monitoring — xatolar, javob vaqti, disk, backup yoshi, cron, navbat, noma’lum to‘lov va fiskal holatlar.
- [ ] Har kuni va reliz oldidan database hamda filestore backup. Nusxani boshqa saqlash joyida himoyalash. Tiklash sinovi, RPO va RTO ni kelishish.
- [ ] Relizdan oldin kod versiyasi, modullar, migratsiya va orqaga qaytish tartibini yozish. Backupdan tiklashdan avval yangi savdolarni va bank/fiskal holatlarni alohida solishtirish.
- [ ] Pilotni bir filialning bitta kassasida boshlash. Smena yakunida savdo, bank, fiskal, ombor va bonus natijalarini solishtirish.
- [ ] Pilot tasdiqlansa shu filialning qolgan kassalariga, keyin boshqa filiallarga bosqichma-bosqich yoyish.
- [ ] Har filialga kassir yo‘riqnomasi, uzilishdagi harakatlar va yordam uchun mas’ul kontaktni berish.

**Ishga tushirishni to‘xtatadigan holatlar** — boshqa STIR ma’lumoti ochilishi, takroriy pul yechish, tasdiqsiz fiskal holatni muvaffaqiyatli ko‘rsatish, izohlanmagan hisob tafovuti yoki tiklab bo‘lmaydigan backup.

## 9. Ish boshlash uchun ochiq savollar

| Qaror | Kim tasdiqlaydi | Qachon kerak |
|---|---|---|
| Odoo versiyasi, Compose servis nomlari va addons yo‘li | Dasturchi | B00 |
| Markaziy ombor egasi va filiallararo hujjatlar | Rahbar va buxgalter | B01, B04 |
| Narx, tannarx, chegirma va qaytarish huquqlari | Rahbar | B03, B07 |
| Qadoqlar, partiya va markirovka zarurati | Mahsulot mas’uli va fiskal mutaxassis | B03, B10 |
| Bonus foizi, limit, muddati, qaytarish va STIRlararo hisob | Rahbar va buxgalter | B08 |
| Terminal modeli, bank, provider va test kirishi | Bank hamda texnik mas’ul | B09 |
| Virtual kassa yoki fiskal provider, qurilma va printer | Fiskal xizmat hamda mijoz | B10 |
| Har firma uchun Telegram chat va bot | Mijoz administratori | B11 |
| 1C versiyasi, almashuv formati va soliq hisobotlari doirasi | Buxgalter va 1C mutaxassisi | B12 |
| VPS, domen, backup va tiklash muddati | Infratuzilma mas’uli | Pilotdan oldin |

## 10. Har bir modul uchun yakun mezoni

- [ ] Kod Git’da. Manifest, bog‘liqliklar, install va update tekshirilgan.
- [ ] Odoo core o‘zgarmagan. Server ruxsatlari va kompaniya chegaralari testdan o‘tgan.
- [ ] UZ/RU interfeys va tasdiqlangan dizayn mos. Xatoni tuzatish yo‘li ko‘rsatiladi.
- [ ] Haqiqiy ORM yozuvlari ishlatilgan. Test ma’lumotlari production’da yo‘q.
- [ ] Tegishli testlar, konfiguratsiya, migratsiya va tiklash yo‘riqnomasi topshirilgan.
- [ ] Provayder talab qiladigan modulda test muhiti va real ulanish natijalari alohida qayd etilgan.
- [ ] Mijoz mas’uli tegishli ish jarayonini qabul qilgan.

## 11. Dasturchi uchun birinchi topshiriq

B00 ni bajaring va aniqlangan muhitni docs/environment.md ga maxfiy ma’lumotlarsiz yozing. B01 va B02 uchun billo_core va billo_web modullarini yarating. Odoo Apps orqali o‘rnatiladigan Billo menyusi, OWL layout, ruxsatli filial tanlovi va UZ/RU tarjimasini topshiring. B03–B05 da haqiqiy mahsulot va ombor oqimini ulang. Har bosqichda o‘zgargan fayllar, ishga tushirish buyruqlari, bajarilgan testlar va qolgan to‘siqlarni qayd eting.

### Texnik manbalar

- [Odoo 19 developer documentation](https://www.odoo.com/documentation/19.0/developer.html)
- [Odoo 19 OWL client action](https://www.odoo.com/documentation/19.0/th/developer/howtos/javascript_client_action.html)
- [Odoo 19 Community manba kodi](https://github.com/odoo/odoo/tree/19.0)

Amaldagi konteyner versiyasi, provayder hujjatlari va mijoz tasdiqlagan hisob siyosati asosida texnik tafsilotlarni aniqlashtiring.
