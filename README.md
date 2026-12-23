# ReMagnit

Skincare va makeup mahsulotlari skaneri. Backend Render’da, frontend Netlify’da ishlaydi.

```
back_end/     Django REST API
frontend/     Netlify uchun HTML + Vanilla JS + Tailwind CSS
front_end/    lokal statik UI
docs/         hujjatlar
```

Kalitlar va `.env` repoga yozilmaydi. `.gitignore` da `.env`, `db.sqlite3`, `media/`, `node_modules/` bor.

## Lokal

```bash
cd back_end
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python manage.py migrate
python manage.py runserver 127.0.0.1:8000
```

```bash
cd frontend
npm install
npm run build
```

Lokal API: `frontend/src/config.js` dagi `http://127.0.0.1:8000`.  
Health: http://127.0.0.1:8000/api/v1/health/

## Deploy

1. Kodni GitHub’ga `.env` siz yuboring.
2. Render’da backendni ko‘taring: Blueprint yoki Web Service, Root Directory `back_end`, build `./build.sh`. Env kalitlarni kiriting va `https://<backend>.onrender.com` ni oling.
3. Netlify’da `Base directory: frontend`, build `npm run build`, publish `dist`. `API_BASE_URL` ga Render havolasini yozing va `https://<frontend>.netlify.app` ni oling.
4. Shu Netlify havolasini Render’dagi `CORS_ALLOWED_ORIGINS` va `CSRF_TRUSTED_ORIGINS` ga qo‘ying.

### Render env

| O‘zgaruvchi | Qayerga |
|-------------|---------|
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_VISION_MODEL` | Render |
| `SEARCH_PRIMARY`, `SERPER_API_KEY`, `TAVILY_API_KEY` | Render |
| `SERPAPI_API_KEY`, `IMGBB_API_KEY` | Render |
| `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS` | Render, Netlify URL |
| `DJANGO_DEBUG=False`, `CELERY_TASK_ALWAYS_EAGER=True`, `EAGER_RUNS_INLINE=False` | Render |
| `LENS_PROVIDER=auto`, `SCAN_TOTAL_TIMEOUT_SECONDS=120` | Render |
| `DJANGO_SECRET_KEY` | Render o‘zi yaratadi |
| `DATABASE_URL` | Postgres URL yoki `sqlite:///db.sqlite3` |

### Netlify env

| O‘zgaruvchi | Qiymat |
|-------------|--------|
| `API_BASE_URL` | `https://<backend>.onrender.com` |

Batafsil: [docs/server.md](docs/server.md).
