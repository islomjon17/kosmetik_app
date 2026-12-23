# Serverda ishga tushirish

ReMagnit ikki qismga bo‘lingan:

| Qism | Papka | Hosting | Nima beradi |
|------|-------|---------|-------------|
| Backend | `back_end/` | Render **Web Service** | Django REST API, `/api/v1/` |
| Frontend | `frontend/` | Netlify | Statik sahifalar, Tailwind CSS |

Render Background Worker pullik. Shu sababli alohida Celery/Redis worker yo‘q. Skan `CELERY_TASK_ALWAYS_EAGER=True` bilan web jarayonining ichidagi fon thread’da bajariladi. API darhol `202` qaytaradi.

## 1. GitHub

1. Repoda `.env`, `db.sqlite3`, `media/` va `node_modules/` yo‘qligini tekshiring. Ular `.gitignore`da.
2. GitHub’da yangi bo‘sh repository yarating.
3. Loyiha ildizidan:

```bash
git init -b main
git add .
git status
git commit -m "Prepare ReMagnit for Render and Netlify"
git remote add origin https://github.com/<user>/<repo>.git
git push -u origin main
```

`git status`da kalit yoki `.env` ko‘rinsa, commit qilmang.

## 2. Render — backend (faqat Web Service)

1. [Render](https://render.com) → **New** → **Web Service**.
2. GitHub reposini ulang.
3. Sozlamalar:

| Maydon | Qiymat |
|--------|--------|
| Root Directory | `back_end` |
| Runtime | Python 3.12.7 |
| Build Command | `./build.sh` |
| Start Command | `gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 180` |
| Health Check Path | `/api/v1/health/` |
| Instance type | Free Web Service. Background Worker qo‘shilmaydi. |

4. Environment:

| O‘zgaruvchi | Qiymat |
|-------------|--------|
| `DJANGO_DEBUG` | `False` |
| `DJANGO_SECRET_KEY` | uzun tasodifiy satr |
| `DJANGO_ALLOWED_HOSTS` | `.onrender.com` |
| `CELERY_TASK_ALWAYS_EAGER` | `True` |
| `EAGER_RUNS_INLINE` | `False` |
| `DATABASE_URL` | `sqlite:///db.sqlite3` |
| `FRONTEND_URL` | Netlify manzili, masalan `https://remagnit.netlify.app` |
| `LLM_BASE_URL` | OpenAI-mos API. OpenAI: `https://api.openai.com/v1`. Gemini: `https://generativelanguage.googleapis.com/v1beta/openai` |
| `LLM_API_KEY` | kalit |
| `LLM_MODEL` | model nomi |
| `LLM_VISION_MODEL` | vision model |
| `SERPER_API_KEY` | qidiruv kaliti |
| `TAVILY_API_KEY` | zaxira qidiruv, ixtiyoriy |
| `SEARCH_PRIMARY` | `serper` yoki `tavily` |
| `LENS_PROVIDER` | `auto`, `serpapi`, `serper` yoki `none` |
| `SERPAPI_API_KEY` | Google Lens uchun, ixtiyoriy lekin lokalda eng qulayi |
| `PUBLIC_MEDIA_BASE_URL` | Serper Lens uchun ommaviy HTTPS API manzili |
| `IMGBB_API_KEY` | public URL bo‘lmasa vaqtincha rasm yuklash, ixtiyoriy |
| `LENS_TIMEOUT_SECONDS` | `20` |
| `SEARCH_MAX_QUERIES_PER_MODULE` | `6` |

5. Deploy. Ochiq API: `https://<service>.onrender.com/api/v1/health/` — `200` va `"status": "ok"`.

Gemini uchun `/v1beta/interactions` emas, `/v1beta/openai` ishlatiladi. Qiymat atrofida qo‘shtirnoq qoldirmang.

## 3. Netlify — frontend

1. [Netlify](https://app.netlify.com) → **Add new site** → **Import from Git**.
2. Base directory: `frontend`. Build `npm run build`, publish `dist`.
3. Environment:

| O‘zgaruvchi | Qiymat |
|-------------|--------|
| `API_BASE_URL` | Render manzili, masalan `https://remagnit-api.onrender.com` |

Oxirida `/` bo‘lmasin. Build `frontend/dist/config.js` ni shu qiymat bilan yozadi. Bu o‘zgaruvchi bo‘lmasa Netlify build to‘xtaydi.

4. Deploy. Sayt: `https://<site>.netlify.app/`.
5. `/scans/<uuid>/` yo‘li `scan.html` ga tushadi (`_redirects`).

Netlify preview domenlari (`*.netlify.app`) backend CORS regex’ida ruxsat etilgan. Boshqa domen bo‘lsa, Render’da `FRONTEND_URL` va `CORS_ALLOWED_ORIGINS` ga qo‘shing.

## 4. Ulanish tartibi

1. Avval Render deploy bo‘lsin va health `200` qaytarsin.
2. Netlify’da `API_BASE_URL` ni shu Render URL qilib, frontendni qayta deploy qiling.
3. Render’da `CORS_ALLOWED_ORIGINS` va `CSRF_TRUSTED_ORIGINS` ga Netlify URL ni qo‘ying.
4. Brauzerda mahsulot nomini yuboring. Network panelida so‘rovlar faqat `https://<render>/api/v1/...` ga ketishi kerak.

## 5. Lokal tekshiruv

```bash
cd back_end
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python manage.py migrate
python manage.py runserver 127.0.0.1:8000
```

Boshqa terminal:

```bash
cd front_end
npm install
npm run css:build
python serve.py
```

Brauzer: http://127.0.0.1:8080/  
API: http://127.0.0.1:8000/api/v1/health/

`front_end/js/config.js` lokalda `http://127.0.0.1:8000` ga qaraydi.

## 6. Cheklovlar

- SQLite Render diskida vaqtinchalik. Servis qayta ishga tushsa, eski skanlar yo‘qolishi mumkin.
- Free web service uxlaganda yangi skan bir necha soniya kechikadi.
- Skan shu web jarayonida bajariladi. Alohida worker kerak emas.
- Kalitlar faqat hosting environment’da. Repoga yozilmaydi.
