# 10 — AI agent uchun bajarish rejasi

Bu reja AI coding agent uchun yozilgan. Bosqichlar tartib bilan bajariladi. Har bir bosqich oxirida tekshiruv buyruqlari ishga tushiriladi; ular muvaffaqiyatli bo‘lmaguncha keyingi bosqichga o‘tilmaydi.

## 1. Vaqt cheklovi

Topshirish muddati: **23-dekabr, 20:00 (Asia/Tashkent)**. Tavsiya etilgan taqsimot (boshlanish vaqtiga qarab siqiladi):

| Bosqich | Taxminiy vaqt |
|---------|---------------|
| Phase 0–1 | 1 soat |
| Phase 2–3 | 3 soat |
| Phase 4–5 | 4 soat |
| Phase 6 | 2 soat |
| Phase 7 (deploy + QA) | 2 soat, muddatdan kamida 2 soat oldin yakunlash |

**Qoida:** birinchi ishlaydigan versiya (matn → aniqlash → 3 blok, oddiy UI) imkon qadar erta deploy qilinadi; keyin sifat oshiriladi.

## 2. Umumiy qoidalar
- Har bir bosqichda `AGENTS.md`dagi R1–R7 va R5a qoidalariga amal qilinadi.
- Tashqi xizmat ishlamasa, 11-bo‘limdagi fallback qo‘llanadi; hech qachon mock ma’lumot bilan almashtirilmaydi.
- Har bosqich oxirida qisqa hisobot: nima qilindi, qaysi buyruqlar o‘tdi, qanday muammo qoldi.

## 3. Phase 0 — Tayyorgarlik
**Natijalar:**
- Repo tuzilmasi (`docs/03_BACKEND_DJANGO_DRF_SPEC.md`, 1-bo‘lim).
- `requirements.txt`, `.env.example`, `.gitignore`, `schemas/scan_response.schema.json`.
- `AGENTS.md` repo ildizida.

**Tekshiruv:**
```bash
python --version            # 3.12.x
pip install -r requirements.txt
ls AGENTS.md docs schemas .env.example
```

## 4. Phase 1 — Django skeleti, modellar, health
**Natijalar:**
- `config/`, `apps/core`, `apps/scans`, `apps/catalog`, `apps/pipeline`, `apps/web`.
- Barcha modellar va migratsiyalar.
- `GET /api/v1/health/`.
- `django-cors-headers` sozlamalari.

**Tekshiruv:**
```bash
python manage.py check
python manage.py makemigrations
python manage.py migrate
curl -s http://localhost:8000/api/v1/health/
```

## 5. Phase 2 — Scans API
**Natijalar:**
- `POST /api/v1/scans/`, `GET /api/v1/scans/`, `GET /api/v1/scans/{id}/`, `GET /api/v1/scans/{id}/status/`, `POST /api/v1/scans/{id}/retry/`, `GET /api/v1/products/{id}/`.
- Fayl validatsiyasi, throttling, yagona xato konverti.
- Celery task va `dispatch_scan` (eager rejimda fon thread).
- Bu bosqichda pipeline hali natija yaratmaydi: skan `pending`dan keyin aniqlash bosqichiga o‘tadi va haqiqiy servislar ulanmaguncha `failed` + `error.code = "pipeline_not_configured"` bo‘ladi. Bu vaqtinchalik ishlab chiqish holati; Phase 5 oxirida bu kod endi uchramasligi kerak. **Soxta natija qaytarilmaydi.**

**Tekshiruv:**
```bash
pytest -q tests/test_api_scans.py
curl -s -X POST http://localhost:8000/api/v1/scans/ -F "query_text=CeraVe Hydrating Cleanser 236 ml"
```

## 6. Phase 3 — Aniqlash va umumiy servislar
**Natijalar:**
- `search_providers.py`, `fetcher.py`, `llm_client.py`, `normalize.py`.
- `identification.py`: rasm/skrinshot (Vision), matn, `out_of_scope`, `ambiguous`.

**Tekshiruv:**
```bash
pytest -q tests/test_identification.py tests/test_normalize.py
python manage.py shell -c "from apps.pipeline.services.identification import identify_text; print(identify_text('CeraVe Hydrating Cleanser 236 ml'))"
```
Jonli tekshiruv faqat kalitlar mavjud bo‘lsa bajariladi.

## 7. Phase 4 — Tarkib va sharhlar
**Natijalar:**
- `ingredients.py`: manbalarni topish, INCI ajratish, o‘zbekcha tahlil.
- `reviews.py`: izlash, ajratish, deduplikatsiya, 3+3 tanlash, xulosa.
- `verification.py`: URL, ingredient va iqtibos tekshiruvi.

**Tekshiruv:**
```bash
pytest -q tests/test_ingredients.py tests/test_reviews.py tests/test_verification.py
```

## 8. Phase 5 — Narxlar va orkestrator
**Natijalar:**
- `pricing.py`: 4 kanal (`telegram`, `instagram`, `uzum_market`, `independent_store`), variant mosligi, UZS, eng manfaatli taklif.
- `orchestrator.py`: holatlar, parallel modullar, timeout, kesh, yakuniy status.
- Har bir skan uchun 4 ta `PriceOffer`.

**Tekshiruv:**
```bash
pytest -q
python - <<'PY'
import json, jsonschema
jsonschema.Draft202012Validator.check_schema(json.load(open("schemas/scan_response.schema.json")))
print("schema ok")
PY
```

## 9. Phase 6 — Web frontend (REST API + Tailwind CSS)
**Natijalar:**
- `templates/web/base.html`, `index.html`, `scan_detail.html` — faqat HTML qobiq.
- Tailwind CLI sozlamasi va `static/css/app.css`.
- `static/js/api.js`, `index.js`, `scan_detail.js` — barcha ma’lumot `/api/v1/`dan `fetch` orqali.
- Loading, partial, not_found, failed, ambiguous holatlari; oxirgi skanlar tarixi.

**Tekshiruv:**
```bash
npm run css:build && test -s static/css/app.css && echo "tailwind ok"
grep -rnE "\{\{\s*(scan|product|ingredients|reviews|pricing)\." templates/web/ && echo "FAIL: server-side render" || echo "OK"
grep -rniE "bootstrap|bulma|materialize" templates/ static/ package.json && echo "FAIL: boshqa CSS" || echo "OK"
grep -rn "/api/v1" static/js/
```

## 10. Phase 7 — Testlar, QA, deploy
**Natijalar:**
- To‘liq test to‘plami, kontrakt testlari.
- `docs/08_TESTING_QA_AND_VERIFICATION.md`dagi 12 ta real keys o‘tkazilgan.
- Deploy: 09-hujjatdagi tez yo‘l; ochiq HTTPS URL.
- Loyiha `README.md`.

**Tekshiruv:**
```bash
python manage.py check --deploy || true
pytest -q
curl -s https://<domen>/api/v1/health/
```

## 11. Fallback strategiyalari

| Muammo | Fallback |
|--------|----------|
| Serper 429/xato | Tavily’ga o‘tish |
| Ikkala qidiruv ham ishlamasa | Modul `failed`; “Tekshirib bo‘lmadi” |
| LLM 429 | Backoff bilan 2 urinish; keyin bosqich `failed` |
| Vision model yo‘q | Rasm orqali aniqlash `failed`; foydalanuvchiga nom kiritish taklif qilinadi |
| Uzum sahifasi JS talab qiladi | Playwright (agar o‘rnatilgan bo‘lsa); aks holda qidiruv natijasi sahifasi, keyin `not_found`/`failed` |
| Instagram login talab qiladi | Halol `not_found` yoki `failed` |
| Redis yo‘q | `CELERY_TASK_ALWAYS_EAGER=True` + fon thread |
| PostgreSQL yo‘q | SQLite |
| Node.js yo‘q | Tailwind standalone CLI; oxirgi chora — Play CDN |
| Vaqt yetishmayapti | Avval matn kiritish + 3 blok + Tailwind UI + deploy; keyin rasm, retry, tarix, kesh |

## 12. Yakuniy topshirish checklist
- [ ] `AGENTS.md` Definition of Done bandlari bajarilgan.
- [ ] Uchta blok jonli internet bilan ishlaydi.
- [ ] Hech qanday to‘qilgan ma’lumot yo‘q; topilmaganlar ochiq ko‘rsatilgan.
- [ ] Frontend faqat REST API’ga ulangan va Tailwind CSS bilan uslublangan.
- [ ] API javoblari sxemaga mos.
- [ ] MVP ochiq HTTPS URL’da ishlaydi.
- [ ] Havola 23-dekabr 20:00 (Asia/Tashkent) gacha topshirishga tayyor.
