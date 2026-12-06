# Adminsiz avtomatlashtirish uchun talablar

Yangilangan: 2026-12-06

## Maqsad

Ishtirokchi ro‘yxatdan o‘tadi; bot akkauntlarni tekshiradi, joriy level shartini o‘zi tekshiradi, bajarilsa keyingi levelni ochadi va bonusni iCafe balansiga o‘zi yozadi. Admin tasdig‘i oddiy oqimda bo‘lmaydi.

## GitHub’dagi hozirgi kod holati

Ro‘yxatdan o‘tish oqimi avtomatlashgan: bot iCafe API orqali a’zoni topadi, FACEIT profilini va kamida 100 ta match shartini tekshiradi, Steam OpenID orqali foydalanuvchini tasdiqlaydi. SteamID FACEIT profilidagi Steam akkauntiga mos bo‘lsa, bot passni faollashtiradi. Bu faqat iCafe provayderi quyida taklif qilingan API shartnomasini taqdim etib, server sozlamalari kiritilgandan keyin ishlaydi.

Butun pass hali avtomatik emas:

- Level shartlarini bajarilgan matchlar bo‘yicha tekshiradigan /check oqimi hali ulanmagan.
- FACEIT match statistikasi va raund/demolar tahlili level tekshiruviga ulanmagan.
- iCafe adapteri a’zoni ro‘yxatdan o‘tkazishda topa oladi; sessiya o‘qish va bonus yozish usullari tayyorlangan, lekin level yakunlash jarayoniga hali ulanmagan.
- Levelni tasdiqlash va bonusni yozish hozircha admin panel orqali bajariladi.
- /health dagi full_automation_ready hali false; provayder API’si va maxfiy sozlamalar real tizimda tekshirilmagan.

## 45 level uchun tekshiruv manbalari

FACEIT Data API match tarixi, match tafsilotlari va match statistikasi uchun endpointlar beradi. Kerakli stat maydonlarini klubning API kaliti bilan olingan haqiqiy javobda sinash zarur. Raunddagi 3K/4K, ace va clutch kabi shartlar raund ma’lumoti yoki demo tahlilini talab qilishi mumkin. FACEIT demo fayllarini olish uchun Downloads API ruxsati/tokeni alohida talab qilinadi. [FACEIT hujjatida](https://docs.faceit.com/getting-started/Guides/download-api/) bu kirish uchun alohida ariza talab qilinishi ko‘rsatilgan.

| Level | Shart | Tekshiruv manbasi |
|---|---|---|
| 1 | Instagram’ga obuna + iCafe balansiga kamida 30 000 so‘m | Instagram obunasini tasdiqlash usuli + iCafe balans API’si |
| 2 | Premier’da 2 ta o‘yin | Steam match tarixi va o‘yin natijalari |
| 3 | FACEIT’da 2 g‘alaba | FACEIT match tarixi/natijalari |
| 4 | Bitta o‘yinda 20 kill | FACEIT match statistikasi |
| 5 | Bitta o‘yinda 12 headshot | FACEIT match statistikasi |
| 6 | Bitta o‘yinda jami 8 bomb plant/defuse | Match statistikasi yoki demo |
| 7 | Bitta o‘yinda 4 MVP | FACEIT match statistikasi |
| 8 | Premier’da 3 g‘alaba | Steam match tarixi/natijalari |
| 9 | Bitta o‘yinda 2 raundda 3K | Raund ma’lumoti yoki demo |
| 10 | FACEIT K/D 1.4+ | FACEIT match statistikasi |
| 11 | Bitta o‘yinda 10 assist | FACEIT match statistikasi |
| 12 | Ketma-ket 2 FACEIT g‘alabasi | FACEIT match tarixi/natijalari |
| 13 | FACEIT ADR 95+ | FACEIT match statistikasi |
| 14 | 1v2 clutch yutish | Raund ma’lumoti yoki demo |
| 15 | Bitta o‘yinda 25 kill | FACEIT match statistikasi |
| 16 | Bitta raundda 4K | Raund ma’lumoti yoki demo |
| 17 | Ketma-ket 3 Premier g‘alabasi | Steam match tarixi/natijalari |
| 18 | K/D 1.6+ va g‘alaba | FACEIT match statistikasi/natijasi |
| 19 | HS 55%+, kamida 18 kill | FACEIT match statistikasi |
| 20 | Bitta o‘yinda 3 clutch | Raund ma’lumoti yoki demo |
| 21 | Ketma-ket 3 FACEIT g‘alabasi | FACEIT match tarixi/natijalari |
| 22 | Bitta o‘yinda 2 clutch | Raund ma’lumoti yoki demo |
| 23 | FACEIT ADR 100+ | FACEIT match statistikasi |
| 24 | Bitta o‘yinda 30 kill | FACEIT match statistikasi |
| 25 | 1v3 clutch yutish | Raund ma’lumoti yoki demo |
| 26 | Ketma-ket 4 Premier g‘alabasi | Steam match tarixi/natijalari |
| 27 | K/D 1.8+ va g‘alaba | FACEIT match statistikasi/natijasi |
| 28 | 2 xil o‘yinda 4K | Raund ma’lumoti/demo yoki tasdiqlangan 4K stat |
| 29 | Ketma-ket 4 FACEIT g‘alabasi | FACEIT match tarixi/natijalari |
| 30 | Raundda ace (5 kill) | Raund ma’lumoti yoki demo |
| 31 | ADR 110+ va g‘alaba | FACEIT match statistikasi/natijasi |
| 32 | FACEIT’da jami 100 kill | Match statistikalarini yig‘ish, match ID’larni takrorlamaslik |
| 33 | Bitta o‘yinda 30 kill | FACEIT match statistikasi |
| 34 | Ketma-ket bo‘lmagan 5 FACEIT g‘alabasi | FACEIT match tarixi/natijalari |
| 35 | 4K va shu o‘yinda g‘alaba | Raund ma’lumoti/demo + match natijasi |
| 36 | Ketma-ket 3 o‘yinda K/D 1.35+ | FACEIT match statistikasi |
| 37 | HS 65%+, kamida 18 kill | FACEIT match statistikasi |
| 38 | Jami 8 ta 3K+ raund | Raund ma’lumoti/demo, match ID’larni takrorlamaslik |
| 39 | 13:6 yoki yirikroq g‘alaba, jamoada kill bo‘yicha top-2 | FACEIT match hisobi va jamoa statistikasi |
| 40 | FACEIT’da jami 150 kill | Match statistikalarini yig‘ish, match ID’larni takrorlamaslik |
| 41 | ADR 120+ va g‘alaba | FACEIT match statistikasi/natijasi |
| 42 | Ketma-ket 4 o‘yinda ADR 95+ | FACEIT match statistikasi |
| 43 | K/D 2.0+, kamida 22 kill va g‘alaba | FACEIT match statistikasi/natijasi |
| 44 | FACEIT’da 8 g‘alaba | FACEIT match tarixi/natijalari |
| 45 | K/D 1.8+, ADR 105+, 25+ kill va g‘alaba | FACEIT match statistikasi/natijasi |

Jami va ketma-ket shartlarda bot match ID, tugagan vaqt va natijani saqlashi, bitta o‘yinni qayta hisoblamasligi kerak.

## iCafe provayderiga beriladigan API talabi

iCafe kompaniyasidan mavjud API dokumentatsiyasi yoki quyidagi imkoniyatlarni beradigan API ishlab berishni so‘rang. Quyidagi endpoint yo‘llari taklif sifatida berilgan; provayderning mavjud nomlash qoidalariga moslashtirish mumkin.

### 1. A’zoni tekshirish

Bot iCafe login orqali a’zoni topishi va u aynan Zeus klubiga tegishli hamda faol ekanini tasdiqlay olishi kerak.

Taklif etiladigan javob maydonlari: `member_id`, `login`, `club_id`, `status`.

### 2. Balans va sessiyalarni o‘qish

Balans so‘rovi UZS’dagi joriy balansni qaytarsin.

Sessiya so‘rovi quyidagilarni qaytarsin: `session_id`, `member_id`, `pc_id`, `started_at`, `ended_at`. Vaqtlar ISO 8601 UTC bo‘lsin. Bot match vaqti bilan PC sessiyasini taqqoslaydi.

### 3. Bonus yozish

Balansga bonus qo‘shish so‘rovi quyidagilarni qabul qilsin: `amount_uzs`, `reason`, `reference`, `idempotency_key`.

Javobda `transaction_id` va yangilangan balans qaytsin. Bir xil `idempotency_key` bilan takroriy so‘rov bonusni ikkinchi marta yozmasin. Bu timeout yoki qayta urinishda ikki marta to‘lov ketmasligi uchun shart.

### Taklif etiladigan endpointlar

```http
GET /v1/clubs/{club_id}/members/resolve?login={icafe_login}
GET /v1/members/{member_id}/balance
GET /v1/members/{member_id}/sessions?from={utc_timestamp}&to={utc_timestamp}
POST /v1/members/{member_id}/credits
```

A’zo topish javobida `member_id`, `login`, `club_id`, `status` bo‘lsin. Sessiya javobi `sessions` ro‘yxatini qaytarsin; har birida `session_id`, `pc_id`, `started_at`, `ended_at` bo‘lsin.

Bonus yozish so‘rovi misoli:

```json
{
  "amount_uzs": 10000,
  "reason": "Zeus Winter Pass level 2",
  "reference": "participant-123-level-2"
}
```

So‘rovda `Idempotency-Key` header ham yuborilsin. Javobda kamida `transaction_id` va `balance_uzs` bo‘lsin. `reference` ishtirokchi va level bo‘yicha takrorlanmasin.

### 4. Xavfsizlik va amallar

- Faqat HTTPS.
- Server-to-server API kaliti, alohida o‘qish va balansga yozish ruxsatlari bilan.
- Botga login/parol emas, faqat a’zo, balans, sessiya va kredit operatsiyalari uchun ruxsat berilsin.
- API xatolarida yoki ma’lumot noaniq bo‘lsa, bot levelni ochmasin va bonus bermasin; ishtirokchiga qaysi tekshiruv tugamaganini aytsin.
- Bonus tranzaksiyasi va match ID’lar audit uchun qaytarilsin.

Provayderning mavjud API’si shu imkoniyatlarni bersa, uning haqiqiy URL/formatiga adapter yoziladi. API kalitini GitHub yoki chatga yubormang; uni keyin serverdagi `.env` faylida saqlash kerak.

## Launch uchun qolgan tekshiruvlar

1. iCafe dasturining nomi va provayder API dokumentatsiyasi/texnik kontakti.
2. FACEIT Data API kaliti bilan ro‘yxatdan o‘tish va match-stat javoblarini real test qilish.
3. Raund darajasidagi vazifalar uchun FACEIT demo ma’lumotiga ruxsat yoki boshqa ishonchli manba.
4. Premier natijalari/demo tahlili va bot bazasiga matchlarni ishonchli saqlash.
5. Level 1’dagi Instagram obunasi avtomatik tekshirilishi uchun ruxsatli usul. Buning imkoni bo‘lmasa, bu shartni avtomatik tekshiriladigan shartga o‘zgartirish klub bilan kelishiladi.
6. Telegram tokeni, HTTPS domeni va Fernet kalitini serverning maxfiy `.env` sozlamalariga kiritish.
7. Real iCafe test hisobi bilan a’zoni topish, sessiyani solishtirish va bonusni bir marta yozish sinovi.

`app/tasks.json` dagi bonuslar yig‘indisi 1 065 000 so‘m. Reklama qoidalarida chop etilgan umumiy summa bilan farq bor; avtomatik to‘lovni yoqishdan oldin klub tasdiqlashi kerak.
