# Figma `.fig` faylidan dizayn ma’lumotlarini olish

Figma MCP limiti yoki internet bo‘lmasa ham, Figma’dan eksport qilingan `.fig` faylini lokal o‘qish uchun.
Tashqi kutubxona kerak emas: Python 3 va `zstd` (`brew install zstd`) yetarli.

```bash
mkdir -p /tmp/fig && cd /tmp/fig
unzip -o "/path/to/Billo ERP — Mahsulotlar.fig"           # canvas.fig, meta.json, thumbnail.png
python3 -I scripts/figma/figdecode.py canvas.fig canvas.json   # fig-kiwi → JSON
python3 -I scripts/figma/figanalyze.py canvas.json > analysis.txt   # ranglar, shriftlar, radiuslar, prototip havolalari
python3 -I scripts/figma/figrender.py canvas.json render        # har bir ekran → HTML
# HTML → PNG (Chrome headless):
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --hide-scrollbars \
  --window-size=1440,1290 --screenshot=out.png file:///tmp/fig/render/Ombor.html
```

Chizilgan ekranlar Figma’ning o‘z skrinshotiga juda yaqin chiqadi. Faqat bitta farq bor: kompyuterda Inter shrifti
o‘rnatilmagan bo‘lsa, ba’zi qisqa matnlar boshqa qatorga o‘tib qoladi. Natijalar `docs/design/screens/` papkasida.

Boshqa skriptlar:

- `figicons.py canvas.json icons.svg` — chiziqli ikonkalarni (faqat shtrixli vektorlardan iborat kichik freymlarni)
  SVG sprite qilib chiqaradi. Natija `addons/billo_web/static/src/img/icons.svg` ga qo‘yiladi.
- `figdump.py canvas.json 1:2 [x0 y0 x1 y1]` — bitta ekran qatlamlarini o‘lcham, rang, shrift va radiuslari
  bilan chiqaradi. Kod yozishda aniq qiymatlarni olish uchun ishlatiladi.
