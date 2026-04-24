"""
Tests for core.translations module - multi-language error messages.
"""
import pytest
from core.translations import (
    parse_accept_language,
    get_language_from_request,
    t,
    get_title,
    ERROR_MESSAGES,
    ERROR_TITLES,
    SUPPORTED_LANGUAGES,
    DEFAULT_LANGUAGE,
    set_current_language,
    get_current_language,
)


class TestParseAcceptLanguage:
    """Tests for Accept-Language header parsing."""

    def test_simple_language(self):
        assert parse_accept_language("uz") == "uz"
        assert parse_accept_language("ru") == "ru"
        assert parse_accept_language("en") == "en"

    def test_language_with_region(self):
        assert parse_accept_language("ru-RU") == "ru"
        assert parse_accept_language("en-US") == "en"
        assert parse_accept_language("uz-UZ") == "uz"

    def test_multiple_languages_with_quality(self):
        assert parse_accept_language("ru-RU,ru;q=0.9,en;q=0.8") == "ru"
        assert parse_accept_language("en-US,en;q=0.9,ru;q=0.5") == "en"
        assert parse_accept_language("uz;q=0.5,ru;q=0.9,en;q=0.8") == "ru"

    def test_empty_or_none(self):
        assert parse_accept_language(None) == DEFAULT_LANGUAGE
        assert parse_accept_language("") == DEFAULT_LANGUAGE

    def test_unsupported_language(self):
        assert parse_accept_language("de") == DEFAULT_LANGUAGE
        assert parse_accept_language("fr-FR,fr;q=0.9") == DEFAULT_LANGUAGE

    def test_mixed_supported_unsupported(self):
        # First supported language should be picked
        assert parse_accept_language("de,ru;q=0.8,en;q=0.5") == "ru"


class TestTranslationFunction:
    """Tests for t() translation function."""

    def test_translate_known_code(self):
        assert t("AUTH_INVALID_OTP", "uz") == "OTP kod noto'g'ri"
        assert t("AUTH_INVALID_OTP", "ru") == "Неверный OTP код"
        assert t("AUTH_INVALID_OTP", "en") == "Invalid OTP code"

    def test_translate_unknown_code(self):
        assert t("UNKNOWN_CODE", "uz") == "UNKNOWN_CODE"
        assert t("UNKNOWN_CODE", "ru", default="Fallback") == "Fallback"

    def test_default_language_fallback(self):
        # When language not specified, use default
        assert t("AUTH_INVALID_OTP") == t("AUTH_INVALID_OTP", DEFAULT_LANGUAGE)

    def test_unsupported_language_fallback(self):
        # Unsupported lang should fall back to default
        result = t("AUTH_INVALID_OTP", "de")
        assert result == t("AUTH_INVALID_OTP", DEFAULT_LANGUAGE)


class TestGetTitle:
    """Tests for get_title() function."""

    def test_get_title_known_code(self):
        assert get_title("AUTH_INVALID_OTP", "uz") == "Noto'g'ri OTP kod"
        assert get_title("AUTH_INVALID_OTP", "ru") == "Неверный OTP код"
        assert get_title("AUTH_INVALID_OTP", "en") == "Invalid OTP code"

    def test_get_title_unknown_code(self):
        # Unknown code should return formatted code
        assert get_title("UNKNOWN_CODE", "uz") == "Unknown Code"


class TestLanguageContext:
    """Tests for thread-local language context."""

    def test_set_and_get_language(self):
        set_current_language("ru")
        assert get_current_language() == "ru"
        
        set_current_language("en")
        assert get_current_language() == "en"
        
        set_current_language("uz")
        assert get_current_language() == "uz"


class TestErrorMessagesCompleteness:
    """Tests to ensure all error messages have translations for all languages."""

    def test_all_messages_have_all_languages(self):
        for code, translations in ERROR_MESSAGES.items():
            for lang in SUPPORTED_LANGUAGES:
                assert lang in translations, f"Missing {lang} translation for {code}"
                assert translations[lang], f"Empty {lang} translation for {code}"

    def test_all_titles_have_all_languages(self):
        for code, translations in ERROR_TITLES.items():
            for lang in SUPPORTED_LANGUAGES:
                assert lang in translations, f"Missing {lang} title for {code}"
                assert translations[lang], f"Empty {lang} title for {code}"


class MockRequest:
    """Mock request object for testing."""
    
    def __init__(self, accept_language=None):
        self.META = {}
        if accept_language:
            self.META["HTTP_ACCEPT_LANGUAGE"] = accept_language


class TestGetLanguageFromRequest:
    """Tests for extracting language from request."""

    def test_with_accept_language_header(self):
        request = MockRequest(accept_language="ru")
        assert get_language_from_request(request) == "ru"

    def test_without_accept_language_header(self):
        request = MockRequest()
        assert get_language_from_request(request) == DEFAULT_LANGUAGE

    def test_with_none_request(self):
        assert get_language_from_request(None) == DEFAULT_LANGUAGE
