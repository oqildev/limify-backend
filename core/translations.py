"""
Multi-language (uz, ru, en) error messages and utilities.

Provides:
- ERROR_MESSAGES: Dict of error codes with translations
- get_language_from_request(): Extracts language from Accept-Language header
- t(): Translate error code/message to current language
"""
from __future__ import annotations

from typing import Any
from functools import lru_cache

# Supported languages (qo'llab-quvvatlanadigan tillar)
SUPPORTED_LANGUAGES = ("uz", "ru", "en")
DEFAULT_LANGUAGE = "uz"

# Error messages in all languages
# Format: "ERROR_CODE": {"uz": "...", "ru": "...", "en": "..."}
ERROR_MESSAGES: dict[str, dict[str, str]] = {
    # ==================== AUTH ERRORS ====================
    "AUTH_INVALID_OTP": {
        "uz": "OTP kod noto'g'ri",
        "ru": "Неверный OTP код",
        "en": "Invalid OTP code",
    },
    "AUTH_OTP_EXPIRED": {
        "uz": "OTP kodning amal qilish muddati tugagan",
        "ru": "Срок действия OTP кода истёк",
        "en": "OTP code has expired",
    },
    "AUTH_OTP_TOO_MANY_ATTEMPTS": {
        "uz": "Juda ko'p urinish. Iltimos, keyinroq qaytadan urinib ko'ring",
        "ru": "Слишком много попыток. Пожалуйста, попробуйте позже",
        "en": "Too many attempts. Please try again later",
    },
    "AUTH_OTP_TOO_MANY_SENDS": {
        "uz": "Juda ko'p SMS yuborildi. Iltimos, keyinroq qaytadan urinib ko'ring",
        "ru": "Слишком много SMS отправлено. Пожалуйста, попробуйте позже",
        "en": "Too many SMS sent. Please try again later",
    },
    "AUTH_OTP_RESEND_COOLDOWN": {
        "uz": "SMS qayta yuborish uchun biroz kuting",
        "ru": "Подождите немного для повторной отправки SMS",
        "en": "Please wait before resending SMS",
    },
    "AUTH_INVALID_PHONE": {
        "uz": "Telefon raqami noto'g'ri",
        "ru": "Неверный номер телефона",
        "en": "Invalid phone number",
    },
    "AUTH_TERMS_REQUIRED": {
        "uz": "Foydalanish shartlarini qabul qilishingiz kerak",
        "ru": "Необходимо принять условия использования",
        "en": "You must accept the terms of service",
    },
    "AUTH_REFRESH_REQUIRED": {
        "uz": "Refresh token talab qilinadi",
        "ru": "Требуется refresh token",
        "en": "Refresh token required",
    },
    "AUTH_INVALID_REFRESH": {
        "uz": "Refresh token noto'g'ri yoki muddati o'tgan",
        "ru": "Неверный или просроченный refresh token",
        "en": "Invalid or expired refresh token",
    },
    "AUTH_USER_NOT_FOUND": {
        "uz": "Foydalanuvchi topilmadi",
        "ru": "Пользователь не найден",
        "en": "User not found",
    },
    "AUTH_INVALID_CREDENTIALS": {
        "uz": "Telefon yoki parol noto'g'ri",
        "ru": "Неверный телефон или пароль",
        "en": "Invalid phone or password",
    },
    "AUTH_ACCOUNT_DISABLED": {
        "uz": "Hisobingiz o'chirilgan",
        "ru": "Ваш аккаунт отключён",
        "en": "Your account is disabled",
    },
    
    # ==================== PHONE/EMAIL ERRORS ====================
    "PHONE_TAKEN": {
        "uz": "Bu telefon raqami allaqachon ro'yxatdan o'tgan",
        "ru": "Этот номер телефона уже зарегистрирован",
        "en": "This phone number is already registered",
    },
    "EMAIL_TAKEN": {
        "uz": "Bu email allaqachon ishlatilmoqda",
        "ru": "Этот email уже используется",
        "en": "This email is already in use",
    },
    
    # ==================== VALIDATION ERRORS ====================
    "VALIDATION_ERROR": {
        "uz": "Ma'lumotlar noto'g'ri kiritilgan",
        "ru": "Данные введены неверно",
        "en": "Invalid data provided",
    },
    "FIELD_REQUIRED": {
        "uz": "Bu maydon to'ldirilishi shart",
        "ru": "Это поле обязательно для заполнения",
        "en": "This field is required",
    },
    "INVALID_FORMAT": {
        "uz": "Noto'g'ri format",
        "ru": "Неверный формат",
        "en": "Invalid format",
    },
    
    # ==================== PERMISSION ERRORS ====================
    "PERMISSION_DENIED": {
        "uz": "Ruxsat berilmagan",
        "ru": "Доступ запрещён",
        "en": "Permission denied",
    },
    "NOT_AUTHENTICATED": {
        "uz": "Avtorizatsiyadan o'tish talab qilinadi",
        "ru": "Требуется авторизация",
        "en": "Authentication required",
    },
    "FORBIDDEN": {
        "uz": "Bu amal taqiqlangan",
        "ru": "Это действие запрещено",
        "en": "This action is forbidden",
    },
    
    # ==================== RESOURCE ERRORS ====================
    "NOT_FOUND": {
        "uz": "Topilmadi",
        "ru": "Не найдено",
        "en": "Not found",
    },
    "RESOURCE_NOT_FOUND": {
        "uz": "Resurs topilmadi",
        "ru": "Ресурс не найден",
        "en": "Resource not found",
    },
    "TUTOR_NOT_FOUND": {
        "uz": "O'qituvchi topilmadi",
        "ru": "Преподаватель не найден",
        "en": "Tutor not found",
    },
    "STUDENT_NOT_FOUND": {
        "uz": "O'quvchi topilmadi",
        "ru": "Ученик не найден",
        "en": "Student not found",
    },
    "COURSE_NOT_FOUND": {
        "uz": "Kurs topilmadi",
        "ru": "Курс не найден",
        "en": "Course not found",
    },
    "SESSION_NOT_FOUND": {
        "uz": "Dars topilmadi",
        "ru": "Занятие не найдено",
        "en": "Session not found",
    },
    "BOOKING_NOT_FOUND": {
        "uz": "Bron topilmadi",
        "ru": "Бронирование не найдено",
        "en": "Booking not found",
    },
    "SUBSCRIPTION_NOT_FOUND": {
        "uz": "Obuna topilmadi",
        "ru": "Подписка не найдена",
        "en": "Subscription not found",
    },
    
    # ==================== BOOKING/COURSE ERRORS ====================
    "BOOKING_CONFLICT": {
        "uz": "Bu vaqtda boshqa bron mavjud",
        "ru": "На это время уже есть бронирование",
        "en": "Booking conflict - this time slot is already taken",
    },
    "BOOKING_DEPRECATED": {
        "uz": "Bron (booking) endpointlari eskirgan. Kurs obunalari orqali ishlating: POST /v1/courses/subscriptions/subscribe.",
        "ru": "Эндпоинты бронирования устарели. Используйте подписки на курсы: POST /v1/courses/subscriptions/subscribe.",
        "en": "Booking endpoints are deprecated. Use course subscriptions: POST /v1/courses/subscriptions/subscribe.",
    },
    "NOT_PARTICIPANT": {
        "uz": "Siz ushbu bron ishtirokchisi emassiz",
        "ru": "Вы не являетесь участником этого бронирования",
        "en": "You are not a participant of this booking",
    },
    "INVALID_STATE": {
        "uz": "Noto'g'ri holat",
        "ru": "Неверное состояние",
        "en": "Invalid state",
    },
    "INVALID_DATETIME": {
        "uz": "Noto'g'ri sana/vaqt",
        "ru": "Неверная дата/время",
        "en": "Invalid datetime",
    },
    "START_IN_PAST": {
        "uz": "Vaqt o'tmishda bo'lishi mumkin emas",
        "ru": "Время не может быть в прошлом",
        "en": "Datetime cannot be in the past",
    },
    "RECEIPT_UNAVAILABLE": {
        "uz": "Chek hozircha mavjud emas",
        "ru": "Чек пока недоступен",
        "en": "Receipt is not available yet",
    },
    "SLOT_UNAVAILABLE": {
        "uz": "Bu vaqt bo'sh emas",
        "ru": "Это время недоступно",
        "en": "This time slot is not available",
    },
    "COURSE_FULL": {
        "uz": "Kursda joy qolmagan",
        "ru": "В курсе нет свободных мест",
        "en": "Course is full",
    },
    "ALREADY_ENROLLED": {
        "uz": "Siz allaqachon ushbu kursga yozilgansiz",
        "ru": "Вы уже записаны на этот курс",
        "en": "You are already enrolled in this course",
    },
    "ENROLLMENT_CLOSED": {
        "uz": "Ushbu kurs uchun ro'yxatdan o'tish yopiq",
        "ru": "Запись на этот курс закрыта",
        "en": "Enrollment is closed for this course",
    },
    "TRIAL_ALREADY_USED": {
        "uz": "Sinov darsi allaqachon ishlatilgan",
        "ru": "Пробный урок уже использован",
        "en": "Trial lesson already used",
    },
    "INVALID_TIME_SLOT": {
        "uz": "Noto'g'ri vaqt oralig'i",
        "ru": "Неверный временной интервал",
        "en": "Invalid time slot",
    },
    "CANNOT_CANCEL": {
        "uz": "Bronni bekor qilib bo'lmaydi",
        "ru": "Бронирование нельзя отменить",
        "en": "Cannot cancel this booking",
    },
    "CANNOT_JOIN": {
        "uz": "Darsga qo'shilish mumkin emas",
        "ru": "Невозможно присоединиться к занятию",
        "en": "Cannot join this session",
    },
    
    # ==================== PAYMENT ERRORS ====================
    "PAYMENT_REQUIRED": {
        "uz": "To'lov talab qilinadi",
        "ru": "Требуется оплата",
        "en": "Payment required",
    },
    "PAYMENT_FAILED": {
        "uz": "To'lov amalga oshmadi",
        "ru": "Оплата не прошла",
        "en": "Payment failed",
    },
    "INSUFFICIENT_BALANCE": {
        "uz": "Hisobda mablag' yetarli emas",
        "ru": "Недостаточно средств на счёте",
        "en": "Insufficient balance",
    },
    "INVALID_PAYMENT_METHOD": {
        "uz": "Noto'g'ri to'lov usuli",
        "ru": "Неверный способ оплаты",
        "en": "Invalid payment method",
    },
    
    # ==================== FILE/UPLOAD ERRORS ====================
    "FILE_TOO_LARGE": {
        "uz": "Fayl hajmi juda katta",
        "ru": "Файл слишком большой",
        "en": "File is too large",
    },
    "INVALID_FILE_TYPE": {
        "uz": "Fayl turi qabul qilinmaydi",
        "ru": "Недопустимый тип файла",
        "en": "Invalid file type",
    },
    "UPLOAD_FAILED": {
        "uz": "Yuklashda xatolik yuz berdi",
        "ru": "Ошибка при загрузке",
        "en": "Upload failed",
    },
    
    # ==================== RATE LIMIT ERRORS ====================
    "RATE_LIMIT_EXCEEDED": {
        "uz": "Juda ko'p so'rov. Iltimos, biroz kuting",
        "ru": "Слишком много запросов. Пожалуйста, подождите",
        "en": "Too many requests. Please wait",
    },
    "THROTTLED": {
        "uz": "So'rovlar soni cheklangan. Iltimos, keyinroq urinib ko'ring",
        "ru": "Превышен лимит запросов. Попробуйте позже",
        "en": "Request rate limited. Please try again later",
    },
    
    # ==================== KYC/VERIFICATION ERRORS ====================
    "KYC_PENDING": {
        "uz": "Hujjatlaringiz tekshirilmoqda",
        "ru": "Ваши документы проверяются",
        "en": "Your documents are being reviewed",
    },
    "KYC_REJECTED": {
        "uz": "Hujjatlaringiz rad etildi",
        "ru": "Ваши документы отклонены",
        "en": "Your documents were rejected",
    },
    "KYC_REQUIRED": {
        "uz": "Hujjatlarni yuklash talab qilinadi",
        "ru": "Требуется загрузка документов",
        "en": "Document upload required",
    },
    
    # ==================== REVIEW ERRORS ====================
    "REVIEW_ALREADY_EXISTS": {
        "uz": "Siz allaqachon sharh qoldirgansiz",
        "ru": "Вы уже оставили отзыв",
        "en": "You have already left a review",
    },
    "REVIEW_NOT_ALLOWED": {
        "uz": "Sharh qoldirish mumkin emas",
        "ru": "Оставить отзыв невозможно",
        "en": "Cannot leave a review",
    },
    "REVIEW_NOT_FOUND": {
        "uz": "Sharh topilmadi",
        "ru": "Отзыв не найден",
        "en": "Review not found",
    },
    "REVIEW_REPLY_ALREADY_EXISTS": {
        "uz": "Bu sharhga javob allaqachon berilgan",
        "ru": "На этот отзыв уже есть ответ",
        "en": "A reply to this review already exists",
    },
    "REVIEW_REPLY_NOT_ALLOWED": {
        "uz": "Bu sharhga javob berishga ruxsat yo'q",
        "ru": "Нет доступа для ответа на этот отзыв",
        "en": "You are not allowed to reply to this review",
    },
    "REVIEW_LESSON_NOT_COMPLETED": {
        "uz": "Sharh faqat yakunlangan dars uchun qoldiriladi",
        "ru": "Отзыв можно оставить только после завершения урока",
        "en": "You can leave a review only for a completed lesson",
    },
    
    # ==================== AVAILABILITY ERRORS ====================
    "INVALID_AVAILABILITY": {
        "uz": "Noto'g'ri bo'sh vaqt ma'lumotlari",
        "ru": "Неверные данные о доступности",
        "en": "Invalid availability data",
    },
    "OVERLAP_DETECTED": {
        "uz": "Vaqtlar o'rtasida kesishish mavjud",
        "ru": "Обнаружено пересечение времени",
        "en": "Time overlap detected",
    },
    
    # ==================== CHAT/MESSAGE ERRORS ====================
    "MESSAGE_TOO_LONG": {
        "uz": "Xabar juda uzun",
        "ru": "Сообщение слишком длинное",
        "en": "Message is too long",
    },
    "CONVERSATION_NOT_FOUND": {
        "uz": "Suhbat topilmadi",
        "ru": "Диалог не найден",
        "en": "Conversation not found",
    },
    
    # ==================== PROMOTION ERRORS ====================
    "CAMPAIGN_NOT_FOUND": {
        "uz": "Kampaniya topilmadi",
        "ru": "Кампания не найдена",
        "en": "Campaign not found",
    },
    "PACKAGE_NOT_FOUND": {
        "uz": "Paket topilmadi",
        "ru": "Пакет не найден",
        "en": "Package not found",
    },
    "CREATIVE_NOT_FOUND": {
        "uz": "Kreativ topilmadi",
        "ru": "Креатив не найден",
        "en": "Creative not found",
    },
    
    # ==================== SERVER ERRORS ====================
    "INTERNAL_SERVER_ERROR": {
        "uz": "Ichki server xatoligi. Iltimos, keyinroq qaytadan urinib ko'ring",
        "ru": "Внутренняя ошибка сервера. Пожалуйста, попробуйте позже",
        "en": "Internal server error. Please try again later",
    },
    "SERVICE_UNAVAILABLE": {
        "uz": "Xizmat vaqtincha mavjud emas",
        "ru": "Сервис временно недоступен",
        "en": "Service temporarily unavailable",
    },
    "BAD_REQUEST": {
        "uz": "Noto'g'ri so'rov",
        "ru": "Неверный запрос",
        "en": "Bad request",
    },
    "METHOD_NOT_ALLOWED": {
        "uz": "Bu metod ruxsat etilmagan",
        "ru": "Этот метод не разрешён",
        "en": "Method not allowed",
    },

    # ==================== ADDITIONAL (USED IN CODE) ====================
    "ASSET_INVALID": {
        "uz": "Fayl/asset noto'g'ri",
        "ru": "Неверный файл/ресурс",
        "en": "Invalid asset",
    },
    "AUTH_SIGNUP_ERROR": {
        "uz": "Ro'yxatdan o'tishda xatolik yuz berdi",
        "ru": "Ошибка при регистрации",
        "en": "Signup failed",
    },
    "CONTENT_PROFANE": {
        "uz": "Matnda nomaqbul so'zlar bor",
        "ru": "Текст содержит нецензурные слова",
        "en": "Content contains profanity",
    },
    "COVER_KEY_FORBIDDEN": {
        "uz": "Cover rasm kaliti ruxsat etilmagan",
        "ru": "Ключ обложки запрещён",
        "en": "Cover key is forbidden",
    },
    "COVER_URL_NOT_SUPPORTED": {
        "uz": "Cover URL qo'llab-quvvatlanmaydi",
        "ru": "URL обложки не поддерживается",
        "en": "Cover URL is not supported",
    },
    "EMAIL_INVALID": {
        "uz": "Email formati noto'g'ri",
        "ru": "Неверный формат email",
        "en": "Invalid email format",
    },
    "FILE_TYPE_UNSUPPORTED": {
        "uz": "Fayl turi qo'llab-quvvatlanmaydi",
        "ru": "Тип файла не поддерживается",
        "en": "File type is not supported",
    },
    "FREEDOMPAY_NOT_CONFIGURED": {
        "uz": "To'lov tizimi sozlanmagan",
        "ru": "Платёжная система не настроена",
        "en": "Payment provider is not configured",
    },
    "INVALID_STATUS": {
        "uz": "Noto'g'ri status",
        "ru": "Неверный статус",
        "en": "Invalid status",
    },
    "JITSI_CONFIG_MISSING": {
        "uz": "Jitsi sozlamalari topilmadi",
        "ru": "Настройки Jitsi не найдены",
        "en": "Jitsi configuration is missing",
    },
    "KYC_INVALID_CONTENT_TYPE": {
        "uz": "Hujjat fayl turi noto'g'ri",
        "ru": "Неверный тип файла документа",
        "en": "Invalid document content type",
    },
    "KYC_INVALID_DOC_ID": {
        "uz": "Hujjat identifikatori noto'g'ri",
        "ru": "Неверный идентификатор документа",
        "en": "Invalid document id",
    },
    "NOT_TUTOR": {
        "uz": "Bu amal faqat o'qituvchi uchun",
        "ru": "Это действие доступно только преподавателю",
        "en": "This action is for tutors only",
    },
    "NO_PENDING_PAYMENT": {
        "uz": "Kutilayotgan to'lov topilmadi",
        "ru": "Ожидаемый платёж не найден",
        "en": "No pending payment found",
    },
    "NO_SCHEDULE": {
        "uz": "Jadval topilmadi",
        "ru": "Расписание не найдено",
        "en": "Schedule not found",
    },
    "NO_START_DATE": {
        "uz": "Boshlanish sanasi ko'rsatilmagan",
        "ru": "Дата начала не указана",
        "en": "Start date is not set",
    },
    "ONBOARDING_STEP_ORDER": {
        "uz": "Onboarding bosqichlari tartibi noto'g'ri",
        "ru": "Неверный порядок шагов онбординга",
        "en": "Invalid onboarding step order",
    },
    "PHONE_INVALID": {
        "uz": "Telefon raqami formati noto'g'ri",
        "ru": "Неверный формат номера телефона",
        "en": "Invalid phone format",
    },
    "PRESIGN_FAILED": {
        "uz": "Pre-signed URL yaratib bo'lmadi",
        "ru": "Не удалось создать pre-signed URL",
        "en": "Failed to create pre-signed URL",
    },
    "PRESIGN_INVALID": {
        "uz": "Pre-sign parametrlari noto'g'ri",
        "ru": "Неверные параметры pre-sign",
        "en": "Invalid pre-sign parameters",
    },
    "PRESIGN_KEY_FORBIDDEN": {
        "uz": "Kalit ruxsat etilmagan",
        "ru": "Ключ запрещён",
        "en": "Key is forbidden",
    },
    "PRESIGN_PURPOSE_UNSUPPORTED": {
        "uz": "Pre-sign maqsadi qo'llab-quvvatlanmaydi",
        "ru": "Назначение pre-sign не поддерживается",
        "en": "Pre-sign purpose is not supported",
    },
    "PUBLIC_URL_UNAVAILABLE": {
        "uz": "Public URL yaratib bo'lmadi",
        "ru": "Не удалось получить public URL",
        "en": "Public URL is unavailable",
    },
    "SESSION_ENDED": {
        "uz": "Sessiya yakunlangan",
        "ru": "Сессия завершена",
        "en": "Session has ended",
    },
    "TOO_EARLY": {
        "uz": "Hali juda erta",
        "ru": "Слишком рано",
        "en": "Too early",
    },
    "TOO_LATE": {
        "uz": "Juda kech",
        "ru": "Слишком поздно",
        "en": "Too late",
    },
    "TUTOR_INCOMPLETE_PROFILE": {
        "uz": "O'qituvchi profili to'liq emas",
        "ru": "Профиль преподавателя не заполнен",
        "en": "Tutor profile is incomplete",
    },
    "URL_INVALID": {
        "uz": "URL noto'g'ri",
        "ru": "Неверный URL",
        "en": "Invalid URL",
    },
    "USE_PUBLISH_ENDPOINT": {
        "uz": "Kursni e'lon qilish uchun publish endpointdan foydalaning",
        "ru": "Используйте endpoint publish для публикации курса",
        "en": "Use the publish endpoint to publish the course",
    },
    "VERSION_CONFLICT": {
        "uz": "Versiyalar mos kelmadi. Qayta urinib ko'ring",
        "ru": "Конфликт версий. Попробуйте ещё раз",
        "en": "Version conflict. Please retry",
    },

    "PROMO_PACKAGE_KEY_TAKEN": {
        "uz": "Bu promo-paket kaliti allaqachon mavjud",
        "ru": "Этот ключ промо-пакета уже существует",
        "en": "This promo package key already exists",
    },

    "COURSE_SCHEDULE_DUPLICATE": {
        "uz": "Dars jadvalida takrorlangan vaqt bor",
        "ru": "В расписании есть повторяющееся время",
        "en": "Duplicate schedule slot provided",
    },

    "COURSE_STRUCTURE_DRAFT_ONLY": {
        "uz": "Kurs tuzilmasini faqat draft holatda o'zgartirish mumkin",
        "ru": "Структуру курса можно менять только в статусе черновика",
        "en": "Course structure can only be changed in draft status",
    },
}

# Title translations (for RFC7807 problem response)
ERROR_TITLES: dict[str, dict[str, str]] = {
    "AUTH_INVALID_OTP": {
        "uz": "Noto'g'ri OTP kod",
        "ru": "Неверный OTP код",
        "en": "Invalid OTP code",
    },
    "AUTH_OTP_EXPIRED": {
        "uz": "OTP muddati tugagan",
        "ru": "OTP истёк",
        "en": "OTP expired",
    },
    "AUTH_OTP_TOO_MANY_ATTEMPTS": {
        "uz": "Juda ko'p urinish",
        "ru": "Слишком много попыток",
        "en": "Too many OTP attempts",
    },
    "AUTH_OTP_TOO_MANY_SENDS": {
        "uz": "Juda ko'p SMS yuborildi",
        "ru": "Слишком много SMS",
        "en": "Too many OTP send requests",
    },
    "AUTH_OTP_RESEND_COOLDOWN": {
        "uz": "SMS kutish vaqti",
        "ru": "Ожидание SMS",
        "en": "OTP resend cooldown",
    },
    "EMAIL_TAKEN": {
        "uz": "Email band",
        "ru": "Email занят",
        "en": "Email already in use",
    },
    "PHONE_TAKEN": {
        "uz": "Telefon band",
        "ru": "Телефон занят",
        "en": "Phone already in use",
    },
    "VALIDATION_ERROR": {
        "uz": "Validatsiya xatosi",
        "ru": "Ошибка валидации",
        "en": "Validation error",
    },
    "PERMISSION_DENIED": {
        "uz": "Ruxsat berilmagan",
        "ru": "Доступ запрещён",
        "en": "Permission denied",
    },
    "NOT_FOUND": {
        "uz": "Topilmadi",
        "ru": "Не найдено",
        "en": "Not found",
    },
    "ALREADY_ENROLLED": {
        "uz": "Siz allaqachon yozilgansiz",
        "ru": "Вы уже записаны",
        "en": "Already enrolled",
    },
    "ENROLLMENT_CLOSED": {
        "uz": "Ro'yxatdan o'tish yopiq",
        "ru": "Запись закрыта",
        "en": "Enrollment closed",
    },
    "BOOKING_DEPRECATED": {
        "uz": "Bron eskirgan",
        "ru": "Бронирование устарело",
        "en": "Booking deprecated",
    },
    "NOT_PARTICIPANT": {
        "uz": "Ishtirokchi emas",
        "ru": "Не участник",
        "en": "Not a participant",
    },
    "INVALID_STATE": {
        "uz": "Noto'g'ri holat",
        "ru": "Неверное состояние",
        "en": "Invalid state",
    },
    "INVALID_DATETIME": {
        "uz": "Noto'g'ri sana/vaqt",
        "ru": "Неверная дата/время",
        "en": "Invalid datetime",
    },
    "START_IN_PAST": {
        "uz": "Vaqt o'tmishda",
        "ru": "Время в прошлом",
        "en": "Datetime in past",
    },
    "RECEIPT_UNAVAILABLE": {
        "uz": "Chek mavjud emas",
        "ru": "Чек недоступен",
        "en": "Receipt unavailable",
    },

    "PROMO_PACKAGE_KEY_TAKEN": {
        "uz": "Promo-paket kaliti band",
        "ru": "Ключ промо-пакета занят",
        "en": "Promo package key taken",
    },

    "COURSE_SCHEDULE_DUPLICATE": {
        "uz": "Takrorlangan jadval",
        "ru": "Дубликат расписания",
        "en": "Duplicate schedule",
    },

    "COURSE_STRUCTURE_DRAFT_ONLY": {
        "uz": "Kurs draft bo'lishi kerak",
        "ru": "Курс должен быть в черновике",
        "en": "Course must be draft",
    },
    "BOOKING_CONFLICT": {
        "uz": "Bron konflikti",
        "ru": "Конфликт бронирования",
        "en": "Booking conflict",
    },
    "INTERNAL_SERVER_ERROR": {
        "uz": "Server xatosi",
        "ru": "Ошибка сервера",
        "en": "Internal server error",
    },

    # ==================== ADDITIONAL (USED IN CODE) ====================
    "ASSET_INVALID": {
        "uz": "Noto'g'ri fayl",
        "ru": "Неверный файл",
        "en": "Invalid asset",
    },
    "AUTH_SIGNUP_ERROR": {
        "uz": "Ro'yxatdan o'tishda xatolik",
        "ru": "Ошибка регистрации",
        "en": "Signup error",
    },
    "CONTENT_PROFANE": {
        "uz": "Nomaqbul matn",
        "ru": "Нецензурный текст",
        "en": "Profanity",
    },
    "COVER_KEY_FORBIDDEN": {
        "uz": "Cover kaliti taqiqlangan",
        "ru": "Ключ обложки запрещён",
        "en": "Cover key forbidden",
    },
    "COVER_URL_NOT_SUPPORTED": {
        "uz": "Cover URL qo'llab-quvvatlanmaydi",
        "ru": "URL обложки не поддерживается",
        "en": "Cover URL not supported",
    },
    "EMAIL_INVALID": {
        "uz": "Noto'g'ri email",
        "ru": "Неверный email",
        "en": "Invalid email",
    },
    "FILE_TYPE_UNSUPPORTED": {
        "uz": "Fayl turi qo'llab-quvvatlanmaydi",
        "ru": "Тип файла не поддерживается",
        "en": "Unsupported file type",
    },
    "FREEDOMPAY_NOT_CONFIGURED": {
        "uz": "To'lov sozlanmagan",
        "ru": "Оплата не настроена",
        "en": "Payment not configured",
    },
    "INVALID_STATUS": {
        "uz": "Noto'g'ri status",
        "ru": "Неверный статус",
        "en": "Invalid status",
    },
    "JITSI_CONFIG_MISSING": {
        "uz": "Jitsi sozlamalari yo'q",
        "ru": "Нет настроек Jitsi",
        "en": "Jitsi config missing",
    },
    "KYC_INVALID_CONTENT_TYPE": {
        "uz": "Hujjat turi noto'g'ri",
        "ru": "Неверный тип документа",
        "en": "Invalid document type",
    },
    "KYC_INVALID_DOC_ID": {
        "uz": "Noto'g'ri hujjat ID",
        "ru": "Неверный ID документа",
        "en": "Invalid document id",
    },
    "NOT_TUTOR": {
        "uz": "Faqat o'qituvchi uchun",
        "ru": "Только для преподавателя",
        "en": "Tutor only",
    },
    "NO_PENDING_PAYMENT": {
        "uz": "Kutilayotgan to'lov topilmadi",
        "ru": "Ожидаемый платёж не найден",
        "en": "No pending payment",
    },
    "NO_SCHEDULE": {
        "uz": "Jadval yo'q",
        "ru": "Нет расписания",
        "en": "No schedule",
    },
    "NO_START_DATE": {
        "uz": "Boshlanish sanasi yo'q",
        "ru": "Нет даты начала",
        "en": "No start date",
    },
    "ONBOARDING_STEP_ORDER": {
        "uz": "Onboarding tartibi xato",
        "ru": "Неверный порядок шагов",
        "en": "Wrong step order",
    },
    "PHONE_INVALID": {
        "uz": "Noto'g'ri telefon",
        "ru": "Неверный телефон",
        "en": "Invalid phone",
    },
    "PRESIGN_FAILED": {
        "uz": "Pre-sign xatosi",
        "ru": "Ошибка pre-sign",
        "en": "Pre-sign failed",
    },
    "PRESIGN_INVALID": {
        "uz": "Noto'g'ri pre-sign",
        "ru": "Неверный pre-sign",
        "en": "Invalid pre-sign",
    },
    "PRESIGN_KEY_FORBIDDEN": {
        "uz": "Kalit taqiqlangan",
        "ru": "Ключ запрещён",
        "en": "Key forbidden",
    },
    "PRESIGN_PURPOSE_UNSUPPORTED": {
        "uz": "Pre-sign maqsadi qo'llanmaydi",
        "ru": "Назначение не поддерживается",
        "en": "Purpose unsupported",
    },
    "PUBLIC_URL_UNAVAILABLE": {
        "uz": "Public URL yo'q",
        "ru": "Public URL недоступен",
        "en": "Public URL unavailable",
    },
    "SESSION_ENDED": {
        "uz": "Sessiya tugagan",
        "ru": "Сессия завершена",
        "en": "Session ended",
    },
    "TOO_EARLY": {
        "uz": "Juda erta",
        "ru": "Слишком рано",
        "en": "Too early",
    },
    "TOO_LATE": {
        "uz": "Juda kech",
        "ru": "Слишком поздно",
        "en": "Too late",
    },
    "TUTOR_INCOMPLETE_PROFILE": {
        "uz": "Profil to'liq emas",
        "ru": "Профиль не заполнен",
        "en": "Profile incomplete",
    },
    "URL_INVALID": {
        "uz": "Noto'g'ri URL",
        "ru": "Неверный URL",
        "en": "Invalid URL",
    },
    "USE_PUBLISH_ENDPOINT": {
        "uz": "Publish endpoint",
        "ru": "Endpoint publish",
        "en": "Publish endpoint",
    },
    "VERSION_CONFLICT": {
        "uz": "Versiya konflikti",
        "ru": "Конфликт версий",
        "en": "Version conflict",
    },
}


def parse_accept_language(accept_language: str | None) -> str:
    """
    Parse Accept-Language header and return the best matching supported language.
    
    Examples:
        "uz" -> "uz"
        "ru-RU,ru;q=0.9,en;q=0.8" -> "ru"
        "en-US,en;q=0.9" -> "en"
        None or "" -> DEFAULT_LANGUAGE ("uz")
    """
    if not accept_language:
        return DEFAULT_LANGUAGE
    
    # Parse and sort by quality value
    languages_with_q: list[tuple[str, float]] = []
    for part in accept_language.split(","):
        part = part.strip()
        if not part:
            continue
        
        # Split into language and optional quality
        if ";q=" in part:
            lang, q_str = part.split(";q=", 1)
            try:
                q = float(q_str)
            except ValueError:
                q = 1.0
        else:
            lang = part
            q = 1.0
        
        # Normalize: "en-US" -> "en", "ru-RU" -> "ru"
        lang = lang.strip().lower().split("-")[0]
        if lang in SUPPORTED_LANGUAGES:
            languages_with_q.append((lang, q))
    
    if not languages_with_q:
        return DEFAULT_LANGUAGE
    
    # Sort by quality (highest first)
    languages_with_q.sort(key=lambda x: x[1], reverse=True)
    return languages_with_q[0][0]


def get_language_from_request(request) -> str:
    """
    Get language from Django/DRF request object.
    Checks Accept-Language header.
    """
    if request is None:
        return DEFAULT_LANGUAGE
    
    accept_lang = None
    if hasattr(request, "META"):
        accept_lang = request.META.get("HTTP_ACCEPT_LANGUAGE")
    elif hasattr(request, "headers"):
        accept_lang = request.headers.get("Accept-Language")
    
    return parse_accept_language(accept_lang)


def t(code: str, lang: str | None = None, default: str | None = None) -> str:
    """
    Translate error code to message in specified language.
    
    Args:
        code: Error code (e.g., "AUTH_INVALID_OTP")
        lang: Language code ("uz", "ru", "en"). If None, uses DEFAULT_LANGUAGE.
        default: Fallback message if code not found
    
    Returns:
        Translated message string
    """
    lang = lang or DEFAULT_LANGUAGE
    if lang not in SUPPORTED_LANGUAGES:
        lang = DEFAULT_LANGUAGE
    
    messages = ERROR_MESSAGES.get(code)
    if messages:
        return messages.get(lang, messages.get(DEFAULT_LANGUAGE, code))
    
    return default or code


def get_title(code: str, lang: str | None = None) -> str:
    """
    Get translated title for error code (used in RFC7807 'title' field).
    
    Args:
        code: Error code
        lang: Language code
    
    Returns:
        Translated title string
    """
    lang = lang or DEFAULT_LANGUAGE
    if lang not in SUPPORTED_LANGUAGES:
        lang = DEFAULT_LANGUAGE
    
    titles = ERROR_TITLES.get(code)
    if titles:
        return titles.get(lang, titles.get(DEFAULT_LANGUAGE, code))
    
    # Fallback: convert code to readable title
    return code.replace("_", " ").title()


# Thread-local storage for current language (for use in exception handler)
import threading
_language_context = threading.local()


def set_current_language(lang: str):
    """Set current language in thread-local storage."""
    _language_context.lang = lang


def get_current_language() -> str:
    """Get current language from thread-local storage."""
    return getattr(_language_context, "lang", DEFAULT_LANGUAGE)


class LanguageContextMiddleware:
    """
    Middleware to set language context from Accept-Language header.
    Add to MIDDLEWARE in settings.py.
    """
    
    def __init__(self, get_response):
        self.get_response = get_response
    
    def __call__(self, request):
        lang = get_language_from_request(request)
        set_current_language(lang)
        request.lang = lang  # Attach to request for convenience
        response = self.get_response(request)
        return response
