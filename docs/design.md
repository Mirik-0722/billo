# Billo UI dizayni

**Manba (yagona to‘g‘ri dizayn):** Figma — "Billo ERP — Mahsulotlar"

- Figma: <https://www.figma.com/design/pyjG7DsM04UYBhzOWqot4H/Billo-ERP-—-Mahsulotlar>
- Eksport fayli: `Billo ERP — Mahsulotlar.fig` (2026-12-20 da eksport qilingan, 31 ekran, sahifa `Billo ERP • Barcha ekranlar`)
- Ekranlar (PNG, `.fig` dan chizilgan): [`docs/design/screens/`](design/screens/)
- `.fig` faylni o‘qish skriptlari: [`scripts/figma/`](../scripts/figma/README.md)

Barcha Billo ekranlari shu dizaynga moslab quriladi. Figma bilan kod farq qilsa, Figma to‘g‘ri hisoblanadi.
Dizaynni o‘zgartirish kerak bo‘lsa, avval Figma yangilanadi va qayta eksport qilinadi, keyin kod o‘zgartiriladi.

Quyidagi barcha qiymatlar `.fig` faylidan to‘g‘ridan-to‘g‘ri o‘qilgan: 5153 qatlam, ranglar, shriftlar, radiuslar
va prototip havolalari. Figma’da Variables va Styles yo‘q, shuning uchun tokenlar qatlamlarning o‘zidan yig‘ildi.
Faylda soya (effects) umuman ishlatilmagan.

---

## 1. Dizayn tokenlari

Kodda: `addons/billo_web/static/src/styles/variables.scss` (CSS o‘zgaruvchilari `.billo-app` ichida).

### Asosiy ranglar

| Token | Qiymat | Qayerda |
|---|---|---|
| `--billo-bg` | `#F7FAFC` | ichki ekranlar foni, header qidiruv maydoni |
| `--billo-bg-auth` | `#F3F8F6` | login, PIN va ePOS ekranlari foni |
| `--billo-surface` | `#FFFFFF` | yon menyu, header, footer, kartalar, jadval, inputlar |
| `--billo-surface-muted` | `#F9FAF8` | yon menyudagi kompaniya kartasi |
| `--billo-border` | `#E2EAF0` | barcha chegaralar va chiziqlar (1 px) |
| `--billo-table-head` | `#F5F8FA` | jadval sarlavha qatori |
| `--billo-track` | `#EDF2F6` | progress bar treki |
| `--billo-text` | `#182B2A` | asosiy matn |
| `--billo-text-muted` | `#61747B` | ikkinchi darajali matn, ustun nomlari, placeholder, menyu guruhlari |
| `--billo-brand` | `#123C2D` | logotip kvadrati, yon menyudagi "billo." |
| `--billo-brand-deep` | `#103F36` | ePOS header, login sarlavhasi |
| `--billo-brand-deep-2` | `#286052` | ePOS "Qulflash" tugmasi |
| `--billo-brand-mint` | `#91EFC3` | ePOS header’dagi "billo." |
| `--billo-primary` | `#087F5B` | asosiy tugma, faol tab, havolalar, narxlar (kassa), "Yakunlangan" |
| `--billo-primary-soft` | `#E2EEE5` | faol menyu bandi foni, avatar foni |
| `--billo-primary-ink` | `#164936` | faol menyu matni, kompaniya avatari harfi, "Billo Bonus" banneri foni |
| `--billo-primary-tint` | `#E7F9EF` | mahsulot ikonkasi foni, tanlangan sozlamalar bandi |
| `--billo-row-selected` | `#E4F8EF` | tanlangan filial qatori (xodim formasi) |
| `--billo-primary-selected` | `#D6F8E8` | tanlangan to‘lov usuli |
| `--billo-auth-panel` | `#D8FAEB` | login/PIN chap brend paneli |
| `--billo-danger` | `#AE423D` | "Tozalash" (savatni tozalash) |
| `--billo-key` | `#F2F7F5` | PIN klaviatura tugmalari |

### KPI kartalari

To‘rt xil rang ishlatiladi, har doim shu tartibda: yashil → ko‘k → sariq → binafsha.

| Variant | Fon | Chegara | Qiymat rangi | Ikonka foni |
|---|---|---|---|---|
| `green` | `#ECFCF4` | `#D4F3E4` | `#087E54` | `#C9F4DD` |
| `blue` | `#EFF7FF` | `#DBEBFC` | `#1662B7` | `#D9EBFF` |
| `amber` | `#FFF7E8` | `#FBE9C9` | `#936016` | `#FFEBBD` |
| `purple` | `#F6F1FE` | `#E9DDFB` | `#7751BD` | `#E9DDFC` |

### Holatlar

| Ko‘rinish | Ranglar | Misol |
|---|---|---|
| Badge `success` | fon `#DEF8E9`, matn `#087A4E` | Mahsulotlar jadvalida "84 dona" |
| Badge `warning` | fon `#FFF1D0`, matn `#8D590B` | "8 dona" (kam qolgan), MXIK "Kiritilmagan" |
| Holat matni (yaxshi) | `#087F5B`, Semi Bold, fonsiz | "Yakunlangan", "Yetarli", "Faol", "Hisoblandi", "Yoqilgan" |
| Holat matni (diqqat) | `#936016`, Semi Bold | "Qoralama", "Kam qoldi" |
| Holat matni (neytral) | `#61747B` | "Ulanmagan", "Tekshiruv" |

`danger` holati dizaynda faqat "Tozalash" (`#AE423D`) matni sifatida bor. Xato badge’i kerak bo‘lsa, avval Figma’ga qo‘shiladi.

### Grafik va kategoriya ranglari

- Ustunli grafik va progress bar: `#087F5B`, trek `#EDF2F6`.
- Ko‘p seriyali grafik (Buxgalteriya): Daromad `#087F5B`, Tannarx `#50B5E2`, Xarajat `#F3B453`, Foyda `#8764CE`.
- ePOS’da mahsulot kategoriyasi ikonkasi foni: Tagliklar `#CEF6DF`/`#DCEAFF`, Ozuqa `#FFECBB`/`#FEE2CB`,
  Gigiyena `#E9DDFA`/`#CDF1F2`. Prototipda har bir mahsulotga alohida rang berilgan; kodda rang kategoriyaga
  bog‘lanadi va shu 6 rang navbat bilan ishlatiladi.

### Shrift

Shrift **Inter**: Regular 400, Semi Bold 600, Bold 700. Odoo’da Inter yo‘q, shuning uchun uni
`billo_web/static/fonts/` ga lokal joylash kerak (SIL OFL litsenziyasi; tashqi CDN ishlatilmaydi).

| Uslub | O‘lcham / qalinlik | Rang | Qayerda |
|---|---|---|---|
| Login sarlavhasi | 62 / Bold | brand-deep | "Do‘koningizga xush kelibsiz!" |
| Kassa jami summasi | 43 / Bold | text | to‘lov ekrani |
| Forma sarlavhasi (login/PIN) | 31 / Bold | text | "Tizimga kirish", "PIN-kodni kiriting" |
| KPI qiymati | 30 / Bold | KPI rangi | "10", "14,84 mln" |
| Logotip "billo." | 30 / Bold (yon menyu), 34 (ePOS), 18 (footer) | brand / mint / primary | oxirida nuqta bor |
| Sahifa sarlavhasi | 28 / Bold | text | "Mahsulotlar" |
| ePOS tugma/karta matni | 17–20 / Semi Bold | | sensorli ekran |
| Panel sarlavhasi | 17 / Semi Bold | text | "Oxirgi savdolar" |
| KPI nomi, tugma, jadvaldagi asosiy matn | 14 / Semi Bold | text | |
| Oddiy matn, menyu bandi | 14 / Regular | text | faol menyu bandi: Semi Bold, `primary-ink` |
| Sahifa izohi | 14 / Regular | muted | |
| Jadval ustuni, KPI izohi | 13 / Semi Bold / Regular | muted | |
| Ikkinchi qator, badge | 12 | muted / variant | shtrix-kod nom ostida |
| Menyu guruhi | 11 / Semi Bold, KATTA HARF | muted | "ASOSIY", "TIZIM" |

### O‘lchamlar va radiuslar

| Element | O‘lcham | Radius |
|---|---|---|
| Yon menyu | 248 px kenglik | — |
| Header / footer | 70 / 60 px | — |
| Kontent chekkasi | 30 px, kartalar orasi 16 px | — |
| Menyu bandi | 41 px | 8 |
| Tugma | 40 px | 9 |
| Input, select | 40–43 px | 8 |
| Badge | 26 px | 13 (pill) |
| KPI kartasi | 132 px, ikonka 36 px | 13 / ikonka 10 |
| Panel, jadval kartasi | — | 13 |
| Jadval sarlavhasi / qatori | 44 / 58–64 px | — |
| Mahsulot ikonkasi | 36 px | 9 |
| Avatar | 38–40 px | doira |
| Progress bar | 7 px | 3 |
| Login kartasi / PIN kartasi | 500×525 / 516×726 | 22 / 24 |
| Login "Kirish" tugmasi | 54 px | 10 |
| PIN tugmasi | 120×70 (ePOS 132×79) | 11 |
| ePOS: qidiruv / kategoriya / ± / "To‘lovga o‘tish" | 60 / 52 / 54 / 68 px | 12 / 11 / 11 / 11 |
| ePOS: mahsulot kartasi / to‘lov usuli / pastki tugmalar | 166–255 / 78 / 70 px | 14 / 11 / 14 |

Ikonkalar chiziqli (line), 17–19 px, KPI ichida 20 px, ePOS’da 24–26 px. Faylda ularning vektor geometriyasi bor,
shuning uchun `scripts/figma` orqali SVG qilib olish mumkin.

### Formatlar

| Nima | Format |
|---|---|
| Pul | `129 000 so‘m`: minglar bo‘sh joy bilan, tiyinsiz. Chekda `216 500 UZS`. |
| KPI summasi | `14,84 mln` (vergul bilan 2 xona) |
| Miqdor | `84 dona` |
| Foiz o‘zgarish | `+12,4% kechaga nisbatan` |
| Chek raqami | `#BL-00284` |
| Sana / vaqt | `30.11.2026` / `14:32` |
| Telefon (maxfiy) | `+998 90 ••• 24 15` |

Odoo’ning UZS belgisi `лв`. Billo ekranlari pulni Odoo’ning belgisi bilan emas, Billo’ning o‘z formatlash funksiyasi
bilan ko‘rsatadi.

---

## 2. Layout

### Ichki ekranlar (1440 px)

```
┌──────────────┬──────────────────────────────────────────────────────────┐
│ [b] billo.   │ Billo › Mahsulotlar           [🔍 Qidirish ⌘K]  🔔  (MB) │ header 70
│ ┌──────────┐ ├──────────────────────────────────────────────────────────┤
│ │B Baby Shop│ │ Sarlavha (28)               [Filtr▾][Filtr▾][+ Asosiy] │
│ │5 ta filial│ │ izoh                                                    │
│ └──────────┘ │ [KPI yashil][KPI ko‘k][KPI sariq][KPI binafsha]          │
│ ASOSIY       │ ┌ Panel: tablar · qidiruv · filtr ········ [Eksport] ──┐ │
│ MIJOZLAR…    │ │ jadval                                               │ │
│ TIZIM        │ │ 10 ta mahsulot                             1-sahifa │ │
│ (MB) Mirfayz │ └──────────────────────────────────────────────────────┘ │
│ Administrator├──────────────────────────────────────────────────────────┤
│              │ billo.  © 2026 Billo ERP               ⓘ Yordam  Tizim haqida│ footer 60
└──────────────┴──────────────────────────────────────────────────────────┘
```

- **Odoo’ning yuqori paneli ko‘rinmaydi.** Billo’da faqat o‘z yon menyusi va header’i bo‘ladi (white-label talabi).
- **Yon menyu** (248 px, oq):
  - logotip;
  - **kompaniya kartasi**: firma nomi va "5 ta filial · ERP", ▾ orqali kompaniya almashtiriladi;
  - menyu guruhlari:
    - **ASOSIY:** Boshqaruv paneli, Savdo kassasi, Mahsulotlar, Ombor, Filiallar;
    - **MIJOZLAR VA MOLIYA:** Mijozlar, Sodiqlik dasturi, Moliya, Buxgalteriya, Hisobotlar;
    - **TIZIM:** Integratsiyalar, Chek dizayni, Sozlamalar, Biznesni sozlash;
  - pastda foydalanuvchi: avatar, ism va rol.
  - Faqat rol ruxsat bergan bo‘limlar ko‘rinadi.
- **Header:**
  - breadcrumb (`Billo › Bo‘lim`);
  - global qidiruv `⌘K`, bildirishnomalar 🔔, profil.
  - Figma’dagi "UI PROTOTIP" yozuvi real ilovaga kiritilmaydi.
- **Sahifa sarlavhasi:** o‘ngda tugmalar shu tartibda: filtrlar ("Barcha filiallar ▾", "Bugun ▾"), so‘ng asosiy amal (yashil).
- **Sahifa ichidagi tablar** (Buxgalteriya): panel ichida, yuridik shaxs nomi va "Alohida STIR · Noyabr 2026" ostida.

### Kirish ekranlari (login, PIN)

- Chapda 640 px brend paneli (`#D8FAEB`). Unda "billo." logotipi, "Do‘koningizga xush kelibsiz!" sarlavhasi
  va "Billo do‘koni" illyustratsiyasi bor (do‘kon, soyabon, sumka, o‘simlik). Illyustratsiya `.fig` da vektor
  shaklida turibdi va SVG qilib eksport qilinadi.
- O‘ngda (`#F3F8F6`) oq karta. O‘ng yuqorida "O‘zbekcha / Русский" til tanlovi.
- **Login:**
  - "Tizimga kirish" sarlavhasi, email va parol maydonlari;
  - "Parolni unutdingizmi?" havolasi;
  - "Kirish" tugmasi (54 px);
  - "PIN orqali kirish" havolasi.
- **PIN:**
  - qurilma belgisi ("Yunusobod · Kassa 03");
  - "PIN-kodni kiriting" va "Shaxsiy 6 xonali kodingizni kiriting";
  - 6 ta nuqta (16 px, yashil);
  - 3×4 klaviatura: ⌫, 0 va yashil "Kirish";
  - "PIN-kodni unutdingizmi? Administratorga murojaat qiling.";
  - "Login va parol orqali kirish" havolasi.
- PIN faqat ro‘yxatdan o‘tgan qurilmada ishlaydi. 5 marta xato kiritilsa, kirish vaqtincha bloklanadi
  ("Yangi xodim" ekranidagi qoida).

### Kassa (Windows ePOS: 1024×768 va 1366×768, sensorli)

- **Header** (`#103F36`, 72 px): "billo." (mint rangda), "Filial / Kassa", kassir ismi, "Qulflash" tugmasi
  (PIN ekraniga qaytaradi).
- **Savdo ekrani:**
  - qidiruv (60 px, yashil chegara, "Shtrix-kodni skanerlang yoki nomini kiriting");
  - kategoriya tugmalari (52 px, faoli yashil);
  - mahsulot kartalari: kategoriya ikonkasi, qoldiq, nom, yashil narx, "+";
  - o‘ngda 392 px savat: "Savat · 2 dona", "+ Mijoz qo‘shish", qatorlarda ± (54 px), "Jami",
    "To‘lovga o‘tish" (68 px).
- **To‘lov ekrani:**
  - summa (43 px);
  - "2 dona · Filial / Kassa";
  - usullar: Naqd / Terminal / Aralash (78 px, tanlangani `#D6F8E8`);
  - "Terminalga yuboriladigan summa";
  - "Savatga qaytish" va "Terminalga yuborish" tugmalari (70 px).
- Bosiladigan elementlar **kamida 52 px**. Ekran sichqonchasiz ishlaydi, skaner Enter bilan.
- 1440 px’lik "Savdo kassasi" (`5:2`) ekrani ePOS’ning eski varianti: narxlarda bo‘sh joy yo‘q, footer siljigan.
  **Kassa uchun ePOS ekranlari asos qilib olinadi.**

---

## 3. Komponentlar

| Komponent | Dizayndagi ko‘rinishi | Kodda (`billo_web`) |
|---|---|---|
| Tugma – asosiy | `#087F5B` fon, oq matn, chapda ikonka, 40 px, r 9 | `.btn-primary` (`.billo-app` ichida) |
| Tugma – ikkinchi | oq fon, `#E2EAF0` chegara, matn `#182B2A` | `.btn-secondary` |
| Filtr tugmasi | ikkinchi tugma, chapda ▾ | `BilloFilterButton` (Dropdown) |
| Input / qidiruv | oq, 1 px chegara, r 8, chapda 🔍 | `BilloSearch` |
| Tablar | matn tablar; faoli yashil matn va 3 px yashil chiziq | yangi `BilloTabs` |
| KPI kartasi | rangli fon, nom, katta qiymat, izoh, ikonka | `BilloKpiCard` + `variant` |
| Panel | oq, r 13, sarlavha (17 Semi Bold) va kontent | `.billo-card` |
| Jadval | sarlavha `#F5F8FA`, qatorlar chiziq bilan, oxirida ✏️ yoki › | `BilloTable` |
| Jadval futeri | "N ta mahsulot" … "1-sahifa" | `BilloPager` |
| Badge | pill, success / warning | yangi `BilloBadge` |
| Holat matni | rangli Semi Bold matn | yangi `BilloStatus` |
| Progress qatori | nom, qiymat, 7 px chiziq | yangi `BilloProgressList` |
| Ustunli grafik | 44 px ustunlar, kunlar "Du Se Cho Pa Ju Sha Ya" | yangi `BilloBarChart` (SVG) |
| Kalit–qiymat ro‘yxati | qatorlar chiziq bilan, o‘ngda qiymat | `BilloKeyValue` |
| Bo‘lim kartasi | ikonka, sarlavha, izoh, "Ko‘rish" / "Sozlash", holat | Hisobotlar, Integratsiyalar |
| Checkbox ro‘yxati | qator 42 px, tanlangani `#E4F8EF`, "Asosiy filial" belgisi | xodim filiallari |
| Qadamlar | "1 Biznes ma’lumotlari · 2 Filial va kassalar · 3 Tasdiqlash" | "Biznesni sozlash" ustozi |
| Stepper | "− 3 +" | kassalar soni |
| Holatlar | yuklanmoqda / bo‘sh ("Natija topilmadi") / xato / ruxsat yo‘q | `BilloState` |

---

## 4. Ekranlar va o‘tishlar

PNG fayllar [`docs/design/screens/`](design/screens/) da. Ustunlardagi belgilar:
- **Node** — Figma node ID;
- **Holat**: ✅ kodda bor (dizaynga moslash kerak), 🟡 qisman bor, ⬜ yo‘q.

| Ekran | Node | Holat / modul |
|---|---|---|
| 01B • Login va parol | `9:2` | ✅ `billo_brand` |
| 01A • PIN orqali kirish | `7:2` | ⬜ `billo_brand` / `billo_pos` |
| Boshqaruv paneli | `3:2` | ✅ `billo_dashboard` |
| Mahsulotlar | `1:2` | ✅ `billo_product` |
| Ombor | `3:495` | ✅ `billo_inventory` |
| Filiallar | `3:1007` | 🟡 `billo_branch` (UI yo‘q) |
| Savdo kassasi (1440, eski variant) | `5:2` | ⬜ |
| Windows ePOS 1024 / 1366: PIN, Savdo, To‘lov | `13:2–4`, `13:202–204` | ✅ `billo_pos` (Odoo POS ustida; chek 58/80 mm, chegirma, smena, offline ogohlantirish) |
| Mijozlar | `3:1494` | ⬜ `billo_crm` |
| Sodiqlik dasturi | `3:1938` | ✅ `billo_loyalty` (sahifa `billo-loyalty`, kassada “Bonus bilan to‘lash”) |
| Moliya | `3:2368` | ⬜ |
| Buxgalteriya: Umumiy, Provodkalar, Hisob-fakturalar, Kassa va bank, Balans va foyda, Soliq hisobotlari, 1C almashuv | `3:2819`, `3:4115`, `3:4571`, `3:4973`, `5:1626`, `5:2032`, `3:5415` | ✅ `billo_accounting`, `billo_1c` |
| Hisobotlar | `3:3279` | ⬜ |
| Integratsiyalar | `3:3727` | ✅ `billo_integrations` (+ terminal, fiskal, Telegram dialoglari) |
| Chek dizayni | `5:465` | ✅ `billo_pos` (sahifa `billo-receipt`) |
| Sozlamalar | `5:854` | ⬜ |
| Biznesni sozlash | `5:1223` | ⬜ (SaaS onboarding) |
| 02 • Xodimlar va huquqlar / 03 • Yangi xodim / 04 • Filiallarni o‘zgartirish | `7:35`, `7:439`, `7:848` | ⬜ (rollar serverda bor) |

### Prototipdagi o‘tishlar

- Login "Kirish" → Boshqaruv paneli; PIN "Kirish" → Savdo kassasi. Login va PIN bir-biriga havola bilan bog‘langan.
- Yon menyuning har bir bandi o‘z ekraniga olib boradi. "Buxgalteriya" bandi → "Buxgalteriya • Umumiy".
- Sozlamalar → "Xodimlar va huquqlar".
  - "Xodim qo‘shish" → "Yangi xodim".
  - "Tahrirlash" → "Filiallarni o‘zgartirish".
  - "Saqlash" va "Bekor qilish" → yana ro‘yxatga qaytaradi.
- ePOS: PIN "Kirish" → Savdo → "To‘lovga o‘tish" → To‘lov; "Savatga qaytish" → Savdo; "Qulflash" → PIN.

### Ekranlar mazmuni (qisqa)

- **Boshqaruv paneli:**
  - tugmalar: Barcha filiallar, Bugun, Kassani ochish;
  - KPI: Jami savdo (+% kechaga nisbatan), Savdolar soni, O‘rtacha chek, Yangi mijozlar;
  - "Savdo dinamikasi" (7 kun), "Filiallar bo‘yicha savdo" (progress), "Oxirgi savdolar" (jadval),
    "E’tibor talab qiladi" (kam qolgan mahsulotlar).
- **Mahsulotlar:**
  - tugmalar: Import, Yangi mahsulot;
  - KPI: Mahsulotlar, Kategoriyalar, Kam qolgan (≤ 8 dona), MXIK talab etiladi;
  - tablar Barchasi / Kam qolgan; qidiruv, kategoriya, Eksport;
  - jadval: nom va shtrix-kod, kategoriya, narx, qoldiq badge, MXIK badge, ✏️.
- **Ombor:**
  - tugmalar: Barcha filiallar, O‘tkazma, Kirim qilish;
  - KPI: Omborlar, Jami qoldiq, Kam qolgan, Kirimlar (joriy oy);
  - tablar Barchasi / Kam qolgan / Harakatlar;
  - jadval: Mahsulot, Jami qoldiq, Markaziy ombor, Filiallar, Holat.
- **Filiallar:** KPI va filial kartalari (Faol, tuman, STIR, ombor, kassalar soni, bugungi savdo, Batafsil), "+ Yangi filial".
- **Xodimlar:**
  - jadval: Xodim, Rol, Filiallar, Kassa, Holat ("Faol" / "Taklif yuborildi");
  - xodim formasi: ma’lumotlar, rol, ruxsat berilgan filiallar va asosiy filial, kassa,
    "Kirish huquqlari" xulosasi, 6 xonali PIN.

---

## 5. Hozirgi kod va dizayn farqi

✅ — bajarildi (1–2-bosqich, 2026-12-21), ⬜ — hali qilinmagan.

| Sprint 1 da edi | Dizaynda | Holat |
|---|---|---|
| Ko‘k primary `#2563EB`, sariq accent | yashil `#087F5B`, to‘q yashil brend | ✅ `styles/variables.scss` |
| Tizim shrifti | Inter | ✅ `static/fonts/` (latin, latin-ext, cyrillic; OFL) |
| Font Awesome ikonkalari | Figma’dagi chiziqli ikonkalar | ✅ `img/icons.svg` (29 ta, `.fig` dan), `BilloIcon` |
| Odoo yuqori paneli va Billo header | faqat Billo yon menyusi va header | ✅ Billo ochiq bo‘lganda Odoo paneli yashiriladi |
| Kompaniya va ombor tanlovi header’da | kompaniya kartasi yon menyuda | ✅ kompaniya kartasi; ombor tanlovi ham shu menyuda |
| Menyu guruhsiz | ASOSIY / MIJOZLAR VA MOLIYA / TIZIM | ✅ sahifa `group` bilan ro‘yxatdan o‘tadi |
| Til tugmalari header’da | til profil menyusida | ✅ |
| Header: sarlavha | breadcrumb, qidiruv ⌘K, 🔔, avatar | ✅ qidiruv bo‘limlarni topadi; bildirishnomalar hozircha bo‘sh |
| Footer’da "Odoo 19.0…" | "billo. © 2026 Billo ERP · Yordam · Tizim haqida" | ✅ "Tizim haqida" oynasida baza nomi ko‘rinadi |
| KPI kartalari oq | 4 rangli KPI | ✅ tartib bo‘yicha rang yoki `variant` |
| Jadval, badge, tugma, input, tab | dizayndagi o‘lcham va ranglar | ✅ umumiy stillar |
| "Barcha Odoo ilovalari" hammaga ko‘rinadi | Odoo ko‘rinmasligi kerak | ✅ faqat administratorga |
| Sahifa ichidagi tugma ikonkalari (FA) | Figma ikonkalari | ⬜ 3-bosqich |
| Qoldiq va MXIK oddiy matn | badge | ⬜ 3-bosqich |
| Mahsulotlarda KPI va tab yo‘q | 4 KPI, tablar, Eksport | ⬜ server: hisoblagichlar, eksport |
| Panelda grafik yo‘q | haftalik grafik, kechaga nisbatan % | ⬜ server: haftalik qatorlar, solishtirish |
| Ombor: bitta ombor jadvali | markaziy va filial ustunlari, "O‘tkazma" | ⬜ ombor kesimi; ko‘chirish (Sprint 2) |
| `129 000.00 лв` | `129 000 so‘m` | ✅ UZS belgisi `so‘m` (`billo_core`), `formatMoney` (`billo_web/core/utils.js`) |
| `0.00 Birliklar` | `84 dona` | ⬜ miqdor formati va o‘lchov birligi nomi |
| Standart Odoo login | brend paneli, forma, til tanlovi | ✅ `billo_brand`: login sahifasi, kirgandan keyin Billo ochiladi, ro‘yxatdan o‘tish o‘chirilgan |
| — | PIN orqali kirish (01A) | ⬜ PIN tekshiruvi serverda kerak (qurilma + xodim PIN-kodi) |

## 6. Qoidalar

- Uslublar `.billo-app` (overlay uchun `.billo-dialog`, `.billo-dropdown`) ichida. Standart Odoo ekranlariga ta’sir qilmaydi.
- Navigatsiya SPA: qobiq (yon menyu, header, footer) bir marta ochiladi, bo‘limlar `billo.openPage(page)` bilan
  joyida almashadi. URL bo‘limning o‘z manzili (`/odoo/billo-products`), shuning uchun qayta yuklash,
  xatcho‘p va "orqaga" ishlaydi. Filial almashtirish ham sahifani qayta yuklamaydi.
  Faqat til almashtirish va chiqishda sahifa qayta yuklanadi (Odoo tarjimalarni ishga tushganda yuklaydi).
- Billo ichidan Odoo ekraniga o‘tilmaydi: Boshqaruv paneli kartalari/cheklar, Ombor hujjati, mahsulot importi
  (Excel/CSV, avval tekshirish) va "Mening profilim" (ism, pochta, telefon, parol) Billo oynalarida ochiladi.
  Odoo’ga faqat administrator profil menyusidagi "Barcha Odoo ilovalari" orqali kiradi.
- JS/XML/SCSS `web.assets_backend` ichida; login sahifasi uchun `web.assets_frontend`.
- Har bir ekranda holatlar bo‘ladi: yuklanmoqda, bo‘sh, xato (qayta urinish), aloqa yo‘q, ruxsat yo‘q, tekshirish xatosi.
- O‘lchamlar: 1440×900, 1366×768 va 1024×768 (kassa), 390 px (telefon).
  Telefonda yon menyu "drawer" bo‘ladi, KPI 2 ustunda, jadval kartochka ko‘rinishida.
- Matnlar Figma’dagi o‘zbekcha matnlardan olinadi (kodda inglizcha kalit, tarjima `uz.po` da).
- Figma’dagi filial va mahsulot nomlari (Chilonzor, Pampers…) faqat namuna. Real ma’lumot serverdan keladi.
- Tekshiruv: `scripts/ui_smoke.mjs` skrinshotlari `docs/design/screens/` dagi PNG’lar bilan solishtiriladi.

## 7. Amalga oshirish tartibi

1. ✅ **Asos:** tokenlar, Inter, tugma, input, badge, KPI variantlari, jadval, tablar.
2. ✅ **Layout:** yon menyu, header, footer; Odoo navbar’ni yashirish.
3. **Mavjud ekranlar:** Mahsulotlar → Ombor → Boshqaruv paneli. Har biri PNG bilan solishtiriladi.
4. 🟡 **Login va PIN** (`billo_brand`): login ✅ (illyustratsiya `.fig` dan SVG), PIN ⬜.
5. **Qolgan ekranlar** modullar bo‘yicha: Filiallar, Xodimlar, ePOS, Mijozlar, Sodiqlik, Moliya, Buxgalteriya,
   Hisobotlar, Integratsiyalar, Chek dizayni, Sozlamalar, Biznesni sozlash.
