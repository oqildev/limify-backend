Tutor “Bookings & Lessons”
Maqsad

Tutor — student bronlari va darslarini bir joydan boshqaradi: ko‘rish, filtrlash, qabul/ rad etish, tasdiqlash, darsga kirish, tarixni ko‘rish va eksport. UI timezone-aware, idempotent, realtime yangilanadigan va konfliktlardan himoyalangan bo‘lsin.

1. Sahifa tuzilishi
   1.1. Header KPI cards (yuqoridagi 4 ta kartochka)

Today’s Lessons (count)

Pending Requests (count)

This Week (UZS) – shu haftadagi tushum prognozi yoki yakuniy tushum

Acceptance Rate (%)

Kartalar GET /tutors/me/stats dan olinadi. Skeleton va error holatlarini ko‘rsating.

1.2. Header toolbar (o‘ng yuqori)

Send Message – chat list/drawer’ga olib boradi (recent messages blokiga bog‘liq).

Export Data – hozirgi ko‘rinish/filtr bilan CSV eksport.

Manual Booking – admin/tutor qo‘lda bron yaratish modal.

1.3. Tablar (4 ta)

Pending Requests – kelgan so‘rovlar (requested, pending_payment)

Today’s Lessons – bugungi confirmed/in_progress

Upcoming – kelgusi confirmed darslar

History – yakunlangan/canceled/refunded; “Export” tugmalari bor

Har tabda umumiy search input, status filter (All Statuses), More Filters (sana oraliq, subject, student, to‘lov holati, dars turi), History varianti uchun badge 3 ko‘rinadi.

1.4. Recent Messages (tablar ostida)

3 ta eng so‘nggi chat xabari (student, sana, snippet), har birida Reply tugmasi.

“View All Messages” CTA.

1.5. Pastki metrikalar

Performance Metrics: Acceptance Rate, No-show Rate, Completion Rate, Average Rating.

Monthly Overview: Total Lessons, Active Students, New Bookings, Total Earnings (UZS).

Ikkalasi ham stats/performance endpointlaridan. Skeleton/empty/error holatlari kerak.

2. Kartochka (booking item) tarkibi
   Umumiy

Checkbox (bulk actions uchun, keyinroq).

Student: avatar, ism, yulduzcha reytingi, “X lessons” badgi.

Requested Date & Time (local TZ), Subject & Duration.

Message from student (uzun matn bo‘lsa truncation + “Show more”).

Special requirements (chiplar).

Pastda: Requested at (sana), Price (UZS), Payment status (confirmed/pending) — badge.

O‘ngda: chat bubble (open conversation), Decline, Accept / Confirm kabi harakatlar (statusga qarab).

History tabida: Earnings badge (“Paid”), kartada Export tugmasi (faqat shu item uchun).

Statusga qarab actionlar

requested / pending_payment → Accept, Decline

pending → Confirm, Cancel

confirmed (Today/Upcoming) → Join Lesson (start −5m … end +10m oraliqda enable), Propose Reschedule, Cancel

in_progress → Open Room, End Lesson

completed/canceled/refunded (History) → View details, Export

“Payment confirmed/pending” badge ko‘rsating. Agar siyosatga ko‘ra “payment pending” bo‘lsa Accept disable qilinishi mumkin — konfiguratsiyaga mos qiling.

3. Filtrlash / Qidiruv
   Global search

Placeholder: “Search students, subjects, or notes…”

Qidiruv studentName, subject, notes bo‘yicha.

Filters (o‘ng taraf)

All Statuses dropdown: requested, pending_payment, pending, confirmed, in_progress, completed, canceled, refunded (tabga mos default).

More Filters modal:

Date range (from–to, local TZ)

Subject (select)

Student (typeahead)

Payment status (confirmed/pending)

Duration (30/45/60/90/120)

Price min/max (UZS)

Quick ranges: Today / Next 7 days / This month (topda, Tabs yonida).

Sorting

Default: start time asc (Today/Upcoming), requestedAt desc (Pending), end time desc (History).

(Keyinroq) custom sorting dropdown.

4. API integratsiya (yo‘riqnoma)

Barcha private so‘rovlar: Bearer auth, ISO vaqtlar UTC. UI’da local TZ ga konvertatsiya.

List

GET tutors/me/bookings?status=&from=&to=&q=&cursor=&limit=

Response: { items: BookingItem[], nextCursor?: string, counts?: {pending, today, upcoming, history} }

FE: TanStack Query kaliti ['tutorBookings', params]. Infinite scroll yoki “Load more”.

Actions

POST bookings/{id}/confirm → { ok: true }

Idempotency-Key header tavsiya; 409 → BOOKING_CONFLICT (banner).

POST bookings/{id}/cancel → { ok: true }

Policy tekshiruvi bo‘lsa validator xabarini ko‘rsating.

(Agar ishlatsa) POST tutor/booking-requests/{id}/accept / reject

POST lessons/{lessonId}/join → Jitsi JWT payload

Tugma enabled window: start − 10 daqiqa … end + 15 daqiqa (backend guard).

Stats / KPI

GET tutors/me/stats → KPI 4 karta + header counterlar

GET tutors/me/schedule-performance → pastki 2 blok

Export

GET tutors/me/bookings/export?scope=currentView|all&status=&from=&to=...

CSV content-disposition: filename: bookings*{scope}*{date}.csv

History itemdagi Export tugmasi:

GET bookings/{id}/export

Realtime

WS/SSE kanal: booking_status

Payload: {bookingId, prevStatus, nextStatus, at}

FE: ro‘yxatda diff patch; Auto-refresh toggle bo‘lsa 30s polling fallback.

5. UI xulq va guarded holatlar

Idempotent tugmalar: bosilganda disable + spinner; 2-marta bosishda duplicate bo‘lmasin.

Konflikt (409): kartaning yuqori qismida sariq banner:

“Selected time overlaps another confirmed lesson (HH:mm–HH:mm). Please reschedule.”

Empty states:

Today’s Lessons: “No lessons today” + “set availability” CTA.

Pending: “No pending requests right now.”

History: filtrlarga mos bo‘lmasa “No results”.

Errors: toast + item-level error (masalan, cancel not allowed).

Timezone: UI har doim tutorning TZ’da ko‘rsatadi; serverga ISO/UTC.

Currency: UZS — 50 000 UZS format; thousand sep.

6. Komponentlar (nom/props)

<BookingsHeaderStats kpis />

<BookingsTabs activeTab onChange />

<BookingsToolbar search filters onExport onManualBooking />

<BookingCard booking onAction(onAccept|onReject|onConfirm|onCancel|onJoin) />

<MessagesList items onReply onViewAll />

<PerformanceMetrics data />

<MonthlyOverview data />

<FiltersModal value onApply />

<ExportButton scope="current|all" />

7. State & Query kalitlari

['tutorBookings', {tab, status, from, to, q}]

['tutorStats']

['tutorPerformance', {period}]

['messagesRecent']

Actionlardan so‘ng: tegishli query’larni invalidate qiling; WS event bo‘lsa — local patch.

8. Accessibility & i18n

Barcha tugmalar ARIA-label, keyboard focus ring; Enter/Space bilan ishlaydi.

I18n kalitlari: UZ/RU/EN (buttonlar, badge nomlari, empty state matnlari).

9. QA / Qabul kriteriylari (tez-ro‘yxat)

Pending’da Accept/Decline ishlaydi; item statusi yangilanadi.

Pending → Confirm: 200; qayta bosilsa idempotent; 409 bo‘lsa banner.

Confirmed → Join Lesson faqat vaqt oynasida enable; join token bilan sahifa ochiladi.

Cancel ruxsat etilgan statuslarda; History/Upcoming/TODAY listlari yangilanadi.

Search/Filters natija ro‘yxatini to‘g‘ri o‘zgartiradi; “Clear filters” reset.

Tabs: Pending/TODAY/Upcoming/History — mos statuslar ko‘rinadi.

Export Data: filtrlarga mos CSV yuklab olinadi; item-Export faqat History’da ishlaydi.

Realtime: WS event kelganda item statusi o‘zgaradi; polling fallback.

KPI/Performance skeleton→data→error sikllari to‘g‘ri.

Timezone konvertatsiyasi to‘g‘ri (headerda ko‘rsatilgan vaqt bilan mos).

UZS format to‘g‘ri; uzun matnlar truncation + “Show more” bilan.

A11y: klaviatura bilan barcha actionlar ishlaydi.

10. Edge cases

Student message juda uzun → collapse/expand.

Bir vaqtning o‘zida ikki action (masalan Confirm+Cancel) → birini lock qiling.

Payment pending bo‘lsa Accept siyosati: configurable (feature flag).

Past events “Today’s Lessons”da ko‘rinmasin (kechiktirilgan poll natijalari bo‘lsa ham).

Large list → infinite scroll va windowing (ixtiyoriy).

11. Telemetriya

booking_accept_clicked/accepted, booking_confirm_clicked/confirmed, booking_cancelled, booking_conflict.

export_triggered {scope, count}.

tab_changed {from,to}; filters_applied.
