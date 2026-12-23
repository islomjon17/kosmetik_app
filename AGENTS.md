# AGENTS.md — ReMagnit MVP uchun AI Coding Agent ko‘rsatmalari

> Ushbu faylni repo ildiziga (root) joylashtiring. Cursor, Claude Code, Codex, Grok Build yoki boshqa AI coding agent ishni boshlashdan oldin avval shu faylni, keyin `/docs/` papkasidagi hujjatlarni o‘qishi shart.

---

## 1. Missiya

**ReMagnit** — skincare va makeup kosmetika mahsulotlari skaneri. MVP — Django + Django REST Framework backendli oddiy **web platforma**.

Foydalanuvchi quyidagilardan birini yuboradi:

1. mahsulot rasmi yoki skrinshoti;
2. mahsulot nomi (matn).

Tizim mahsulotni aniqlaydi, internetdagi ochiq va ishonchli manbalardan ma’lumot izlaydi va **uchta blok** qaytaradi:

| № | Blok | Natija |
|---|------|--------|
| 1 | **Mahsulot tarkibi va tahlili** | Ingredientlar ro‘yxati; har birining vazifasi, foydasi va ehtimoliy salbiy ta’siri; sodda o‘zbek tilida; manba havolalari bilan |
| 2 | **Xaridorlar sharhlari va tahlili** | 3 tagacha ijobiy va 3 tagacha salbiy sharh — har birining **matni va kim yozgani** bilan; umumlashtirilgan tahlil xulosasi; manba havolalari bilan |
| 3 | **Narxlarni solishtirish va xarid takliflari** | 4 ta kanalning har biridan (`telegram`, `instagram`, `uzum_market`, `independent_store`) aynan shu mahsulotning eng manfaatli taklifi: **narxi, sotuvchi nomi, manba havolasi** |

**Muddat:** ishlaydigan MVP havolasi **23-dekabr, 20:00 (Asia/Tashkent, UTC+5)** gacha topshirilishi kerak. Shu sababli yechimlar sodda, ishonchli va tez quriladigan bo‘lishi lozim.

---

## 2. Qat’iy qoidalar (Non-negotiable rules)

Bu qoidalar boshqa barcha ko‘rsatmalardan ustun turadi.

### R1. Hech qanday ma’lumot to‘qib chiqarilmaydi (Zero fabrication)
- Ingredient, sharh matni, sharh muallifi, narx, sotuvchi nomi yoki URL — bularning **birortasi ham** yaratilmaydi, taxmin qilinmaydi yoki “namuna” sifatida qo‘yilmaydi.
- LLM faqat **tizim yuklab olgan haqiqiy sahifa matnidan** ma’lumot **ajratib oladi** (extract). LLM o‘z xotirasidagi bilimni natija sifatida chiqara olmaydi. Yagona istisno — manbadan olingan ingredient nomini o‘zbekchada **tushuntirish** (vazifasi, foydasi, ehtimoliy ta’siri); ingredientning o‘zi esa doim manbadan olinishi shart.
- Production kodda, seed ma’lumotlarida yoki demo uchun **mock/fake natijalar ishlatilmaydi**. Mock faqat avtomatik testlarda (`tests/`) ruxsat etiladi.

### R2. Manba bilan asoslash (Source grounding)
- Har bir ko‘rsatiladigan ma’lumot kamida bitta haqiqiy, ish vaqtida ochilgan `http(s)` URL’ga bog‘langan bo‘ladi.
- Natijaga yozishdan oldin har bir element **Verification Gate**’dan o‘tadi (qarang: `docs/05_DATA_PIPELINE_AND_SCRAPING.md`, 7-bo‘lim). Tekshiruvdan o‘tmagan element tashlab yuboriladi va sababi `PipelineStepLog`’ga yoziladi.
- Sharh matni manbadagi matnga aynan mos bo‘lishi kerak (bo‘shliqlar va registrdan tashqari). Tarjima qilinsa, asl matn ham saqlanadi.

### R3. Topilmaganini ochiq ko‘rsatish
- Ma’lumot topilmasa, tegishli modul yoki kanal `not_found` holatiga o‘tadi va foydalanuvchiga o‘zbekcha xabar ko‘rsatiladi (masalan: `Topilmadi: bu mahsulot bo‘yicha Instagram’da tasdiqlangan xarid taklifi topilmadi.`).
- 3 tadan kam ijobiy yoki salbiy sharh topilsa, topilganlari ko‘rsatiladi va soni ochiq aytiladi. Yetishmayotgan o‘rinlar **hech qachon** to‘ldirilmaydi.
- Modul xato tufayli ishlamay qolsa, bu `failed` deb belgilanadi va `not_found` bilan aralashtirilmaydi: “topilmadi” va “tekshirib bo‘lmadi” — ikki xil holat.

### R4. MVP doirasi (Scope discipline)
- Faqat **skincare va makeup** mahsulotlari. Boshqa kategoriyalar (parfyumeriya, soch bo‘yog‘i, oziq-ovqat qo‘shimchalari va h.k.) aniqlansa, foydalanuvchiga bu MVP doirasidan tashqarida ekani aytiladi.
- Dizayn ikkinchi darajali. Oddiy, toza va ishlaydigan interfeys yetarli.
- Autentifikatsiya, foydalanuvchi kabineti, to‘lov, mobil ilova, admin analytics, ko‘p tilli interfeys — **qurilmaydi**, agar `docs/01_PRODUCT_SPEC_MVP.md`da aniq yozilmagan bo‘lsa.
- “Kelajak uchun” abstraksiyalar, mikroservislar yoki ortiqcha kutubxonalar qo‘shilmaydi.

### R5. Texnologiya to‘plami qat’iy (Tech stack lock)

| Qatlam | Tanlov |
|--------|--------|
| Til | Python 3.12 |
| Backend | Django 5.x + Django REST Framework 3.15+ |
| API hujjati | `drf-spectacular` (OpenAPI 3) |
| Fon vazifalari | Celery + Redis; lokal/yengil hosting uchun `CELERY_TASK_ALWAYS_EAGER=True` fallback |
| DB | PostgreSQL (Docker) yoki SQLite (tez bitta konteynerli deploy) |
| Web UI | Django Templates (faqat sahifa qobig‘i) + **Tailwind CSS** (yagona uslub tizimi) + Vanilla JS `fetch` yoki Axios — ma’lumotlar **faqat** `/api/v1/` REST API orqali |
| Rasm | Pillow (validatsiya), ixtiyoriy `imagehash` (perceptual hash) |
| HTTP/HTML | `httpx`, `selectolax` yoki `beautifulsoup4`, `trafilatura` |
| JS-render sahifalar | Playwright (ixtiyoriy, faqat kerak bo‘lsa) |
| Qidiruv API | Serper.dev va/yoki Tavily (birinchisi asosiy, ikkinchisi zaxira) |
| LLM | OpenAI-mos API (Vision qo‘llab-quvvatlaydigan model), `LLM_BASE_URL` orqali sozlanadi |
| Server | Gunicorn (+ Nginx Docker rejimida), WhiteNoise statik fayllar uchun |
| Testlar | `pytest`, `pytest-django`, `responses`/`respx`, `jsonschema` |

Stack’ni o‘zgartirish (masalan, FastAPI yoki React’ga o‘tish) **taqiqlanadi**.

### R5a. Frontend faqat REST API orqali va faqat Tailwind CSS’da (foydalanuvchi talabi)
- **Web frontend Django DRF REST API’ga ulanadi.** Brauzerdagi barcha ma’lumot almashinuvi `/api/v1/` endpoint’lari orqali, `fetch` (yoki Axios) bilan JSON formatida amalga oshiriladi.
- Django shablonlari (templates) skan natijalarini server tomonda render qilmaydi: `ScanRequest`, `Product` va boshqa natija obyektlari shablon kontekstiga uzatilmaydi. Shablon faqat HTML qobig‘ini beradi; ma’lumotni JS API’dan oladi.
- Frontend uchun alohida server-render endpoint’lar, Django Form POST orqali natija chiqarish yoki ORM’dan to‘g‘ridan-to‘g‘ri o‘qish **taqiqlanadi**.
- **Barcha uslub Tailwind CSS utility klasslarida yoziladi.** Boshqa CSS framework’lar (Bootstrap, Bulma, Materialize va h.k.), CSS-in-JS yoki katta maxsus CSS fayllar ishlatilmaydi. Ruxsat etilgan istisno — Tailwind’ning o‘zi generatsiya qilgan CSS va 20 qatordan oshmaydigan global qo‘shimcha (`@layer` ichida).
- Tailwind afzal usuli — Tailwind CLI orqali build qilingan `static/css/app.css`; internetga bog‘liq bo‘lmaslik uchun Play CDN faqat zaxira variant.
- Frontend va API turli origin’da joylashsa, `django-cors-headers` sozlanadi (`docs/03_BACKEND_DJANGO_DRF_SPEC.md`, 9-bo‘lim).

### R6. Til qoidalari
- Foydalanuvchiga ko‘rinadigan barcha xabarlar va tahlillar — **o‘zbek tilida (lotin yozuvida)**.
- Qidiruv **ko‘p tilli**: ingliz, rus va o‘zbek so‘rovlari.
- Kod, identifikatorlar, API maydonlari va loglar — inglizcha.

### R7. Xavfsizlik va maxfiylik
- API kalitlari faqat environment o‘zgaruvchilaridan olinadi; kodga yozilmaydi va repoga commit qilinmaydi.
- Yuklangan fayllar tekshiriladi: MIME turi, kengaytma, hajm (≤ `MAX_UPLOAD_MB`), Pillow orqali haqiqiy rasm ekani.
- Tashqi so‘rovlarda timeout majburiy; `robots.txt` va sayt shartlariga hurmat, ochiq sahifalar bilan cheklanish. Login talab qiladigan yopiq sahifalar ochilmaydi.

---

## 3. Hujjatlarni o‘qish tartibi

| Tartib | Fayl | Nima uchun |
|--------|------|-----------|
| 1 | `AGENTS.md` (shu fayl) | Qoidalar, stack, Definition of Done |
| 2 | `docs/01_PRODUCT_SPEC_MVP.md` | Nima quriladi, doira, qabul mezonlari |
| 3 | `docs/02_SYSTEM_ARCHITECTURE.md` | Komponentlar, oqim, kesh, timeout’lar |
| 4 | `docs/03_BACKEND_DJANGO_DRF_SPEC.md` | Loyiha tuzilmasi, modellar, serializer’lar, view’lar |
| 5 | `docs/04_API_CONTRACT_OPENAPI.md` | Endpoint’lar va aniq JSON javoblar |
| 6 | `docs/05_DATA_PIPELINE_AND_SCRAPING.md` | Qidiruv, ajratib olish, tekshiruv bosqichlari |
| 7 | `docs/06_AI_PROMPTS_AND_SCHEMAS.md` | LLM prompt’lari va JSON Schema’lar |
| 8 | `docs/07_FRONTEND_MVP_SPEC.md` | Web UI sahifalari va holatlari |
| 9 | `docs/08_TESTING_QA_AND_VERIFICATION.md` | Testlar va demo oldidan QA |
| 10 | `docs/09_DEPLOYMENT_AND_DEVOPS.md` | Env, Docker, deploy |
| 11 | `docs/10_AI_AGENT_EXECUTION_PLAN.md` | Bosqichma-bosqich bajarish rejasi |

Qo‘shimcha: `schemas/scan_response.schema.json` — `GET /api/v1/scans/{id}/` javobining kanonik JSON Schema’si; `templates/.env.example` — tayyor env namunasi.

Hujjatlar o‘rtasida ziddiyat chiqsa, ustuvorlik tartibi: **R1–R7 (R5a bilan birga) qoidalari → `04_API_CONTRACT_OPENAPI.md` + `schemas/scan_response.schema.json` → `03_BACKEND_DJANGO_DRF_SPEC.md` → qolgan hujjatlar**. Ziddiyatni taxmin bilan hal qilmang; README’dagi “Ochiq qarorlar” bo‘limiga yozib qo‘ying.

---

## 4. Kod yozish konvensiyalari

- **Tuzilma:** biznes mantiq `apps/pipeline/services/` ichidagi sof Python modullarida bo‘ladi; view’lar faqat validatsiya, serializer va javob qaytarish bilan shug‘ullanadi.
- **Nomlash:** modullar `snake_case`, klasslar `PascalCase`, konstantalar `UPPER_SNAKE_CASE`. Enum qiymatlari hujjatlardagidek kichik harfda: `uzum_market`, `telegram`, `instagram`, `independent_store`.
- **Tiplar:** barcha public funksiyalarda type hints. Tashqi ma’lumot uchun Pydantic v2 modellari.
- **Xatolar:** kutilgan xatolar (timeout, 403, parse xatosi) ushlanadi, log qilinadi va modul holatiga aylantiriladi; butun skan faqat aniqlash bosqichi yiqilganda `failed` bo‘ladi.
- **Loglash:** har bir pipeline bosqichi `PipelineStepLog`’ga yoziladi (`step`, `status`, `duration_ms`, `detail`).
- **Vaqt:** DB’da UTC; API ISO 8601 formatida qaytaradi.
- **Migratsiyalar:** har bir model o‘zgarishidan keyin `makemigrations` bajariladi va migratsiya fayllari commit qilinadi.
- **Izohlar:** “nima” emas, “nega”ni tushuntiradi.

---

## 5. Tekshiruv buyruqlari

Har bir bosqichdan keyin quyidagilar bajariladi:

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate
pytest -q
python manage.py spectacular --file /tmp/schema.yml --validate
python -c "import json, jsonschema; s=json.load(open('schemas/scan_response.schema.json')); jsonschema.Draft202012Validator.check_schema(s); print('schema ok')"
```

API’ni qo‘lda tekshirish:

```bash
curl -s http://localhost:8000/api/v1/health/
curl -s -X POST http://localhost:8000/api/v1/scans/ -F "query_text=CeraVe Hydrating Cleanser 236 ml"
```

---

## 6. Definition of Done

Ish quyidagi shartlarning **barchasi** bajarilgandagina tugagan hisoblanadi:

1. `POST /api/v1/scans/` rasm/skrinshot (`image`) va matn (`query_text`) qabul qiladi.
2. `GET /api/v1/scans/{id}/` javobi `schemas/scan_response.schema.json` bo‘yicha validatsiyadan o‘tadi.
3. Uchta blok ham ishlaydi: tarkib va tahlili, sharhlar va xulosasi, 4 kanalli narxlar.
4. Har bir ingredient, sharh va narx taklifi kamida bitta ishlaydigan manba URL’iga ega.
5. Topilmagan ma’lumot yoki taklif UI’da va API’da ochiq `not_found`/`partial` sifatida ko‘rsatiladi; hech qanday o‘rin to‘ldirilmaydi.
6. Production kodda mock yoki hardcode qilingan natijalar yo‘q (`rg -n "MOCK|FAKE|SAMPLE_|LOREM" apps/` bo‘sh natija beradi, testlardan tashqari).
7. Barcha testlar o‘tadi, jumladan anti-hallucination testlari.
8. `docs/08_TESTING_QA_AND_VERIFICATION.md`dagi real mahsulot test keyslari qo‘lda o‘tkazilgan va natijalar qayd etilgan.
9. Deploy qilingan MVP ochiq URL orqali ishlaydi; `/api/v1/health/` `200` qaytaradi.
10. `README.md` (loyiha) ishga tushirish, env va cheklovlarni tushuntiradi.
11. Web frontend barcha ma’lumotni faqat `/api/v1/` REST API’dan `fetch`/Axios orqali oladi (brauzer Network panelida tekshiriladi) va barcha uslub Tailwind CSS utility klasslarida; boshqa CSS framework ishlatilmagan.
