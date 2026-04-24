1. Arxitektura qanday? Ma'lumotlar qayerga yoziladi?
NestJS hech qanday DB ga yozmaydi. U faqat real-time transport (WebSocket) sifatida ishlaydi.

Ma'lumotlar oqimi kodni ko'rib chiqsak:

Django → Redis Pub/Sub → NestJS → Frontend: Django backend yangi xabar yaratganda, uni chat.events Redis kanaliga publish qiladi. NestJS (redis-subscriber.service.ts:42-61) bu kanalni tinglaydi va eventni tegishli conversation room'ga broadcast qiladi.

Frontend → NestJS → Redis → Barcha NestJS instance'lar: Typing, delivered, read kabi eventlar frontenddan NestJS'ga keladi, NestJS ularni Redis orqali broadcast qiladi (DB ga hech narsa yozilmaydi).

Xabar yuborish: Frontend yangi xabar yuborganda bu to'g'ridan-to'g'ri Django REST API'ga HTTP request yuboriladi, NestJS orqali emas. Django xabarni DB ga yozib, keyin Redis Pub/Sub orqali NestJS'ga signal beradi.

Xabar yuborish:  Frontend ──HTTP POST──→ Django → DB → Redis Pub/Sub → NestJS → Frontend(lar)
Typing/Read:     Frontend ──WebSocket──→ NestJS → Redis → NestJS(lar) → Frontend(lar)

2. Frontend real-time eventlar bilan ishlaydimi?
Ha. Frontend socket.io-client orqali NestJS WebSocket gateway'ga ulanadi (/ws namespace). Quyidagi eventlarni tinglaydi (events.interfaces.ts):

Event	Yo'nalish	Tavsif
message:new	Server → Client	Yangi xabar keldi
message:delivered	Ikki tomon	Xabar yetkazildi
message:read	Ikki tomon	Xabar o'qildi
typing:start	Ikki tomon	Foydalanuvchi yozayapti
typing:stop	Ikki tomon	Foydalanuvchi yozishni to'xtatdi
join:conversation	Client → Server	Chat room'ga qo'shilish
leave:conversation	Client → Server	Chat room'dan chiqish

3. Limify-backend (Django) qanday API'lar ishlab chiqishi kerak?
Koddan (TODO commentlar va arxitekturadan) kelib chiqib:

a) Internal API'lar (NestJS chaqiradi):

GET  /api/v1/internal/conversations/{id}/members/{userId}/

Hozirda auth.service.ts:87-97 da validateConversationMembership TODO bilan mock qilingan — doim true qaytaradi. Django bu API ni ishlab chiqishi shart.

b) Public REST API'lar (Frontend to'g'ridan-to'g'ri chaqiradi):

POST   /api/v1/messages/                      → Xabar yuborish (DB ga yozish + Redis Pub/Sub ga publish)
GET    /api/v1/messages/?conversation_id=...   → Xabarlar tarixini olish
PATCH  /api/v1/messages/{id}/delivered/        → Delivered status (ixtiyoriy, agar DB ga yozish kerak bo'lsa)
PATCH  /api/v1/messages/{id}/read/             → Read status (ixtiyoriy)
GET    /api/v1/conversations/                  → Conversation ro'yxati
POST   /api/v1/conversations/                  → Yangi conversation yaratish
GET    /api/v1/users/search/?q=...             → Foydalanuvchi qidirish
POST   /api/v1/auth/token/                     → JWT token olish (login)
POST   /api/v1/auth/token/refresh/             → Token yangilash

c) Redis Pub/Sub publish (Django ichidan):
Django xabar yaratgandan keyin chat.events kanaliga quyidagi formatda publish qilishi kerak:

{
  "type": "message:new",
  "conversationId": "conv-uuid",
  "payload": {
    "messageId": "msg-uuid",
    "senderId": "user-uuid",
    "content": "Salom!",
    "createdAt": "2026-02-17T12:00:00Z"
  }
}

4. Arxitektura ketma-ketligi
To'liq to'g'ri emas. NestJS → HTTP → Django → DB — bu faqat bitta yo'nalish. Aslida arxitektura ikki tomonlama:

┌──────────┐    WebSocket     ┌──────────┐    Redis Pub/Sub    ┌──────────┐
│          │◄────────────────►│          │◄───────────────────►│          │
│ Frontend │                  │  NestJS  │                     │  Django  │
│          │────HTTP REST────►│          │                     │          │
│          │────HTTP REST─────────────────────────────────────►│          │──► PostgreSQL
└──────────┘                  └──────────┘                     └──────────┘
                                   │
                                   ▼
                              ElastiCache
                               (Redis)

Oqim	Yo'nalish
Xabar yuborish	Frontend →(HTTP)→ Django → DB + Redis Pub/Sub → NestJS →(WS)→ Frontend(lar)
Typing/Read/Delivered	Frontend →(WS)→ NestJS → Redis → NestJS(lar) →(WS)→ Frontend(lar)
Membership tekshirish	NestJS →(HTTP)→ Django (hozirda TODO)
Xabarlar tarixini olish	Frontend →(HTTP)→ Django → DB

Xulosa: NestJS o'zi DB ga yozmaydi va xabar ham qabul qilmaydi. U faqat real-time relay. Barcha doimiy ma'lumotlar Django orqali PostgreSQL'ga yoziladi.