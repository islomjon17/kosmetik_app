# 02 — Tizim arxitekturasi

## 1. Umumiy ko‘rinish

ReMagnit MVP — bitta Django loyihasi. U uch qismdan iborat:
- **Web frontend** — Tailwind CSS bilan uslublangan sahifalar; barcha ma’lumotni **faqat DRF REST API** orqali oladi.
- **REST API (DRF)** — skan yaratish, holat va natijani berish.
- **Pipeline** — mahsulotni aniqlash, internetdan ma’lumot izlash, tahlil va tekshiruv.

Og‘ir ish (tashqi qidiruv, sahifalarni yuklash, LLM chaqiruvlari) **Celery** vazifasida bajariladi. Redis broker va kesh vazifasini bajaradi. Redis bo‘lmagan yengil muhitda `CELERY_TASK_ALWAYS_EAGER=True` ishlatiladi; bunda vazifa fon thread’da bajariladi, shuning uchun API darhol `202` qaytaradi (6-bo‘limga qarang).

## 2. Komponentlar

```mermaid
flowchart LR
    U[Foydalanuvchi brauzeri] -->|HTML qobiq| W[web app: Django Templates + Tailwind CSS]
    U -->|fetch JSON /api/v1/*| API[DRF API: scans, products, health]
    API --> DB[(PostgreSQL yoki SQLite)]
    API -->|enqueue| Q[(Redis broker)]
    Q --> C[Celery worker: run_scan]
    C --> ID[identification]
    C --> ING[ingredients]
    C --> REV[reviews]
    C --> PRC[pricing]
    ID --> V[verification gate]
    ING --> V
    REV --> V
    PRC --> V
    ID & ING & REV & PRC --> S[Search API: Serper / Tavily]
    ID & ING & REV & PRC --> H[HTTP fetch + HTML extraction]
    ID & ING & REV & PRC --> L[LLM / Vision LLM]
    V --> DB
    C --> CACHE[(Redis cache)]
```

**Frontend va backend chegarasi (qat’iy):**
- `web` ilovasi faqat statik HTML qobiqlarni qaytaradi (`/`, `/scans/<uuid>/`). Bu sahifalar natija ma’lumotini o‘z ichiga olmaydi.
- Brauzerdagi JavaScript barcha ma’lumotni `/api/v1/` endpoint’laridan `fetch` (yoki Axios) orqali oladi.
- Shablonlarda `{{ scan }}`, `{{ product }}` kabi natija konteksti ishlatilmaydi; faqat `scan_id` URL’dan JS tomonidan o‘qiladi.
- Frontend va API bir origin’da ishlaydi (tavsiya etiladi). Alohida origin’da joylashtirilsa, `django-cors-headers` yoqiladi.

## 3. Servis qatlami

Barcha servislar `apps/pipeline/services/` ichida:

| Modul | Fayl | Vazifa |
|-------|------|--------|
| identification | `identification.py` | Rasm/skrinshot/matndan brend, nom, kategoriya, variant, shtrix-kod, ishonch darajasi |
| ingredients | `ingredients.py` | Tarkib manbalarini topish, INCI ro‘yxatini ajratish, o‘zbekcha tahlil |
| reviews | `reviews.py` | Sharhlarni izlash, ajratish, dublikatlarni olib tashlash, 3+3 tanlash, xulosa |
| pricing | `pricing.py` | 4 kanal bo‘yicha takliflarni izlash, variantni moslashtirish, eng manfaatli taklifni tanlash |
| verification | `verification.py` | URL, iqtibos, narx va muallif kelib chiqishini tekshirish (Grounding Gate) |
| search | `search_providers.py` | Serper/Tavily abstraksiyasi, fallback |
| fetch | `fetcher.py` | Timeout’li HTTP yuklash, HTML’dan matn ajratish, ixtiyoriy Playwright |
| llm | `llm_client.py` | OpenAI-mos klient, JSON rejim, qayta urinish |
| normalize | `normalize.py` | Mahsulot kaliti, matn normalizatsiyasi, narx/valyuta parse |
| orchestrator | `orchestrator.py` | Bosqichlarni boshqarish, holatlar, timeout byudjeti, yakuniy status |

## 4. Skan oqimi

```mermaid
sequenceDiagram
    participant B as Brauzer (Tailwind UI)
    participant A as DRF API
    participant C as Celery worker
    participant X as Tashqi manbalar
    B->>A: POST /api/v1/scans/ (image yoki query_text)
    A->>A: Validatsiya, ScanRequest(status=pending)
    A->>C: run_scan.delay(scan_id)
    A-->>B: 202 {id, status: pending, status_url}
    loop har 2 s
        B->>A: GET /api/v1/scans/{id}/status/
        A-->>B: {status, progress, modules}
    end
    C->>C: status=identifying
    C->>X: Vision/OCR yoki matn qidiruvi
    C->>C: Kesh tekshiruvi (product_key)
    par parallel modullar
        C->>X: ingredients manbalari
    and
        C->>X: reviews manbalari
    and
        C->>X: 4 kanal narxlari
    end
    C->>C: status=analyzing, LLM tahlil
    C->>C: verification gate
    C->>C: status=completed | partial | failed
    B->>A: GET /api/v1/scans/{id}/
    A-->>B: To‘liq natija JSON
```

## 5. Holatlar hayot sikli

### 5.1. Skan holati
`pending → identifying → fetching_data → analyzing → completed | partial | failed`

| Holat | Ma’nosi |
|-------|---------|
| `pending` | Skan yaratildi, navbatda |
| `identifying` | Mahsulot aniqlanmoqda |
| `fetching_data` | Uch modul internetdan ma’lumot izlamoqda |
| `analyzing` | LLM tahlili va tekshiruv |
| `completed` | Mahsulot aniqlandi; tarkib va sharhlar `found`, narxlarning 4 kanali ham `found` |
| `partial` | Mahsulot aniqlandi, lekin kamida bitta modul yoki narx kanali to‘liq emas (`partial`, `not_found`, `failed`) **yoki** aniqlash `ambiguous` |
| `failed` | Mahsulot aniqlanmadi (`not_identified`), doiradan tashqarida (`out_of_scope`) yoki tizim xatosi |

### 5.2. Modul holati
`pending`, `running`, `found`, `partial`, `not_found`, `failed`, `skipped`.

- `partial` (ingredients): tarkib topildi, lekin ba’zi ingredientlar tafsiloti yo‘q yoki faqat bitta manba.
- `partial` (reviews): ijobiy yoki salbiy sharhlar 3 tadan kam, lekin kamida bittasi bor.
- `partial` (pricing): 4 kanaldan 1–3 tasida tasdiqlangan taklif bor.
- `skipped`: mahsulot aniqlanmagani yoki noaniq bo‘lgani uchun modul ishga tushirilmadi.

## 6. Asinxronlik va fallback

| Rejim | Sozlama | Qachon |
|-------|---------|--------|
| Celery + Redis | `CELERY_TASK_ALWAYS_EAGER=False` | Production, Docker |
| Sinxron eager | `CELERY_TASK_ALWAYS_EAGER=True` | Lokal ishlab chiqish, Redis’siz bitta konteyner |

Eager rejim odatiy holatda vazifani so‘rov ichida bajaradi, ya’ni `POST /api/v1/scans/` vazifa tugaguncha javob bermay qolardi. Shuning uchun bu rejimda vazifa alohida **fon thread**’ida ishga tushiriladi (`apps/scans/tasks.py` ichida `dispatch_scan`), API esa darhol `202` qaytaradi. Bu MVP uchun yetarli; production’da Celery ishlatiladi.

Modullar bir-biriga bog‘liq emas, shuning uchun `concurrent.futures.ThreadPoolExecutor(max_workers=3)` bilan parallel bajariladi.

## 7. Kesh va deduplikatsiya

- **Mahsulot kaliti:** `product_key = slugify(brand) + "|" + slugify(name) + "|" + slugify(variant or "")`. Normalizatsiya: kichik harf, diakritika olib tashlash, ortiqcha bo‘shliq va tinish belgilarini olib tashlash, hajmni standart ko‘rinishga keltirish (`236ml`, `30 ml`, `30 мл` → `30ml`).
- **Rasm hashi:** `image_sha256` (aynan bir xil fayl) va ixtiyoriy `image_phash` (`imagehash.phash`, o‘xshash skrinshotlar).
- **Kesh kalitlari:** `scan:image:<sha256>`, `scan:product:<product_key>`.
- **TTL:** `CACHE_TTL_HOURS` (standart 24). Narxlar tez o‘zgarishi sababli narx bloki uchun alohida qisqaroq TTL: `PRICE_CACHE_TTL_HOURS` (standart 6).
- To‘liq skan keshi `PRICE_CACHE_TTL_HOURS` muddatidan oshmagan bo‘lsagina ishlatiladi, chunki narxlar tez o‘zgaradi.
- Keshdan olingan natija ham eski manba URL’lariga ega bo‘ladi; UI’da `cached: true` va natija vaqti ko‘rsatiladi. Kesh hech qachon yangi ma’lumot yaratmaydi.

## 8. Timeout byudjeti

| Bosqich | Byudjet (soniya) |
|---------|------------------|
| Aniqlash (Vision + qidiruv) | 20 |
| Ingredients moduli | 45 |
| Reviews moduli | 50 |
| Pricing moduli | 50 |
| Tahlil va tekshiruv | 20 |
| **Jami qattiq chegara** | `SCAN_TOTAL_TIMEOUT_SECONDS` = 120 |
| Bitta HTTP so‘rov | `HTTP_TIMEOUT_SECONDS` = 10 |
| Bitta LLM chaqiruvi | `LLM_TIMEOUT_SECONDS` = 30 |

Byudjet tugagan modul o‘sha paytgacha tekshiruvdan o‘tgan natijalar bilan `partial`, hech narsa bo‘lmasa `failed` bo‘ladi.

## 9. Xatolarga chidamlilik (Graceful degradation)
- Har bir tashqi chaqiruv `try/except` bilan o‘raladi; xato `PipelineStepLog`’ga yoziladi.
- Qidiruv provayderi ishlamasa, zaxira provayderga o‘tiladi.
- LLM javobi JSON Schema’ga mos kelmasa, bitta tuzatish chaqiruvi qilinadi; yana mos kelmasa, modul `failed`.
- Bitta sahifa yuklanmasa, keyingi nomzod sahifa sinaladi.
- Hech qanday holatda xato o‘rniga “taxminiy” ma’lumot qo‘yilmaydi.

## 10. Rate limiting
- DRF throttling: anonim foydalanuvchi uchun `scan_create` — `10/min`, `scan_read` — `120/min` (IP bo‘yicha).
- Tashqi API’lar uchun har bir worker’da oddiy cheklov: bir vaqtda ko‘pi bilan 3 ta qidiruv so‘rovi.
- `429` javobi standart xato konvertida qaytariladi.

## 11. Kuzatuvchanlik
- `PipelineStepLog`: har bir bosqich, davomiyligi, topilgan/rad etilgan elementlar soni.
- `GET /api/v1/health/`: DB, kesh va sozlangan provayderlar holati (kalitlarning o‘zi ko‘rsatilmaydi).
- Strukturaviy loglar (JSON) stdout’ga.
