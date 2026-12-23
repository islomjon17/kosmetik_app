# 08 — Testlash, QA va tekshiruv

## 1. Maqsad
Testlar ikki narsani kafolatlaydi: API kontrakti to‘g‘ri ishlashi va tizim **hech qanday ma’lumotni to‘qib chiqarmasligi**. Tashqi xizmatlar (qidiruv, sahifalar, LLM) testlarda mock qilinadi; bu mock’lar faqat `tests/` ichida yashaydi va production kodga kirmaydi.

## 2. Vositalar va sozlash
```
pytest
pytest-django
responses        # yoki respx (httpx uchun)
jsonschema
```

`pytest.ini`:
```ini
[pytest]
DJANGO_SETTINGS_MODULE = config.settings
python_files = tests.py test_*.py
```

Testlarda `CELERY_TASK_ALWAYS_EAGER=True` va `EAGER_RUNS_INLINE=True` — vazifa testda sinxron bajariladi.

## 3. Test turlari

### 3.1. API testlari (`tests/test_api_scans.py`)
| Test | Kutilgan natija |
|------|-----------------|
| `POST /api/v1/scans/` matn bilan | `202`, `id`, `status_url` |
| Rasm bilan | `202` |
| Bo‘sh so‘rov | `400`, `error.code = validation_error` |
| Matn fayl “rasm” sifatida | `400` |
| 8 MB dan katta rasm | `400` yoki `413` |
| Mavjud bo‘lmagan `id` | `404`, `error.code = not_found` |
| `GET /status/` | `status`, `progress`, `is_terminal`, `modules` |
| `retry` `completed` skanda | `409` |
| 11-chi yaratish so‘rovi bir daqiqada | `429` |

### 3.2. Kontrakt testlari (`tests/test_contract.py`)
- Har bir yakuniy holat (`completed`, `partial`, `failed`, `ambiguous`) uchun `GET /api/v1/scans/{id}/` javobi `schemas/scan_response.schema.json` bo‘yicha validatsiya qilinadi.
- `pricing.channels` doim 4 ta va tartibi `telegram`, `instagram`, `uzum_market`, `independent_store`.

### 3.3. Anti-hallucination testlari (`tests/test_verification.py`)
| Test | Kutilgan natija |
|------|-----------------|
| LLM manba matnida yo‘q ingredient qaytaradi | Ingredient o‘chiriladi |
| LLM manbada yo‘q sharh matni qaytaradi | Sharh o‘chiriladi |
| LLM ko‘rmagan URL qaytaradi | Element rad etiladi |
| Sharh muallifi sahifada yo‘q | `author = null`, `author_display = "Muallif ko‘rsatilmagan"` |
| Sahifada narx yo‘q, LLM narx qaytaradi | Taklif rad etiladi |
| 236 ml so‘ralgan, taklif 473 ml | `variant_mismatch`, rad etiladi |
| To‘plam (“набор”) taklifi | Rad etiladi |
| `uzum_market` kanalida `t.me` havolasi | Rad etiladi |
| Faqat 1 ta salbiy sharh bor | `negative` uzunligi 1, `status = partial`, xabarda “faqat 1 tasi” |
| Barcha kanallar bo‘sh | 4 ta `not_found`, `best_overall = null`, hech qanday narx yo‘q |
| LLM 5 ta ijobiy sharh qaytaradi | Ko‘pi bilan 3 ta |

### 3.4. Pipeline testlari
- `identification`: confidence chegaralari, `out_of_scope`, `ambiguous`.
- `normalize`: `product_key` bir xil mahsulotning turli yozilishlari uchun bir xil.
- Narx parse: `145 000 so‘m`, `145.000 сум`, `145000 UZS` → `145000`.
- Qidiruv fallback: asosiy provayder 429 → zaxira chaqiriladi.

### 3.5. Frontend tekshiruvi
```bash
# shablonlarda natija ma’lumoti render qilinmasligi
grep -rnE "\{\{\s*(scan|product|ingredients|reviews|pricing)\." templates/web/ && echo "FAIL" || echo "OK"
# boshqa CSS framework yo‘qligi
grep -rniE "bootstrap|bulma|materialize|foundation\.css" templates/ static/ package.json && echo "FAIL" || echo "OK"
# frontend API orqali ishlashi
grep -rn "/api/v1" static/js/
```
Qo‘lda: brauzer DevTools → Network; natija sahifasida ma’lumot faqat `/api/v1/scans/...` javoblaridan kelishini tekshirish.

## 4. Real mahsulot test keyslari (qo‘lda, jonli internet bilan)

Kutilgan natijalar oldindan belgilanmaydi — internetdagi holat o‘zgaradi. Tekshiriladigan narsa: **har bir ko‘rsatilgan fakt manbada bormi** va **topilmagani ochiq ko‘rsatilganmi**.

| № | Kirish | Turi | Nimani tekshirish |
|---|--------|------|-------------------|
| 1 | `CeraVe Hydrating Cleanser 236 ml` | skincare, matn | Tarkib manbadan; hajm mosligi narxlarda |
| 2 | `The Ordinary Niacinamide 10% + Zinc 1% 30ml` | skincare, matn | 30 ml va 60 ml aralashmasligi |
| 3 | `La Roche-Posay Effaclar Duo+ 40 ml` | skincare, matn | Ruscha manbalar bilan ishlash |
| 4 | `COSRX Advanced Snail 96 Mucin Power Essence` | skincare, matn | Sharhlar soni va mualliflar |
| 5 | `Maybelline Fit Me Matte + Poreless Foundation` | makeup, matn | Ottenka ko‘rsatilmagan holat |
| 6 | Mashhur pomada rasmi | makeup, rasm | Rasm orqali aniqlash |
| 7 | Uzum Market mahsulot sahifasi skrinshoti | skrinshot | Skrinshotdagi matndan aniqlash |
| 8 | `garnier` (faqat brend) | noaniq | `ambiguous` va nomzodlar |
| 9 | Telefon rasmi | kosmetika emas | `out_of_scope` |
| 10 | Xira, mahsulotsiz rasm | aniqlanmaydi | `not_identified` |
| 11 | `Chanel N°5 Eau de Parfum` | parfyum | `out_of_scope` (skincare/makeup emas) |
| 12 | Juda kam tarqalgan yoki mahalliy brend | kam ma’lumot | Halol `not_found`/`partial` |

Har bir keys uchun jadval to‘ldiriladi:

| № | Aniqlash | Tarkib (status, manba ochildimi) | Sharhlar (ijobiy/salbiy soni, manbalar) | Narxlar (4 kanal holati) | To‘qilgan ma’lumot bormi | Vaqt (s) |
|---|----------|----------------------------------|----------------------------------------|---------------------------|--------------------------|----------|

## 5. Demo oldidan QA checklist
- [ ] `pytest -q` to‘liq o‘tadi.
- [ ] Barcha kontrakt testlari `schemas/scan_response.schema.json` bo‘yicha o‘tadi.
- [ ] 4-bo‘limdagi 12 ta keys o‘tkazildi va jadval to‘ldirildi.
- [ ] Har bir ko‘rsatilgan manba havolasi ochiladi va unda tegishli ma’lumot bor (tasodifiy 10 ta havola qo‘lda tekshiriladi).
- [ ] “Topilmadi” holatlari UI’da ko‘rinadi; bo‘sh joylar to‘ldirilmagan.
- [ ] Production kodda mock/fake natija yo‘q.
- [ ] Frontend faqat REST API’dan ma’lumot oladi.
- [ ] Uslub faqat Tailwind CSS; `static/css/app.css` build qilingan.
- [ ] Mobil ekranda ko‘rinish tekshirildi.
- [ ] `/api/v1/health/` `200`.
- [ ] Deploy qilingan URL tashqi tarmoqdan ochiladi.
- [ ] Kalitlar repoda yo‘q (`git grep -nE "sk-|SERPER_API_KEY=" -- ':!.env.example'` bo‘sh).
