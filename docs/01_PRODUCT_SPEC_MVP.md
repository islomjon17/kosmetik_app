# 01 — Mahsulot talablari (PRD): ReMagnit MVP

## 1. Maqsad

ReMagnit foydalanuvchiga skincare yoki makeup mahsuloti haqida **bitta so‘rov bilan** uchta ishonchli javob beradi: mahsulot tarkibi va uning tahlili, xaridorlar sharhlari va narxlar solishtiruvi. MVP’ning asosiy qiymati — natijalarning **haqiqiy manbalarga tayanishi** va topilmagan ma’lumotning **ochiq ko‘rsatilishi**.

Muvaffaqiyat mezoni: foydalanuvchi mahsulot rasmini, skrinshotini yoki nomini yuborgach, bir necha o‘n soniya ichida uchta blokni ko‘radi; har bir fakt manba havolasiga ega; topilmagan narsa “Topilmadi” deb yozilgan.

## 2. Doira

### 2.1. Kiradi (In scope)
- Web platforma: bitta asosiy sahifa (kiritish), natija sahifasi, oxirgi skanlar ro‘yxati.
- Kirish usullari: mahsulot rasmi, skrinshot (internet-do‘kon, marketplace yoki ijtimoiy tarmoq sahifasi skrinshoti), mahsulot nomi matn ko‘rinishida.
- Mahsulotni aniqlash: brend, nom, kategoriya, hajm/ottenka (variant).
- 1-blok: tarkib va tahlil.
- 2-blok: sharhlar va xulosa.
- 3-blok: 4 kanalli narxlar solishtiruvi.
- Natijalarni keshlash (bir xil mahsulot qayta so‘ralsa tez javob).
- Django DRF REST API va unga ulangan Tailwind CSS web frontend.

### 2.2. Qat’iyan kirmaydi (Out of scope)
- Ro‘yxatdan o‘tish, login, shaxsiy kabinet, sevimlilar.
- To‘lov, buyurtma berish, sotuvchilar bilan integratsiya.
- Mobil ilova, Telegram bot (brief ikkala variantni taklif qilgan; bu loyiha uchun **web platforma** tanlangan).
- Teri turi bo‘yicha shaxsiy tavsiyalar, allergiya profili, mahsulotlarni o‘zaro solishtirish.
- Skincare va makeup’dan boshqa kategoriyalar.
- Dizayn tizimi, brending, animatsiyalar.
- Admin panel orqali kontentni qo‘lda tahrirlash (Django admin faqat diagnostika uchun).

## 3. Foydalanuvchilar va taxminlar
- Foydalanuvchi — O‘zbekistondagi oddiy xaridor; natijani o‘zbek tilida, sodda so‘zlar bilan o‘qishni xohlaydi.
- Narxlar asosan **UZS**da ko‘rsatiladi.
- Foydalanuvchi ko‘pincha telefondan kiradi, shuning uchun UI mobil ekranga moslashuvchan bo‘lishi kerak.

## 4. Foydalanuvchi yo‘llari (User journeys)

### 4.1. Rasm yoki skrinshot orqali
1. Foydalanuvchi bosh sahifada rasm tanlaydi yoki uni drag-and-drop qiladi.
2. Frontend faylni tekshiradi (tur, hajm) va `POST /api/v1/scans/`ga `multipart/form-data` bilan yuboradi.
3. API `202 Accepted` va `id` qaytaradi; frontend `/scans/{id}/` sahifasiga o‘tadi.
4. Sahifa `GET /api/v1/scans/{id}/status/`ni har 2 soniyada so‘raydi va bosqichni ko‘rsatadi: “Mahsulot aniqlanmoqda…”, “Ma’lumotlar izlanmoqda…”, “Tahlil qilinmoqda…”.
5. Skan yakunlangach, `GET /api/v1/scans/{id}/` chaqiriladi va uchta blok ko‘rsatiladi.

### 4.2. Mahsulot nomi orqali
1. Foydalanuvchi qidiruv maydoniga nom yozadi (masalan, “The Ordinary Niacinamide 10% + Zinc 1% 30ml”).
2. Frontend `POST /api/v1/scans/`ga `query_text` yuboradi. Keyingi qadamlar 4.1 bilan bir xil.

### 4.3. Noaniq natija
- Tizim bir nechta ehtimoliy mahsulot topsa (`identification.status = ambiguous`), nomzodlar ro‘yxati ko‘rsatiladi. Foydalanuvchi birini tanlasa, uning nomi bilan yangi skan yaratiladi.

## 5. Funksional talablar

### 5.1. 1-blok — Mahsulot tarkibi va tahlili

| ID | Talab |
|----|-------|
| FR-ING-1 | Tizim mahsulot tarkibini (ingredientlar ro‘yxati, INCI) ochiq va ishonchli manbalardan topadi: INCIdecoder, COSDNA, Open Beauty Facts, SkinSort, brendning rasmiy sahifasi, yirik retailer sahifalari. |
| FR-ING-2 | Har bir ingredient uchun: INCI nomi, o‘zbekcha nomi (agar mavjud bo‘lsa), vazifasi, foydasi, ehtimoliy salbiy ta’siri. |
| FR-ING-3 | Tahlil sodda, tushunarli va oson o‘qiladigan o‘zbek tilida beriladi; 2–4 jumlalik umumiy xulosa ham bo‘ladi. |
| FR-ING-4 | Tarkib olingan manbalar havolalari bilan ko‘rsatiladi. |
| FR-ING-5 | Tarkib topilmasa, `ingredients.status = not_found` va xabar: “Mahsulot tarkibi ishonchli manbalardan topilmadi.” Ingredientlar LLM xotirasidan **to‘ldirilmaydi**. |
| FR-ING-6 | Ingredientlar ro‘yxati topilgan, lekin ba’zi ingredientlar haqida ma’lumot manbada bo‘lmasa, o‘sha maydon `null` bo‘ladi va “Ma’lumot topilmadi” deb ko‘rsatiladi. |

### 5.2. 2-blok — Xaridorlar sharhlari va tahlili

| ID | Talab |
|----|-------|
| FR-REV-1 | Sharhlar internet-do‘konlar, marketplace’lar, Telegram guruhlari/kanallari, ijtimoiy tarmoqlar va boshqa ochiq manbalardan izlanadi. |
| FR-REV-2 | Faqat **aynan shu mahsulotga** (shu brend va shu mahsulot liniyasi; variant muhim bo‘lsa — shu variant) tegishli sharhlar olinadi. |
| FR-REV-3 | 3 tagacha ijobiy va 3 tagacha salbiy sharh ko‘rsatiladi; har birida **sharh matni** va **kim yozgani** (ism, taxallus yoki handle) bo‘ladi. |
| FR-REV-4 | Muallif manbada ko‘rsatilmagan bo‘lsa, `author = null`, `author_display = "Muallif ko‘rsatilmagan"`. Muallif nomi o‘ylab topilmaydi. |
| FR-REV-5 | Umumlashtirilgan tahlil xulosasi beriladi: xaridorlar nimani maqtaydi, nimadan shikoyat qiladi. Xulosa faqat topilgan sharhlarga asoslanadi. |
| FR-REV-6 | Har bir sharh va umumiy ro‘yxat uchun manba havolalari ko‘rsatiladi. |
| FR-REV-7 | 3 tadan kam ijobiy yoki salbiy sharh topilsa, topilganlari ko‘rsatiladi va xabar beriladi, masalan: “Salbiy sharhlardan faqat 1 tasi topildi.” |
| FR-REV-8 | Umuman sharh topilmasa: `reviews.status = not_found`, xabar: “Bu mahsulot bo‘yicha ochiq manbalarda sharhlar topilmadi.” |

### 5.3. 3-blok — Narxlarni solishtirish va xarid takliflari

| ID | Talab |
|----|-------|
| FR-PRICE-1 | Mahsulot to‘rtta kanalda izlanadi: `telegram`, `instagram`, `uzum_market`, `independent_store`. |
| FR-PRICE-2 | Har bir kanaldan **eng manfaatli** (tasdiqlangan takliflar ichida eng arzon) taklif tanlanadi. |
| FR-PRICE-3 | Har bir taklifda **mahsulot narxi**, **sotuvchi nomi** va **manba havolasi** bo‘ladi; qo‘shimcha: valyuta, mahsulot sarlavhasi, variant. |
| FR-PRICE-4 | Taklif aynan shu mahsulot va mos variantga (hajm/ottenka/to‘plam) tegishli bo‘lishi kerak. Boshqa hajm, boshqa ottenka, miniatyura yoki to‘plam takliflari tanlanmaydi. |
| FR-PRICE-5 | Kanalda tasdiqlangan taklif topilmasa, o‘sha kanal `not_found` bo‘ladi va “Topilmadi” kartasi ko‘rsatiladi. Kanal xato tufayli tekshirilmasa — `failed`, “Tekshirib bo‘lmadi”. |
| FR-PRICE-6 | Narxlar UZS’da ko‘rsatiladi. Manbada boshqa valyuta bo‘lsa, asl narx va valyuta ham saqlanadi. |
| FR-PRICE-7 | Kamida bitta kanalda taklif topilsa, ular orasidan eng arzon umumiy taklif (`best_overall`) belgilanadi. |

### 5.4. Umumiy
| ID | Talab |
|----|-------|
| FR-GEN-1 | Barcha ma’lumot avtomatik ravishda internetdan izlanadi va haqiqiy manbalarga asoslanadi. |
| FR-GEN-2 | Har qanday ma’lumot yoki xarid taklifi topilmasa, bu ochiq ko‘rsatiladi; mavjud bo‘lmagan ma’lumot yaratilmaydi. |
| FR-GEN-3 | Natija tili — o‘zbek (lotin). Qidiruv ingliz, rus va o‘zbek tillarida olib boriladi. |
| FR-GEN-4 | Skan jarayoni holati real vaqtda ko‘rsatiladi. |

## 6. Chekka holatlar (Edge cases)

| Holat | Tizim xatti-harakati |
|-------|----------------------|
| Rasmda mahsulot yo‘q yoki o‘qib bo‘lmaydi | `status = failed`, `identification.status = not_identified`, xabar: “Rasmdan mahsulotni aniqlab bo‘lmadi. Mahsulot nomini kiriting yoki aniqroq rasm yuklang.” |
| Mahsulot kosmetika emas (masalan, telefon) | `status = failed`, `identification.status = out_of_scope`, xabar: “Bu mahsulot kosmetika emas. ReMagnit faqat skincare va makeup mahsulotlarini tahlil qiladi.” |
| Kosmetika, lekin skincare/makeup emas (masalan, parfyum, shampun) | `out_of_scope`, xabar: “Bu mahsulot MVP doirasidan tashqarida (faqat skincare va makeup).” |
| Nom bir nechta mahsulotga mos keladi | `identification.status = ambiguous`, nomzodlar ro‘yxati, modullar `skipped`. |
| Tarkib topildi, sharhlar topilmadi | `status = partial`; tarkib bloki to‘liq, sharhlar blokida “Topilmadi”. |
| 4 kanaldan faqat 2 tasida narx topildi | `pricing.status = partial`; 2 ta taklif va 2 ta “Topilmadi” kartasi. |
| Tashqi xizmat vaqti tugadi | Tegishli modul `failed`; boshqa modullar natijasi saqlanadi; “Qayta urinish” tugmasi. |
| Fayl rasm emas yoki juda katta | `400` xato, o‘zbekcha tushuntirish. |
| Kirish bo‘sh (na rasm, na matn) | `400 validation_error`. |

## 7. Tilni boshqarish
- UI va barcha tahlil matnlari — o‘zbekcha (lotin).
- Sharh matni asl tilda ko‘rsatiladi; tarjima bo‘lsa, u alohida maydonda (`text_uz`) beriladi va “tarjima” deb belgilanadi.
- Qidiruv so‘rovlari: mahsulotning asl nomi (odatda inglizcha) + ruscha va o‘zbekcha qo‘shimchalar (“отзывы”, “narxi”, “цена”, “состав”).

## 8. Nofunksional talablar
- **Tezlik:** odatiy skan 60 soniyadan oshmasligi maqsad qilinadi; qattiq chegara — `SCAN_TOTAL_TIMEOUT_SECONDS` (standart 120 s), undan keyin mavjud natijalar bilan `partial` yoki `failed`.
- **Ishonchlilik:** bitta modulning xatosi boshqalarini to‘xtatmaydi.
- **Shaffoflik:** har bir fakt uchun manba.
- **Moslashuvchanlik:** mobil va desktop ekranlar.
- **Xavfsizlik:** fayl validatsiyasi, rate limiting, kalitlar env’da.

## 9. Qabul mezonlari (Acceptance criteria)

1. Rasm, skrinshot va matn orqali skan ishlaydi.
2. Natijada uchta blok bor va ular yuqoridagi FR talablariga javob beradi.
3. Har bir ko‘rsatilgan ingredient manbasi, sharh va narx taklifi uchun havola bosilganda tegishli sahifa ochiladi va unda o‘sha ma’lumot mavjud.
4. Kamida bitta kanalda taklif bo‘lmagan real mahsulotda o‘sha kanal “Topilmadi” deb ko‘rsatiladi.
5. 3 tadan kam sharh bo‘lgan holatda yetishmayotgan sharhlar qo‘shilmaydi.
6. Kosmetikaga oid bo‘lmagan rasm yuborilganda tizim buni ochiq aytadi.
7. Frontend barcha ma’lumotni `/api/v1/` orqali oladi va Tailwind CSS bilan uslublangan bo‘lsa.
8. `GET /api/v1/scans/{id}/` javobi `schemas/scan_response.schema.json`ga mos keladi.
9. MVP ochiq URL’da 23-dekabr 20:00 (Asia/Tashkent) gacha ishlaydi.
