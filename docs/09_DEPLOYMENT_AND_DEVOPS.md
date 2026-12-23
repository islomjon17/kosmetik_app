# 09 — Deploy va DevOps

## 1. Muddat va strategiya

Ishlaydigan MVP havolasi **23-dekabr, 20:00 (Asia/Tashkent, UTC+5)** gacha topshirilishi kerak. Bu juda qisqa muddat, shuning uchun:

1. **Asosiy yo‘l — eng tez ishlaydigan variant:** bitta konteyner yoki bitta servis, SQLite, fon thread (Celery eager), WhiteNoise. Bu 15–30 daqiqada Render, Railway, Fly.io yoki VPS’ga chiqariladi.
2. **To‘liq yo‘l — Docker Compose:** Django + Gunicorn + Celery + Redis + PostgreSQL + Nginx. Vaqt qolsa qo‘shiladi.
3. Deploy 23-dekabr kuni ertalabdan kechiktirmay birinchi marta amalga oshiriladi (“deploy early”), keyin tuzatishlar qayta deploy qilinadi. Oxirgi 1 soat faqat tekshiruv va tuzatish uchun qoldiriladi.

## 2. Environment o‘zgaruvchilari

To‘liq izohli namuna: `templates/.env.example`. Asosiy guruhlar:

| Guruh | O‘zgaruvchilar |
|-------|----------------|
| Django | `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` |
| DB | `DATABASE_URL` (`sqlite:///db.sqlite3` yoki `postgres://...`) |
| Celery/Redis | `REDIS_URL`, `CELERY_TASK_ALWAYS_EAGER`, `EAGER_RUNS_INLINE` |
| CORS | `CORS_ALLOWED_ORIGINS` |
| LLM | `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_VISION_MODEL`, `LLM_TIMEOUT_SECONDS` |
| Qidiruv | `SEARCH_PRIMARY`, `SERPER_API_KEY`, `TAVILY_API_KEY` |
| Pipeline | `SCAN_TOTAL_TIMEOUT_SECONDS`, `HTTP_TIMEOUT_SECONDS`, `CACHE_TTL_HOURS`, `PRICE_CACHE_TTL_HOURS`, `IDENTIFY_CONFIDENCE_HIGH`, `IDENTIFY_CONFIDENCE_LOW`, `USD_TO_UZS_RATE`, `PLAYWRIGHT_ENABLED`, `ALLOW_SNIPPET_ONLY_OFFERS` |
| Yuklash | `MAX_UPLOAD_MB` |

Kalitlar faqat hosting panelidagi environment sozlamalarida yoki serverdagi `.env` faylida saqlanadi. `.env` `.gitignore`ga kiritiladi.

## 3. `requirements.txt`

```
Django>=5.1,<5.3
djangorestframework>=3.15
drf-spectacular>=0.27
django-cors-headers>=4.4
django-environ>=0.11
Pillow>=10.4
imagehash>=4.3
celery[redis]>=5.4
redis>=5.0
httpx>=0.27
selectolax>=0.3
trafilatura>=1.12
pydantic>=2.8
psycopg[binary]>=3.2
dj-database-url>=2.2
gunicorn>=22.0
whitenoise>=6.7
jsonschema>=4.23
pytest>=8.3
pytest-django>=4.9
responses>=0.25
# ixtiyoriy:
# playwright>=1.47
```

## 4. Tailwind CSS build

Frontend uslubi faqat Tailwind CSS’da. Production uchun Tailwind CLI bilan statik CSS yaratiladi va WhiteNoise orqali beriladi:

```bash
npm install -D tailwindcss@3
npm run css:build     # static/css/input.css -> static/css/app.css
python manage.py collectstatic --noinput
```

Node.js bo‘lmagan muhitda Tailwind CLI’ning standalone binar fayli ishlatilishi mumkin. Play CDN faqat vaqtinchalik zaxira; u production uchun tavsiya etilmaydi.

## 5. `Dockerfile`

```dockerfile
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY package.json tailwind.config.js ./
RUN npm install

COPY . .
RUN npm run css:build && python manage.py collectstatic --noinput

EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn config.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers 2 --timeout 180"]
```

## 6. `docker-compose.yml` (to‘liq yo‘l)

```yaml
services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_DB: remagnit
      POSTGRES_USER: remagnit
      POSTGRES_PASSWORD: remagnit
    volumes: ["pgdata:/var/lib/postgresql/data"]

  redis:
    image: redis:7-alpine

  web:
    build: .
    env_file: .env
    environment:
      DATABASE_URL: postgres://remagnit:remagnit@db:5432/remagnit
      REDIS_URL: redis://redis:6379/0
      CELERY_TASK_ALWAYS_EAGER: "False"
    volumes: ["media:/app/media"]
    depends_on: [db, redis]

  worker:
    build: .
    command: celery -A config worker -l info --concurrency 2
    env_file: .env
    environment:
      DATABASE_URL: postgres://remagnit:remagnit@db:5432/remagnit
      REDIS_URL: redis://redis:6379/0
      CELERY_TASK_ALWAYS_EAGER: "False"
    volumes: ["media:/app/media"]
    depends_on: [db, redis]

  nginx:
    image: nginx:1.27-alpine
    ports: ["80:80"]
    volumes:
      - ./deploy/nginx.conf:/etc/nginx/conf.d/default.conf:ro
      - media:/app/media:ro
    depends_on: [web]

volumes:
  pgdata:
  media:
```

`deploy/nginx.conf`:
```nginx
server {
    listen 80;
    client_max_body_size 10m;
    location /media/ { alias /app/media/; }
    location / {
        proxy_pass http://web:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 180s;
    }
}
```

Statik fayllar (jumladan `static/css/app.css`) WhiteNoise orqali Django’dan beriladi.

**Frontend va API:** standart holatda ikkalasi bir origin’da (Django HTML qobiqni ham, `/api/v1/`ni ham beradi), shuning uchun CORS kerak emas. Frontend alohida domenga chiqarilsa, `CORS_ALLOWED_ORIGINS`ga o‘sha domen qo‘shiladi va frontend’da `window.REMAGNIT_API_BASE` o‘rnatiladi.

## 7. Tez bitta servisli deploy (SQLite + fon thread)

```bash
# .env
DATABASE_URL=sqlite:///db.sqlite3
CELERY_TASK_ALWAYS_EAGER=True
EAGER_RUNS_INLINE=False
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=<domen>
```

Render/Railway uchun start buyrug‘i:
```bash
npm run css:build && python manage.py collectstatic --noinput && python manage.py migrate --noinput && gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 180
```

Cheklovlar: SQLite fayli vaqtinchalik diskda bo‘lsa, qayta deploy’da tarix yo‘qoladi — MVP uchun qabul qilinadi. Bitta worker va bir nechta thread ishlatiladi, chunki fon thread’lar jarayon ichida ishlaydi.

## 8. HTTPS va domen
Hosting platformasi HTTPS’ni o‘zi beradi. VPS’da Nginx + Certbot ishlatiladi. Topshiriladigan havola `https://` bo‘lishi kerak.

## 9. Logging
- Django `LOGGING`: stdout’ga JSON yoki oddiy format, daraja `INFO`.
- Har bir tashqi chaqiruv: provayder, URL domeni, status, davomiylik.
- `PipelineStepLog` DB’da saqlanadi va admin orqali ko‘riladi.
- Loglarda API kalitlari va to‘liq so‘rov sarlavhalari yozilmaydi.

## 10. Deploy’dan keyingi tekshiruv
```bash
curl -s https://<domen>/api/v1/health/
curl -s -X POST https://<domen>/api/v1/scans/ -F "query_text=CeraVe Hydrating Cleanser 236 ml"
curl -sI https://<domen>/static/css/app.css
```
Brauzerda `https://<domen>/` ochiladi, rasm va matn bilan skan qilinadi, natija sahifasi Network panelida tekshiriladi.
