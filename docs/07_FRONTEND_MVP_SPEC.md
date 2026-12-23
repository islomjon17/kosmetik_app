# 07 — Web frontend MVP spetsifikatsiyasi (REST API + Tailwind CSS)

## 1. Maqsad va qat’iy talablar

Oddiy, toza, mobilga moslashuvchan web interfeys. Dizayn ikkinchi darajali; muhimi — natijalar aniq, manbalar ko‘rinadigan va “Topilmadi” holatlari ochiq bo‘lishi.

**Foydalanuvchi talabi (qat’iy):**
1. **Web frontend Django DRF REST API’ga ulanadi.** Barcha ma’lumot `/api/v1/` endpoint’laridan `fetch` (yoki Axios) orqali olinadi va yuboriladi.
2. **Barcha uslub Tailwind CSS’da yoziladi.** Boshqa CSS framework (Bootstrap, Bulma va h.k.) ishlatilmaydi.

Taqiqlanadi:
- Natijalarni Django shablonida server tomonda render qilish (`{{ scan.status }}`, `{% for item in ingredients %}` va h.k.).
- HTML `<form method="post">` orqali natija sahifasiga o‘tish.
- `style="..."` atributlari bilan asosiy uslub berish (faqat JS’da progress kengligini o‘rnatish kabi dinamik qiymatlar bundan mustasno; ular ham Tailwind klasslari bilan boshqarilishi afzal).
- Tailwind’dan tashqari CSS fayllar (Tailwind build natijasi `static/css/app.css`dan tashqari).

## 2. Texnologiya

| Qism | Tanlov |
|------|--------|
| Sahifa qobig‘i | Django Templates: `templates/web/base.html`, `index.html`, `scan_detail.html` |
| Uslub | Tailwind CSS 3.x, **Tailwind CLI** bilan build: `static/css/input.css` → `static/css/app.css` |
| Zaxira | Tailwind Play CDN (`<script src="https://cdn.tailwindcss.com"></script>`) — faqat CLI build imkoni bo‘lmasa |
| Mantiq | Vanilla JS (ES modules), `fetch` |
| Ulanish | `window.REMAGNIT_API_BASE || ""` + `/api/v1` |

### 2.1. Tailwind sozlash
```bash
npm init -y
npm install -D tailwindcss@3
npx tailwindcss init
```

`tailwind.config.js`:
```js
module.exports = {
  content: ["./templates/**/*.html", "./static/js/**/*.js"],
  theme: {
    extend: {
      colors: {
        brand: { DEFAULT: "#0f766e", dark: "#115e59", light: "#ccfbf1" },
      },
    },
  },
  plugins: [],
};
```

`static/css/input.css`:
```css
@tailwind base;
@tailwind components;
@tailwind utilities;
```

`package.json`:
```json
{
  "scripts": {
    "css:build": "tailwindcss -i ./static/css/input.css -o ./static/css/app.css --minify",
    "css:watch": "tailwindcss -i ./static/css/input.css -o ./static/css/app.css --watch"
  }
}
```

**Muhim:** JS orqali dinamik yaratiladigan elementlarning klasslari ham `content` yo‘llarida bo‘lishi kerak (`./static/js/**/*.js`), aks holda build ularni olib tashlaydi. Klass nomlari to‘liq yoziladi; `"bg-" + color` kabi dinamik birlashtirish ishlatilmaydi.

`base.html`:
```html
{% load static %}
<!doctype html>
<html lang="uz">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{% block title %}ReMagnit{% endblock %}</title>
  <link rel="stylesheet" href="{% static 'css/app.css' %}">
</head>
<body class="min-h-screen bg-slate-50 text-slate-900 antialiased">
  <header class="border-b border-slate-200 bg-white">
    <div class="mx-auto flex max-w-5xl items-center justify-between px-4 py-3">
      <a href="/" class="text-lg font-semibold text-brand">ReMagnit</a>
      <span class="text-sm text-slate-500">Skincare va makeup skaneri</span>
    </div>
  </header>
  <main class="mx-auto max-w-5xl px-4 py-6">{% block content %}{% endblock %}</main>
  <footer class="mx-auto max-w-5xl px-4 py-6 text-xs text-slate-500">
    Ma’lumotlar ochiq internet manbalaridan avtomatik olinadi. Topilmagan ma’lumot “Topilmadi” deb ko‘rsatiladi.
  </footer>
  {% block scripts %}{% endblock %}
</body>
</html>
```

## 3. Sahifalar

### 3.1. Bosh sahifa `/` — kiritish
`index.html` faqat qobiq beradi:
- Sarlavha: “Mahsulotni tekshiring”.
- **Rasm yuklash zonasi**: drag-and-drop + “Rasm tanlash” tugmasi (`<input type="file" accept="image/jpeg,image/png,image/webp">`), tanlangan rasm preview’si.
- Ajratuvchi: “yoki”.
- **Nom kiritish maydoni**: `placeholder="Masalan: CeraVe Hydrating Cleanser 236 ml"`.
- “Tekshirish” tugmasi.
- Xato xabari uchun bo‘sh konteyner `#form-error`.
- **Oxirgi skanlar** ro‘yxati `#history` — `GET /api/v1/scans/`dan to‘ldiriladi.

Mijoz tomonida validatsiya: fayl turi, hajm (≤ 8 MB), matn uzunligi (2–300). Xato bo‘lsa, so‘rov yuborilmaydi.

Yuborish:
```js
// static/js/index.js
const API = (window.REMAGNIT_API_BASE || "") + "/api/v1";

async function createScan({ file, text }) {
  const fd = new FormData();
  if (file) fd.append("image", file);
  if (text) fd.append("query_text", text);
  const res = await fetch(API + "/scans/", { method: "POST", body: fd });
  const data = await res.json();
  if (!res.ok) throw new Error(data?.error?.message || "Xatolik yuz berdi.");
  window.location.href = "/scans/" + data.id + "/";
}
```

### 3.2. Natija sahifasi `/scans/<uuid>/`
`scan_detail.html`da faqat bo‘sh konteynerlar bo‘ladi:
```html
<div id="scan-root" data-scan-id="{{ scan_id }}">
  <section id="progress" aria-live="polite"></section>
  <section id="identification"></section>
  <section id="ingredients"></section>
  <section id="reviews"></section>
  <section id="pricing"></section>
  <section id="scan-error" class="hidden"></section>
</div>
```
View faqat `scan_id`ni URL’dan uzatadi (bu natija ma’lumoti emas).

Oqim (`static/js/scan_detail.js`):
1. `scan_id` `data-scan-id`dan olinadi.
2. Har 2 soniyada `GET /api/v1/scans/{id}/status/`.
3. `is_terminal = false` bo‘lsa, progress va modullar holati yangilanadi.
4. `is_terminal = true` bo‘lsa, `GET /api/v1/scans/{id}/` olinadi va barcha bloklar chiziladi.
5. Sahifa ochilganda skan allaqachon tugagan bo‘lsa, darhol natija ko‘rsatiladi.
6. Polling 3 daqiqadan oshsa, to‘xtatiladi va “Jarayon kutilganidan uzoq davom etmoqda” xabari hamda “Qayta tekshirish” tugmasi ko‘rsatiladi.

## 4. UI holatlari

| Holat | Ko‘rinish |
|-------|-----------|
| **Loading** | Progress bar (Tailwind kenglik klasslari: `w-0`, `w-1/4`, `w-2/4`, `w-3/4`, `w-full`), bosqich matni, har bir modul uchun skeleton kartalar (`animate-pulse bg-slate-200`) |
| **Found** | To‘liq blok, manba havolalari bilan |
| **Partial** | Mavjud ma’lumot + sariq ogohlantirish: API’dagi `message` |
| **Not found (empty)** | Kulrang “Topilmadi” kartasi, API’dagi `message` bilan |
| **Failed** | Qizil “Tekshirib bo‘lmadi” kartasi + “Qayta urinish” tugmasi (`POST /api/v1/scans/{id}/retry/`) |
| **Ambiguous** | Nomzodlar tugmalari; bosilganda yangi skan |
| **Out of scope / not identified** | Tushuntirish kartasi + “Boshqa mahsulot tekshirish” havolasi |
| **Network error** | “Server bilan bog‘lanib bo‘lmadi. Qayta urinib ko‘ring.” |

## 5. Bloklar ko‘rinishi

### 5.1. Aniqlash
Mahsulot nomi, brend, kategoriya (`skincare`/`makeup`), variant, yuklangan rasm (bo‘lsa), `cached` bo‘lsa “Keshdan olingan natija” belgisi.

### 5.2. 1-blok — Tarkib
- Sarlavha: “1. Mahsulot tarkibi va tahlili”.
- `summary` paragrafi.
- Ingredientlar jadvali yoki kartalari: **Ingredient** | **Vazifasi** | **Foydasi** | **Ehtimoliy salbiy ta’siri**. Bo‘sh maydon — “Ma’lumot topilmadi”.
- Mobil’da jadval kartalarga aylanadi (`hidden md:table` / `md:hidden`).
- “Manbalar” ro‘yxati: har biri `<a target="_blank" rel="noopener noreferrer">`.

### 5.3. 2-blok — Sharhlar
- Sarlavha: “2. Xaridorlar sharhlari va tahlili”.
- Ikki ustun (mobil’da ketma-ket): “Ijobiy fikrlar” va “Salbiy fikrlar”.
- Har bir sharh kartasi: matn (qo‘shtirnoq ichida), “— muallif” (`author_display`), manba nomi va havolasi; `text_uz` bo‘lsa, “Tarjima:” qatori.
- `message` bo‘lsa, ro‘yxat ostida.
- `summary` — “Umumiy xulosa” bloki.

### 5.4. 3-blok — Narxlar
- Sarlavha: “3. Narxlarni solishtirish va xarid takliflari”.
- Doim **4 ta karta**, tartib: Telegram, Instagram, Uzum Market, Mustaqil internet-do‘kon.
- `found` karta: narx (`145 000 so‘m` formatida, `Intl.NumberFormat("uz-UZ")`), sotuvchi nomi, “Taklifni ochish” havolasi; `best_overall` bo‘lsa “Eng manfaatli” belgisi.
- `not_found` karta: “Topilmadi” + xabar.
- `failed` karta: “Tekshirib bo‘lmadi” + xabar.

## 6. Tailwind komponent tokenlari

| Komponent | Klasslar |
|-----------|----------|
| Karta | `rounded-xl border border-slate-200 bg-white p-4 shadow-sm` |
| Blok sarlavhasi | `mb-3 text-lg font-semibold text-slate-900` |
| Asosiy tugma | `inline-flex items-center rounded-lg bg-brand px-4 py-2 font-medium text-white hover:bg-brand-dark disabled:opacity-50` |
| Ikkilamchi tugma | `rounded-lg border border-slate-300 bg-white px-4 py-2 text-slate-700 hover:bg-slate-100` |
| Input | `w-full rounded-lg border border-slate-300 px-3 py-2 focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand-light` |
| Drop zone | `flex flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-white p-8 text-center hover:border-brand` |
| Belgi (badge) | `inline-flex rounded-full px-2 py-0.5 text-xs font-medium` |
| Belgi — found | `bg-emerald-100 text-emerald-800` |
| Belgi — partial | `bg-amber-100 text-amber-800` |
| Belgi — not_found | `bg-slate-200 text-slate-700` |
| Belgi — failed | `bg-rose-100 text-rose-800` |
| “Topilmadi” karta | `rounded-xl border border-dashed border-slate-300 bg-slate-50 p-4 text-slate-600` |
| Ijobiy sharh | `border-l-4 border-emerald-400` |
| Salbiy sharh | `border-l-4 border-rose-400` |
| Havola | `text-brand underline-offset-2 hover:underline` |
| Skeleton | `animate-pulse rounded bg-slate-200` |
| Grid (narxlar) | `grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4` |

## 7. Xavfsizlik
- API’dan kelgan barcha matnlar DOM’ga `textContent` orqali yoziladi; `innerHTML` faqat statik shablonlar uchun va qiymatlar escape qilingandan keyin ishlatiladi.
- Havolalar faqat `http://` yoki `https://` bilan boshlansa ko‘rsatiladi.

## 8. Qabul mezonlari
1. Brauzer Network panelida natija sahifasi faqat `/api/v1/scans/...` so‘rovlaridan ma’lumot oladi.
2. `templates/web/` ichida natija maydonlarini chiqaruvchi shablon o‘zgaruvchilari yo‘q.
3. Sahifada Tailwind’dan boshqa CSS framework yo‘q.
4. Uchta blok, 4 ta narx kartasi va “Topilmadi” holatlari to‘g‘ri ko‘rsatiladi.
5. Mobil (375 px) va desktop ekranlarda buzilish yo‘q.
