# 05 — Ma’lumot pipeline’i, qidiruv va anti-hallucination tekshiruvi

Bu hujjat ReMagnit’ning yadrosini belgilaydi: mahsulotni aniqlash, internetdan tarkib, sharh va narxlarni topish hamda har bir natijani haqiqiy manba bilan tekshirish.

## 1. Asosiy tamoyil: “avval yukla, keyin ajrat”

```
qidiruv (Search API) → nomzod URL’lar → sahifani yuklash (HTTP) → matnni ajratish → LLM faqat shu matndan extract qiladi → Verification Gate → DB
```

- LLM’ga **hech qachon** “bu mahsulot tarkibini ayt” yoki “narxini ayt” deb so‘ralmaydi. Unga faqat yuklangan matn beriladi va “faqat shu matnda bor narsani ajrat” deyiladi.
- Qidiruv API qaytargan `snippet` manba matni hisoblanadi, lekin narx yoki sharh uchun sahifaning o‘zi yuklanishi shart (snippet eskirgan yoki kesilgan bo‘lishi mumkin). Istisno: sahifani yuklab bo‘lmasa va snippet’da narx, sotuvchi va URL aniq bo‘lsa — bu holat `PipelineStepLog`’da belgilanadi va UI’da “qidiruv natijasi asosida” deb ko‘rsatiladi. MVP’da bu istisnoni o‘chirish tavsiya etiladi (`ALLOW_SNIPPET_ONLY_OFFERS=False`).
- Har bir yuklangan sahifa matni skan davomida xotirada saqlanadi (`FetchedPage(url, final_url, status, text, fetched_at)`) va tekshiruvda ishlatiladi.

## 2. Umumiy komponentlar

### 2.1. Qidiruv provayderlari (`search_providers.py`)
```python
class SearchResult(BaseModel):
    title: str
    url: str
    snippet: str = ""
    source: str = ""      # provayder nomi

class SearchProvider(Protocol):
    def search(self, query: str, *, lang: str = "en", num: int = 10) -> list[SearchResult]: ...
```
- `SerperProvider` — `POST https://google.serper.dev/search`, header `X-API-KEY`.
- `TavilyProvider` — `POST https://api.tavily.com/search`.
- `FallbackSearch`: asosiy provayder xato bersa (401/403/429/5xx/timeout), zaxiraga o‘tadi. Ikkalasi ham ishlamasa, modul `failed`.
- Google Programmable Search (CSE) muqobil provayder sifatida qo‘shilishi mumkin.

### 2.2. Yuklovchi (`fetcher.py`)
- `httpx.Client(timeout=HTTP_TIMEOUT_SECONDS, follow_redirects=True, headers={"User-Agent": SCRAPER_USER_AGENT})`.
- HTML’dan asosiy matn: `trafilatura.extract`; ishlamasa `selectolax` bilan barcha ko‘rinadigan matn.
- JSON-LD (`<script type="application/ld+json">`) va OpenGraph meta teglari alohida ajratiladi — narx, nom, sharhlar uchun ishonchli tuzilmali manba.
- 403/429 yoki JS’siz bo‘sh sahifa bo‘lsa va `PLAYWRIGHT_ENABLED=True` bo‘lsa, Playwright bilan bir marta urinish.
- Maksimal sahifa hajmi 5 MB; undan kattasi kesiladi.
- Login, captcha yoki to‘lov devori ortidagi sahifalar chetlab o‘tiladi.

## 3. 1-bosqich — Mahsulotni aniqlash (`identification.py`)

### 3.1. Rasm yoki skrinshot
1. Rasmni normallashtirish (EXIF burilishi, ≤1600 px).
2. Vision LLM’ga rasm va 06-hujjatdagi `IDENTIFY_IMAGE` prompt’i yuboriladi. Model qaytaradi: `brand`, `name`, `category`, `variant`, `barcode`, `visible_text`, `is_cosmetic`, `confidence`, `candidates`.
3. Skrinshotda mahsulot nomi matn ko‘rinishida bo‘lishi mumkin (do‘kon sahifasi). `visible_text` OCR natijasi sifatida saqlanadi va tekshiruvda ishlatiladi.
4. Shtrix-kod ko‘rinsa va o‘qilsa, Open Beauty Facts API orqali tekshiriladi: `GET https://world.openbeautyfacts.org/api/v2/product/{barcode}.json`.

### 3.2. Matn
1. `query_text` normalizatsiya qilinadi (bo‘shliq, registr).
2. LLM’ga `IDENTIFY_TEXT` prompt’i bilan faqat foydalanuvchi matni beriladi; model matnni tuzilmaga ajratadi. Model matnda yo‘q brendni “eslab” qo‘shmasligi kerak.
3. Natija qidiruv bilan tasdiqlanadi: `"<brand> <name>"` so‘rovi bo‘yicha kamida bitta natija sarlavhasida brend va nomning asosiy so‘zlari bo‘lishi kerak.

### 3.3. Qaror qoidalari
| Shart | `identification.status` |
|-------|---------------------------|
| `is_cosmetic = false` | `out_of_scope` |
| Kosmetika, lekin `category = other` (parfyum, soch bo‘yog‘i va h.k.) | `out_of_scope` |
| `confidence >= 0.75` va brend + nom bor | `identified` |
| `0.45 <= confidence < 0.75` yoki bir nechta teng nomzod | `ambiguous` (nomzodlar bilan) |
| `confidence < 0.45` yoki brend ham, nom ham yo‘q | `not_identified` |
| Vision/LLM xizmati xatosi | `failed` |

Chegaralar env orqali sozlanadi: `IDENTIFY_CONFIDENCE_HIGH=0.75`, `IDENTIFY_CONFIDENCE_LOW=0.45`.

## 4. 2-bosqich — Tarkib manbalari (`ingredients.py`)

### 4.1. Manbalar ustuvorligi
1. Brendning rasmiy sayti (mahsulot sahifasi).
2. INCIdecoder (`incidecoder.com`).
3. Open Beauty Facts (`world.openbeautyfacts.org`, API yoki sahifa).
4. COSDNA (`cosdna.com`), SkinSort (`skinsort.com`).
5. Yirik retailer sahifalari (Sephora, Ulta, Lookfantastic va h.k.) — “Ingredients” bo‘limi.

### 4.2. So‘rovlar
```
"<brand> <name> ingredients"
"<brand> <name> INCI"
site:incidecoder.com <brand> <name>
site:skinsort.com <brand> <name>
"<brand> <name> состав"
"<brand> <name> tarkibi"
```

### 4.3. Ajratish
- Sahifadan INCI ro‘yxati ajratiladi: vergul bilan ajratilgan ingredientlar ketma-ketligi. JSON-LD yoki maxsus blok bo‘lsa, o‘sha ishlatiladi.
- LLM’ga sahifa matni va `EXTRACT_INGREDIENTS` prompt’i beriladi; u faqat matndagi ro‘yxatni qaytaradi.
- Ikki mustaqil manba ro‘yxati topilsa, ular solishtiriladi. Katta farq bo‘lsa (Jaccard < 0.5), ustuvor manba olinadi va `message`da “Manbalar o‘rtasida farq bor” deb belgilanadi.

### 4.4. Tahlil
- Har bir **manbadan olingan** ingredient uchun vazifasi, foydasi va ehtimoliy salbiy ta’siri sodda o‘zbek tilida yoziladi (`EXPLAIN_INGREDIENTS`).
- Tushuntirish manbai: o‘sha tarkib sahifasidagi ingredient tavsifi (INCIdecoder, SkinSort kabi saytlar har bir ingredientni izohlaydi). Agar sahifada izoh bo‘lmasa, LLM umumiy kosmetik bilim asosida qisqa, ehtiyotkor izoh berishi mumkin, lekin **yangi ingredient qo‘sha olmaydi** va tibbiy da’vo qilmaydi.
- Ingredientlar soni ko‘p bo‘lsa, ro‘yxatdagi dastlabki 25 tasi batafsil tahlil qilinadi, qolganlari faqat nomi bilan ko‘rsatiladi (MVP tezligi uchun).

### 4.5. Holat
- Ro‘yxat topildi va tahlil qilindi → `found`.
- Ro‘yxat topildi, lekin qisman tahlil qilindi → `partial`.
- Hech bir manbada tarkib yo‘q → `not_found`.
- Manbalarga kirib bo‘lmadi → `failed`.

## 5. 3-bosqich — Sharhlar (`reviews.py`)

### 5.1. Manbalar
- Marketplace va internet-do‘konlar: Uzum Market, Wildberries, Ozon, Sephora, Ulta, iHerb va boshqalar.
- Forumlar va ijtimoiy tarmoqlar: Reddit, MakeupAlley, ochiq bloglar.
- Telegram: ochiq kanal va guruhlarning veb-ko‘rinishi `https://t.me/s/<channel>`.
- Instagram va boshqa ijtimoiy tarmoqlarning ochiq, login talab qilmaydigan sahifalari (qidiruv natijalari orqali).

### 5.2. So‘rovlar
```
"<brand> <name> review"
"<brand> <name> отзывы"
"<brand> <name> sharh"
"<brand> <name> site:reddit.com"
"<brand> <name> site:t.me"
"<brand> <name> отзыв site:uzum.uz"
```

### 5.3. Ajratish va filtrlash
1. Har bir nomzod sahifa yuklanadi.
2. LLM `EXTRACT_REVIEWS` prompt’i bilan sahifadagi **xaridor/foydalanuvchi sharhlarini** ajratadi: `text`, `author`, `rating`, `date`, `language`, `sentiment`, `product_match`.
3. Blog muallifining reklama matni, do‘kon tavsifi yoki umumiy maqola sharh hisoblanmaydi.
4. `product_match = false` bo‘lgan sharhlar (boshqa mahsulot yoki boshqa liniya) chiqariladi.
5. Dublikatlar: normalizatsiya qilingan matn bo‘yicha (kichik harf, bo‘shliqlar) yoki o‘xshashlik ≥ 0.9 bo‘lsa, bittasi qoldiriladi.
6. Juda qisqa (≤ 15 belgi) yoki faqat emoji bo‘lgan sharhlar olinmaydi.

### 5.4. Tanlash
- Ijobiy sharhlar orasidan eng mazmunlilari (aniq tajriba, sabab) — 3 tagacha.
- Salbiy sharhlar orasidan — 3 tagacha.
- Neytral sharhlar ko‘rsatilmaydi, lekin xulosada hisobga olinishi mumkin.
- Tanlash dasturiy qoida bilan yoki LLM bilan bo‘lishi mumkin, lekin tanlangan har bir sharh 5.3-bosqichdan o‘tgan ro‘yxatdan bo‘lishi shart.

### 5.5. Xulosa
`SUMMARIZE_REVIEWS` faqat tanlangan va tekshirilgan sharhlar matnini oladi. Sharhlar bo‘lmasa, xulosa yozilmaydi.

### 5.6. Holat
| Holat | Shart |
|-------|-------|
| `found` | 3 ta ijobiy **va** 3 ta salbiy |
| `partial` | kamida 1 ta sharh bor, lekin ijobiy yoki salbiy 3 tadan kam |
| `not_found` | birorta ham mos sharh yo‘q |
| `failed` | manbalarga kirib bo‘lmadi |

Xabar namunalari:
- “Ijobiy sharhlardan faqat 2 tasi topildi.”
- “Salbiy sharhlar topilmadi.”
- “Bu mahsulot bo‘yicha ochiq manbalarda sharhlar topilmadi.”

## 6. 4-bosqich — O‘zbekiston bo‘yicha 4 kanalli narxlar (`pricing.py`)

Har bir kanal mustaqil funksiya: `find_telegram()`, `find_instagram()`, `find_uzum_market()`, `find_independent_store()`. Har biri `ChannelResult(channel, status, offer, message)` qaytaradi.

### 6.1. `uzum_market`
1. Qidiruv: `site:uzum.uz "<brand> <name>"`, ruscha nom bilan ham.
2. Nomzod `uzum.uz/.../product/...` URL’lari.
3. Sahifa yuklanadi; JSON-LD `Product`/`Offer` yoki sahifa ichidagi ma’lumotdan narx, sarlavha, sotuvchi olinadi. Uzum sahifalari JS bilan render qilinsa, Playwright ishlatiladi.
4. Agar Uzum’ning ochiq qidiruv JSON’i mavjud bo‘lsa, undan foydalanish mumkin; mavjudligi ish vaqtida tekshiriladi, ishlamasa HTML yo‘liga o‘tiladi.
5. Sotuvchi nomi sahifada bo‘lmasa, `seller_name = "Uzum Market"` **faqat** sahifa Uzum’ning o‘zi sotuvchi ekanini ko‘rsatsa; aks holda taklif rad etiladi.

### 6.2. `telegram`
1. Qidiruv: `site:t.me "<brand> <name>" narxi`, `site:t.me "<brand> <name>" цена`, `site:t.me "<brand> <name>"`.
2. Ochiq kanallar uchun `https://t.me/s/<channel>` yoki post sahifasi `https://t.me/<channel>/<id>` yuklanadi.
3. Post matnidan mahsulot nomi va narx ajratiladi. Narx formatlari: `145 000 so‘m`, `145.000 сум`, `145000 uzs`, `145 ming`.
4. Sotuvchi — kanal nomi yoki postda ko‘rsatilgan do‘kon; havola — aynan o‘sha post.
5. Narx yozilmagan post taklif hisoblanmaydi.

### 6.3. `instagram`
1. Qidiruv: `site:instagram.com "<brand> <name>" narxi`, `site:instagram.com "<brand> <name>" цена`.
2. Ochiq post sahifasi yoki qidiruv natijasidagi post matni (caption) ishlatiladi. Instagram ko‘pincha login talab qiladi; sahifa yuklanmasa, bu kanal ko‘pincha `not_found` yoki `failed` bo‘ladi — bu **halol natija**, uni to‘ldirish mumkin emas.
3. Sotuvchi — akkaunt nomi (`@handle`); havola — post URL’i.
4. “Direct’ga yozing” deb narx ko‘rsatilmagan postlar taklif emas.

### 6.4. `independent_store`
1. Qidiruv: `"<brand> <name>" купить Ташкент`, `"<brand> <name>" narxi`, `"<brand> <name>" со скидкой`.
2. Chiqarib tashlanadi: `uzum.uz`, `t.me`, `instagram.com`, xorijiy saytlar (O‘zbekistonga yetkazib bermaydiganlar), agregatorlar, faqat reklama sahifalari.
3. Mustaqil do‘kon belgilari: `.` + `uz` domeni yoki sahifada O‘zbekiston manzili/telefoni va UZS narxi.
4. Sahifadagi JSON-LD `offers.price` ustuvor; bo‘lmasa ko‘rinadigan narx.

### 6.5. Variant mosligi
Taklif faqat quyidagi shartlarda qabul qilinadi:
- Brend va mahsulot nomi mos (normalizatsiya qilingan tokenlar bo‘yicha).
- Hajm ko‘rsatilgan bo‘lsa, so‘ralgan hajmga teng (±5% yaxlitlashga ruxsat: `235 ml` ≈ `236 ml`).
- Makeup uchun ottenka ko‘rsatilgan bo‘lsa, ottenka mos; ottenka ko‘rsatilmagan bo‘lsa, taklif qabul qilinadi va `matched_variant` bo‘sh qoladi.
- To‘plam (set, набор, “2 шт”), miniatyura, refill yoki tester — rad etiladi, agar foydalanuvchi aynan shuni so‘ramagan bo‘lsa.
LLM `MATCH_OFFER` prompt’i bilan `match: exact | variant_mismatch | different_product` qaytaradi; faqat `exact` qabul qilinadi.

### 6.6. Valyuta
- Barcha narxlar UZS’ga keltiriladi.
- USD narx bo‘lsa, `USD_TO_UZS_RATE` env qiymati ishlatiladi (bo‘sh bo‘lsa, boshqa valyutadagi taklif ishlatilmaydi). Asl narx `original_price`/`original_currency`da saqlanadi.

### 6.7. Eng manfaatli taklifni tanlash
1. Kanal ichida tekshiruvdan o‘tgan takliflar orasidan eng arzoni tanlanadi.
2. `in_stock = false` bo‘lgan taklif faqat boshqa taklif bo‘lmasa olinadi.
3. `best_overall` — 4 kanaldagi `found` takliflar ichida eng arzoni.

### 6.8. Kanal holati
- Kamida bitta tasdiqlangan taklif → `found`.
- Qidiruv muvaffaqiyatli bajarildi, lekin tasdiqlangan taklif yo‘q → `not_found`: “Topilmadi: bu mahsulot bo‘yicha <kanal>da tasdiqlangan xarid taklifi topilmadi.”
- Kanalni tekshirishda xato (qidiruv ishlamadi, barcha sahifalar timeout) → `failed`: “Tekshirib bo‘lmadi: <kanal> manbalarini yuklashda xatolik yuz berdi.”

## 7. 5-bosqich — Anti-Hallucination & Grounding Gate (`verification.py`)

Hech bir element tekshiruvsiz DB’ga yozilmaydi.

### 7.1. URL tekshiruvi
1. URL `http://` yoki `https://` bilan boshlanadi va parse qilinadi.
2. URL shu skan davomida **haqiqatan yuklangan** yoki qidiruv provayderi qaytargan URL’lar to‘plamida bo‘lishi kerak. LLM o‘zi yozgan, lekin tizim ko‘rmagan URL rad etiladi.
3. `HEAD` yoki `GET` bilan tekshiriladi; `2xx`/`3xx` — yaroqli. `404`/`410` — rad. `403`/`405`/`429` — URL qidiruvdan kelgan bo‘lsa qabul qilinadi, `PipelineStepLog`’da belgilanadi.
4. `example.com`, `localhost`, `#`, `javascript:` kabi joy egallovchilar rad etiladi.

### 7.2. Tarkib tekshiruvi
- Har bir `inci_name` manba sahifasi matnida uchrashi kerak (normalizatsiya qilingan solishtirish). Uchrashmasa — ingredient o‘chiriladi.
- Ro‘yxatdagi ingredientlarning 30% dan ko‘pi rad etilsa, butun tarkib `failed` deb belgilanadi (manba noto‘g‘ri o‘qilgan).

### 7.3. Sharh tekshiruvi
- `text` manba sahifasi matnida (bo‘shliqlar va registr normallashtirilgandan keyin) mavjud bo‘lishi kerak. LLM sharhni qisqartirgan bo‘lsa, qisqartirilgan qism ham aynan mos bo‘lishi kerak.
- `author` ko‘rsatilgan bo‘lsa, u ham sahifa matnida bo‘lishi kerak; bo‘lmasa `author = null`.
- `source_url` 7.1 dan o‘tishi kerak.
- `positive` va `negative` ro‘yxatlarining har biri ko‘pi bilan 3 ta.

### 7.4. Narx tekshiruvi
- `price` manba sahifasi matnida yoki JSON-LD’da mavjud bo‘lishi kerak (turli formatlar: `145000`, `145 000`, `145,000`, `145.000`).
- `seller_name` sahifada yoki kanal/do‘kon nomida bo‘lishi kerak.
- `url` kanalga mos: `uzum_market` → `uzum.uz`; `telegram` → `t.me`; `instagram` → `instagram.com`; `independent_store` → yuqoridagilar emas.
- Variant mosligi 6.5 bo‘yicha.

### 7.5. Rad etish jurnali
Har bir rad etilgan element `PipelineStepLog.detail`ga yoziladi: `{"rejected": [{"type": "review", "reason": "quote_not_in_source", "url": "..."}]}`. Bu demo oldidan tekshiruvda ishlatiladi.

### 7.6. Yakuniy invariantlar (kodda `assert` yoki test bilan)
1. `ingredients.items[*].inci_name` — faqat manbadan.
2. `len(reviews.positive) <= 3`, `len(reviews.negative) <= 3`.
3. Har bir sharhda `source_url` bor va `quote_verified = True`.
4. `pricing.channels` uzunligi 4 va kanallar noyob.
5. `channel.status == "found"` bo‘lsa, `offer.price`, `offer.seller_name`, `offer.url` bo‘sh emas.
6. `channel.status != "found"` bo‘lsa, `offer is None`.
