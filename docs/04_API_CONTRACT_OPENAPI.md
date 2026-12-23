# 04 — REST API kontrakti

**Bazaviy yo‘l:** `/api/v1/`
**Format:** JSON (UTF-8). Fayl yuklash — `multipart/form-data`.
**Autentifikatsiya:** yo‘q (MVP anonim).
**Vaqt:** ISO 8601, UTC (`2026-12-22T16:47:00Z`).
**OpenAPI:** `/api/schema/` (JSON/YAML), Swagger UI — `/api/docs/`.
**Kanonik sxema:** `schemas/scan_response.schema.json` (`GET /api/v1/scans/{id}/`).

Bu hujjat frontend va backend o‘rtasidagi yagona kontrakt. Web frontend barcha ma’lumotni faqat shu endpoint’lardan oladi.

## 1. Endpoint’lar ro‘yxati

| Metod | Yo‘l | Tavsif | Muvaffaqiyat kodi |
|-------|------|--------|-------------------|
| POST | `/api/v1/scans/` | Skan yaratish (rasm va/yoki matn) | `202` |
| GET | `/api/v1/scans/` | Oxirgi 20 ta skan (tarix) | `200` |
| GET | `/api/v1/scans/{id}/` | To‘liq natija | `200` |
| GET | `/api/v1/scans/{id}/status/` | Yengil holat (polling) | `200` |
| POST | `/api/v1/scans/{id}/retry/` | `failed`/`partial` skanni qayta ishga tushirish | `202` |
| GET | `/api/v1/products/{id}/` | Mahsulot va oxirgi natijasi | `200` |
| GET | `/api/v1/health/` | Servis holati | `200` |

## 2. Holatlar

**Skan `status`:** `pending` → `identifying` → `fetching_data` → `analyzing` → `completed` | `partial` | `failed`.

**Modul holati** (`ingredients.status`, `reviews.status`, `pricing.status`): `pending`, `running`, `found`, `partial`, `not_found`, `failed`, `skipped`.

**`identification.status`:** `pending`, `identified`, `ambiguous`, `not_identified`, `out_of_scope`, `failed`.

**Narx kanali `channel`:** `telegram`, `instagram`, `uzum_market`, `independent_store`. Javobda `pricing.channels` doim shu tartibda 4 ta elementdan iborat.

**Kanal holati:** `found`, `not_found`, `failed`.

## 3. `POST /api/v1/scans/`

### So‘rov
`Content-Type: multipart/form-data`

| Maydon | Tur | Majburiy | Izoh |
|--------|-----|----------|------|
| `image` | file | shartli | JPEG, PNG yoki WEBP; ≤ `MAX_UPLOAD_MB` (8 MB); ≥ 200×200 px |
| `query_text` | string | shartli | 2–300 belgi |

Kamida bittasi yuborilishi shart. JSON so‘rov (`{"query_text": "..."}`) ham faqat matn uchun qabul qilinadi.

### Javob `202`
```json
{
  "id": "3f0c2a8e-6b1d-4c57-9a0e-2d7f8b4c1e55",
  "status": "pending",
  "status_url": "/api/v1/scans/3f0c2a8e-6b1d-4c57-9a0e-2d7f8b4c1e55/status/",
  "result_url": "/api/v1/scans/3f0c2a8e-6b1d-4c57-9a0e-2d7f8b4c1e55/"
}
```

### Xatolar
- `400 validation_error` — kirish yo‘q, fayl rasm emas, hajm katta.
- `413` — so‘rov tanasi server chegarasidan katta (xuddi shu xato konvertida).
- `429 rate_limited`.

## 4. `GET /api/v1/scans/{id}/` — javob tuzilmasi

| Maydon | Tur | Izoh |
|--------|-----|------|
| `id` | uuid | |
| `status` | enum | 2-bo‘lim |
| `progress` | integer 0–100 | |
| `input_type` | `image` \| `text` | |
| `query_text` | string | bo‘sh bo‘lishi mumkin |
| `image_url` | string \| null | yuklangan rasm manzili |
| `cached` | boolean | natija keshdan olinganmi |
| `created_at`, `updated_at` | datetime | |
| `finished_at` | datetime \| null | |
| `identification` | object | quyida |
| `ingredients` | object | 1-blok |
| `reviews` | object | 2-blok |
| `pricing` | object | 3-blok |
| `error` | object \| null | `{"code", "message"}` |

`identification`: `status`, `brand`, `name`, `category`, `variant`, `barcode`, `confidence` (0–1 \| null), `product_id` (uuid \| null), `candidates` (massiv), `sources` (massiv), `message`.

`ingredients`: `status`, `summary`, `full_inci_text`, `items[]` (`position`, `inci_name`, `name_uz`, `function`, `benefits`, `possible_negative_effects`, `source_urls[]`), `sources[]`, `message`.

`reviews`: `status`, `summary`, `positive[]`, `negative[]` (har biri ≤ 3; `text`, `text_uz`, `language`, `author`, `author_display`, `rating`, `review_date`, `source_url`, `source_name`), `positive_found_count`, `negative_found_count`, `sources[]`, `message`.

`pricing`: `status`, `currency` (`"UZS"`), `channels[]` (`channel`, `channel_label`, `status`, `offer`, `message`), `best_overall` (`{"channel", "price", "currency", "seller_name", "url"}` \| null), `message`.

`offer` (`found` bo‘lganda): `price`, `currency`, `original_price`, `original_currency`, `seller_name`, `product_title`, `matched_variant`, `url`, `in_stock`, `checked_at`. `not_found`/`failed` bo‘lsa `offer = null`.

`sources[]` elementi: `{"title", "url", "domain"}`.

### 4.1. Misol: to‘liq topilgan (`completed`)

```json
{
  "id": "3f0c2a8e-6b1d-4c57-9a0e-2d7f8b4c1e55",
  "status": "completed",
  "progress": 100,
  "input_type": "text",
  "query_text": "CeraVe Hydrating Cleanser 236 ml",
  "image_url": null,
  "cached": false,
  "created_at": "2026-12-22T16:40:00Z",
  "updated_at": "2026-12-22T16:40:48Z",
  "finished_at": "2026-12-22T16:40:48Z",
  "identification": {
    "status": "identified",
    "brand": "CeraVe",
    "name": "Hydrating Cleanser",
    "category": "skincare",
    "variant": "236 ml",
    "barcode": null,
    "confidence": 0.95,
    "product_id": "a1b2c3d4-0000-4000-8000-000000000001",
    "candidates": [],
    "sources": [
      {"title": "Manba sahifasi sarlavhasi", "url": "https://example.com/product-page", "domain": "example.com"}
    ],
    "message": ""
  },
  "ingredients": {
    "status": "found",
    "summary": "Bu yuvish vositasi terini quritmasdan tozalashga mo‘ljallangan. Tarkibida teri to‘sig‘ini qo‘llab-quvvatlovchi moddalar bor.",
    "full_inci_text": "<manbadan olingan INCI ro‘yxati>",
    "items": [
      {
        "position": 1,
        "inci_name": "Glycerin",
        "name_uz": "Glitserin",
        "function": "Namlikni ushlab turuvchi (humektant).",
        "benefits": "Terini namlaydi va yumshatadi.",
        "possible_negative_effects": "Odatda yaxshi qabul qilinadi; sezgir terida kamdan-kam bezovtalik bo‘lishi mumkin.",
        "source_urls": ["https://example.com/ingredient-source"]
      }
    ],
    "sources": [
      {"title": "Manba sahifasi sarlavhasi", "url": "https://example.com/ingredient-source", "domain": "example.com"}
    ],
    "message": ""
  },
  "reviews": {
    "status": "found",
    "summary": "Xaridorlar mahsulotning yumshoqligini va terini quritmasligini maqtaydi. Ba’zilar ko‘pik kamligini kamchilik deb biladi.",
    "positive": [
      {"text": "<manbadagi asl sharh matni 1>", "text_uz": "", "language": "en", "author": "<manbadagi muallif>", "author_display": "<manbadagi muallif>", "rating": 5, "review_date": "", "source_url": "https://example.com/reviews#1", "source_name": "example.com"},
      {"text": "<manbadagi asl sharh matni 2>", "text_uz": "", "language": "ru", "author": "<manbadagi muallif>", "author_display": "<manbadagi muallif>", "rating": null, "review_date": "", "source_url": "https://example.com/reviews#2", "source_name": "example.com"},
      {"text": "<manbadagi asl sharh matni 3>", "text_uz": "", "language": "uz", "author": null, "author_display": "Muallif ko‘rsatilmagan", "rating": 4, "review_date": "", "source_url": "https://example.com/reviews#3", "source_name": "example.com"}
    ],
    "negative": [
      {"text": "<manbadagi asl sharh matni 4>", "text_uz": "", "language": "en", "author": "<manbadagi muallif>", "author_display": "<manbadagi muallif>", "rating": 2, "review_date": "", "source_url": "https://example.com/reviews#4", "source_name": "example.com"},
      {"text": "<manbadagi asl sharh matni 5>", "text_uz": "", "language": "ru", "author": "<manbadagi muallif>", "author_display": "<manbadagi muallif>", "rating": 1, "review_date": "", "source_url": "https://example.com/reviews#5", "source_name": "example.com"},
      {"text": "<manbadagi asl sharh matni 6>", "text_uz": "", "language": "en", "author": "<manbadagi muallif>", "author_display": "<manbadagi muallif>", "rating": 2, "review_date": "", "source_url": "https://example.com/reviews#6", "source_name": "example.com"}
    ],
    "positive_found_count": 3,
    "negative_found_count": 3,
    "sources": [
      {"title": "Sharhlar sahifasi", "url": "https://example.com/reviews", "domain": "example.com"}
    ],
    "message": ""
  },
  "pricing": {
    "status": "found",
    "currency": "UZS",
    "channels": [
      {"channel": "telegram", "channel_label": "Telegram", "status": "found",
       "offer": {"price": 145000, "currency": "UZS", "original_price": 145000, "original_currency": "UZS", "seller_name": "<sotuvchi/kanal nomi>", "product_title": "<postdagi sarlavha>", "matched_variant": "236 ml", "url": "https://t.me/<channel>/<post>", "in_stock": null, "checked_at": "2026-12-22T16:40:30Z"},
       "message": ""},
      {"channel": "instagram", "channel_label": "Instagram", "status": "found",
       "offer": {"price": 150000, "currency": "UZS", "original_price": 150000, "original_currency": "UZS", "seller_name": "<akkaunt nomi>", "product_title": "<postdagi sarlavha>", "matched_variant": "236 ml", "url": "https://www.instagram.com/p/<id>/", "in_stock": null, "checked_at": "2026-12-22T16:40:31Z"},
       "message": ""},
      {"channel": "uzum_market", "channel_label": "Uzum Market", "status": "found",
       "offer": {"price": 139000, "currency": "UZS", "original_price": 139000, "original_currency": "UZS", "seller_name": "<Uzum sotuvchisi>", "product_title": "<kartochka sarlavhasi>", "matched_variant": "236 ml", "url": "https://uzum.uz/uz/product/<slug>", "in_stock": true, "checked_at": "2026-12-22T16:40:29Z"},
       "message": ""},
      {"channel": "independent_store", "channel_label": "Mustaqil internet-do‘kon", "status": "found",
       "offer": {"price": 142000, "currency": "UZS", "original_price": 142000, "original_currency": "UZS", "seller_name": "<do‘kon nomi>", "product_title": "<sahifa sarlavhasi>", "matched_variant": "236 ml", "url": "https://example-shop.uz/product", "in_stock": true, "checked_at": "2026-12-22T16:40:33Z"},
       "message": ""}
    ],
    "best_overall": {"channel": "uzum_market", "price": 139000, "currency": "UZS", "seller_name": "<Uzum sotuvchisi>", "url": "https://uzum.uz/uz/product/<slug>"},
    "message": ""
  },
  "error": null
}
```

> **Ogohlantirish AI agent uchun:** yuqoridagi misolda `example.com`, `<...>` va narx raqamlari faqat **tuzilmani ko‘rsatish uchun** ishlatilgan joy egallovchilar (placeholder). Ular real ma’lumot emas va kodga, fixture’dan tashqari hech qayerga ko‘chirilmaydi.

### 4.2. Misol: qisman topilgan (`partial`)

```json
{
  "id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "status": "partial",
  "progress": 100,
  "input_type": "image",
  "query_text": "",
  "image_url": "/media/scans/2026/12/22/photo.jpg",
  "cached": false,
  "created_at": "2026-12-22T16:50:00Z",
  "updated_at": "2026-12-22T16:51:10Z",
  "finished_at": "2026-12-22T16:51:10Z",
  "identification": {
    "status": "identified", "brand": "<brend>", "name": "<nom>", "category": "makeup",
    "variant": "<ottenka>", "barcode": null, "confidence": 0.82,
    "product_id": "a1b2c3d4-0000-4000-8000-000000000002", "candidates": [], "sources": [], "message": ""
  },
  "ingredients": {
    "status": "found", "summary": "<o‘zbekcha xulosa>", "full_inci_text": "<INCI>",
    "items": [
      {"position": 1, "inci_name": "<manbadan olingan INCI nomi>", "name_uz": null, "function": "<vazifasi>", "benefits": null, "possible_negative_effects": "<ehtimoliy ta’siri>", "source_urls": ["https://example.com/inci"]}
    ], "sources": [{"title": "<sarlavha>", "url": "https://example.com/inci", "domain": "example.com"}], "message": ""
  },
  "reviews": {
    "status": "partial",
    "summary": "<faqat topilgan sharhlarga asoslangan xulosa>",
    "positive": [
      {"text": "<asl matn>", "text_uz": "", "language": "ru", "author": "<muallif>", "author_display": "<muallif>", "rating": null, "review_date": "", "source_url": "https://example.com/r1", "source_name": "example.com"},
      {"text": "<asl matn>", "text_uz": "", "language": "ru", "author": null, "author_display": "Muallif ko‘rsatilmagan", "rating": null, "review_date": "", "source_url": "https://example.com/r2", "source_name": "example.com"}
    ],
    "negative": [],
    "positive_found_count": 2,
    "negative_found_count": 0,
    "sources": [{"title": "<sarlavha>", "url": "https://example.com/r1", "domain": "example.com"}],
    "message": "Ijobiy sharhlardan faqat 2 tasi topildi. Salbiy sharhlar topilmadi."
  },
  "pricing": {
    "status": "partial",
    "currency": "UZS",
    "channels": [
      {"channel": "telegram", "channel_label": "Telegram", "status": "not_found", "offer": null, "message": "Topilmadi: bu mahsulot bo‘yicha Telegram’da tasdiqlangan xarid taklifi topilmadi."},
      {"channel": "instagram", "channel_label": "Instagram", "status": "failed", "offer": null, "message": "Tekshirib bo‘lmadi: Instagram manbalarini yuklashda xatolik yuz berdi."},
      {"channel": "uzum_market", "channel_label": "Uzum Market", "status": "found",
       "offer": {"price": 210000, "currency": "UZS", "original_price": 210000, "original_currency": "UZS", "seller_name": "<sotuvchi>", "product_title": "<sarlavha>", "matched_variant": "<ottenka>", "url": "https://uzum.uz/uz/product/<slug>", "in_stock": true, "checked_at": "2026-12-22T16:51:00Z"},
       "message": ""},
      {"channel": "independent_store", "channel_label": "Mustaqil internet-do‘kon", "status": "found",
       "offer": {"price": 225000, "currency": "UZS", "original_price": 225000, "original_currency": "UZS", "seller_name": "<do‘kon>", "product_title": "<sarlavha>", "matched_variant": "<ottenka>", "url": "https://example-shop.uz/p", "in_stock": true, "checked_at": "2026-12-22T16:51:02Z"},
       "message": ""}
    ],
    "best_overall": {"channel": "uzum_market", "price": 210000, "currency": "UZS", "seller_name": "<sotuvchi>", "url": "https://uzum.uz/uz/product/<slug>"},
    "message": "4 ta kanaldan 2 tasida tasdiqlangan taklif topildi."
  },
  "error": null
}
```

### 4.3. Misol: mahsulot aniqlanmadi (`failed` / `not_identified`)

```json
{
  "id": "0b6f3a52-9d14-4d8e-8a51-6c2e7f1b3a90",
  "status": "failed",
  "progress": 100,
  "input_type": "image",
  "query_text": "",
  "image_url": "/media/scans/2026/12/22/blur.jpg",
  "cached": false,
  "created_at": "2026-12-22T17:00:00Z",
  "updated_at": "2026-12-22T17:00:12Z",
  "finished_at": "2026-12-22T17:00:12Z",
  "identification": {
    "status": "not_identified", "brand": null, "name": null, "category": "unknown",
    "variant": null, "barcode": null, "confidence": 0.2, "product_id": null,
    "candidates": [], "sources": [],
    "message": "Rasmdan mahsulotni aniqlab bo‘lmadi. Mahsulot nomini kiriting yoki aniqroq rasm yuklang."
  },
  "ingredients": {"status": "skipped", "summary": "", "full_inci_text": "", "items": [], "sources": [], "message": "Mahsulot aniqlanmagani uchun tahlil qilinmadi."},
  "reviews": {"status": "skipped", "summary": "", "positive": [], "negative": [], "positive_found_count": 0, "negative_found_count": 0, "sources": [], "message": "Mahsulot aniqlanmagani uchun tahlil qilinmadi."},
  "pricing": {"status": "skipped", "currency": "UZS", "channels": [
      {"channel": "telegram", "channel_label": "Telegram", "status": "not_found", "offer": null, "message": "Mahsulot aniqlanmagani uchun qidirilmadi."},
      {"channel": "instagram", "channel_label": "Instagram", "status": "not_found", "offer": null, "message": "Mahsulot aniqlanmagani uchun qidirilmadi."},
      {"channel": "uzum_market", "channel_label": "Uzum Market", "status": "not_found", "offer": null, "message": "Mahsulot aniqlanmagani uchun qidirilmadi."},
      {"channel": "independent_store", "channel_label": "Mustaqil internet-do‘kon", "status": "not_found", "offer": null, "message": "Mahsulot aniqlanmagani uchun qidirilmadi."}
    ], "best_overall": null, "message": "Mahsulot aniqlanmagani uchun qidirilmadi."},
  "error": {"code": "product_not_identified", "message": "Rasmdan mahsulotni aniqlab bo‘lmadi. Mahsulot nomini kiriting yoki aniqroq rasm yuklang."}
}
```

### 4.4. Misol: noaniq mahsulot (`partial` / `ambiguous`)

`identification` qismi:
```json
{
  "status": "ambiguous",
  "brand": null, "name": null, "category": "skincare", "variant": null, "barcode": null,
  "confidence": 0.55, "product_id": null,
  "candidates": [
    {"brand": "<brend>", "name": "<nom 1>", "variant": "", "category": "skincare"},
    {"brand": "<brend>", "name": "<nom 2>", "variant": "", "category": "skincare"}
  ],
  "sources": [],
  "message": "Bir nechta mos mahsulot topildi. Iltimos, birini tanlang."
}
```
Bunda `status = partial`, modullar `skipped`. Frontend nomzod tugmasini bosganda `POST /api/v1/scans/`ga `query_text = "<brand> <name> <variant>"` yuboradi.

### 4.5. Jarayon davom etayotgan holat
`200` qaytariladi; `identification.status = "pending"`, modullar `"pending"` yoki `"running"`, `finished_at = null`.

## 5. `GET /api/v1/scans/{id}/status/`

```json
{
  "id": "3f0c2a8e-6b1d-4c57-9a0e-2d7f8b4c1e55",
  "status": "fetching_data",
  "progress": 55,
  "is_terminal": false,
  "identification_status": "identified",
  "modules": {"ingredients": "running", "reviews": "found", "pricing": "running"},
  "message": "Ma’lumotlar internetdan izlanmoqda…"
}
```

`is_terminal = true` bo‘lganda frontend polling’ni to‘xtatadi va to‘liq natijani oladi.

`progress` qiymatlari: `pending` 0, `identifying` 15, `fetching_data` 30–70, `analyzing` 85, yakuniy holatlar 100.

## 6. `POST /api/v1/scans/{id}/retry/`
- Tana bo‘sh.
- `failed` yoki `partial` → `202`, javob 3-bo‘limdagi `202` bilan bir xil tuzilmada (shu `id`).
- `pending`/`identifying`/`fetching_data`/`analyzing`/`completed` → `409 conflict`.

## 7. `GET /api/v1/scans/` — tarix

```json
{
  "results": [
    {
      "id": "3f0c2a8e-6b1d-4c57-9a0e-2d7f8b4c1e55",
      "status": "completed",
      "input_type": "text",
      "query_text": "CeraVe Hydrating Cleanser 236 ml",
      "product_title": "CeraVe Hydrating Cleanser 236 ml",
      "created_at": "2026-12-22T16:40:00Z"
    }
  ]
}
```
`product_title` — mahsulot aniqlangan bo‘lsa `"<brand> <name> <variant>"`, aks holda `null`.

## 8. `GET /api/v1/products/{id}/`

```json
{
  "id": "a1b2c3d4-0000-4000-8000-000000000001",
  "product_key": "cerave|hydrating cleanser|236ml",
  "brand": "CeraVe",
  "name": "Hydrating Cleanser",
  "category": "skincare",
  "variant": "236 ml",
  "barcode": null,
  "latest_scan": { "...": "GET /api/v1/scans/{id}/ javobi bilan bir xil tuzilma yoki null" }
}
```

## 9. `GET /api/v1/health/`

```json
{
  "status": "ok",
  "database": "ok",
  "cache": "ok",
  "providers": {"search_primary": true, "search_fallback": false, "llm": true},
  "time": "2026-12-22T16:47:00Z"
}
```
`providers` faqat kalit sozlanganini (`true`/`false`) bildiradi. DB ishlamasa `503` va `"status": "degraded"`.

## 10. Xato konverti

Barcha 4xx/5xx javoblar bir xil formatda:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Rasm yuklang yoki mahsulot nomini kiriting.",
    "details": {"non_field_errors": ["Rasm yuklang yoki mahsulot nomini kiriting."]}
  }
}
```

| HTTP | `code` | Holat |
|------|----------|-------|
| 400 | `validation_error` | Noto‘g‘ri kirish |
| 404 | `not_found` | Skan yoki mahsulot yo‘q |
| 405 | `method_not_allowed` | |
| 409 | `conflict` | Retry mumkin bo‘lmagan holat |
| 413 | `payload_too_large` | Fayl juda katta |
| 429 | `rate_limited` | Limit oshdi |
| 500 | `internal_error` | Kutilmagan xato |

Eslatma: skan **ichidagi** muvaffaqiyatsizlik (mahsulot topilmadi va h.k.) HTTP xatosi emas — `200` va `status = failed`/`partial` bilan qaytariladi.

## 11. `curl` bilan tekshirish

```bash
BASE=http://localhost:8000

curl -s $BASE/api/v1/health/

# matn orqali
curl -s -X POST $BASE/api/v1/scans/ -F "query_text=CeraVe Hydrating Cleanser 236 ml"

# rasm orqali
curl -s -X POST $BASE/api/v1/scans/ -F "image=@./tests/fixtures/images/product.jpg"

# JSON orqali (faqat matn)
curl -s -X POST $BASE/api/v1/scans/ -H "Content-Type: application/json" -d '{"query_text":"Maybelline Fit Me Matte Poreless Foundation"}'

ID=<javobdagi id>
curl -s $BASE/api/v1/scans/$ID/status/
curl -s $BASE/api/v1/scans/$ID/ > /tmp/scan.json
curl -s -X POST $BASE/api/v1/scans/$ID/retry/
curl -s $BASE/api/v1/scans/

# sxema bo‘yicha validatsiya
python - <<'PY'
import json, jsonschema
schema = json.load(open("schemas/scan_response.schema.json"))
data = json.load(open("/tmp/scan.json"))
jsonschema.Draft202012Validator(schema).validate(data)
print("valid")
PY

# bo‘sh so‘rov -> 400
curl -s -o /dev/null -w "%{http_code}\n" -X POST $BASE/api/v1/scans/
```
