from rest_framework import serializers
from .models import TutorProfile, TutorVideoIntro, TutorQualification
from .services import compute_completeness
from django.contrib.auth import get_user_model
from datetime import datetime
import base64, json
from django.utils.dateparse import parse_datetime

User = get_user_model()


class TutorProfileBasicSerializer(serializers.ModelSerializer):

    class Meta:
        model = TutorProfile
        fields = [
            "first_name", "last_name", "email", "bio",
            "experience_years", "languages", "headline",
            "education_text", "certifications_text",
        ]

    def validate_bio(self, v: str):
        if v and len(v) < 20:
            raise serializers.ValidationError("Bio kamida 20 ta belgi bo‘lishi kerak.")
        return v

    def validate_languages(self, langs):
        if not langs:
            raise serializers.ValidationError("Hech bo‘lmaganda bitta til tanlang.")
        if len(langs) > 10:
            raise serializers.ValidationError("Tillar soni 10 tadan oshmasin.")
        return langs

    # Teaching products are managed via courses; not accepted here

    def validate_email(self, email: str):
        if not email:
            return email
        user = getattr(self.instance, "user", None) or self.context.get("request").user
        # If user's primary email already set and equals case-insensitively, allow
        if user and user.email and user.email.lower() == email.lower():
            return email
        # Otherwise ensure no other account owns it
        exists = User.objects.filter(email__iexact=email).exclude(id=getattr(user, "id", None)).exists()
        if exists:
            # Raise as serializer error; view will return 400, but we prefer 409 pattern in view
            raise serializers.ValidationError("Email already in use")
        return email


class TutorQualificationSerializer(serializers.ModelSerializer):
    certTags = serializers.ListField(
        child=serializers.CharField(max_length=64),
        source="cert_tags",
        required=False,
    )

    class Meta:
        model = TutorProfile
        fields = [
            "education", "certTags", "experience_details",
            "recommendations", "has_online_experience",
        ]

    def validate_education(self, v: str):
        if v and len(v) < 10:
            raise serializers.ValidationError("Ta’lim maydoni juda qisqa.")
        return v

    def validate_experience_details(self, v: str):
        # Keep validation consistent with TutorProfile.is_qualification_complete()
        if v and len(v) < 20:
            raise serializers.ValidationError("Tajriba tafsilotlari kamida 20 ta belgi bo‘lishi kerak.")
        return v


class TutorProfileOutSerializer(serializers.Serializer):
    id = serializers.IntegerField(source="user_id")
    firstName = serializers.CharField(source="first_name")
    lastName = serializers.CharField(source="last_name")
    email = serializers.EmailField()
    phone = serializers.CharField(source="user.phone")
    headline = serializers.CharField()
    avatarUrl = serializers.URLField(source="avatar_url")
    experienceYears = serializers.CharField(source="experience_years")
    bio = serializers.CharField()
    educationText = serializers.CharField(source="education_text")
    certificationsText = serializers.CharField(source="certifications_text")
    updatedAt = serializers.DateTimeField(source="updated_at")

class VideoIntroSerializer(serializers.ModelSerializer):
    class Meta:
        model = TutorVideoIntro
        fields = ["status", "url", "duration_sec", "thumb_url"]


class SubjectsBlockSerializer(serializers.Serializer):
    offers = serializers.ListField(child=serializers.DictField(), required=False)
    courses = serializers.ListField(child=serializers.DictField(), required=False)
    examTags = serializers.ListField(child=serializers.CharField())
    levelTags = serializers.ListField(child=serializers.CharField())


class QualDocSerializer(serializers.ModelSerializer):
    class Meta:
        model = TutorQualification
        fields = ["id", "name", "type", "file_url", "size", "issuer", "year"]


class ProfileScreenSerializer(serializers.Serializer):
    profile = TutorProfileOutSerializer()
    videoIntro = VideoIntroSerializer(allow_null=True)
    subjects = SubjectsBlockSerializer()
    qualDocs = QualDocSerializer(many=True)
    completeness = serializers.DictField()
    publicPreview = serializers.DictField()


class AvatarUpdateSerializer(serializers.Serializer):
    assetId = serializers.CharField(max_length=64, required=False, allow_blank=True)
    key = serializers.CharField(max_length=512, required=False)
    url = serializers.URLField(required=False)

    def validate(self, attrs):
        if not (attrs.get("assetId") or attrs.get("key") or attrs.get("url")):
            raise serializers.ValidationError({"nonFieldErrors": ["assetId or key or url is required"]})
        return attrs


class VideoIntroUpdateSerializer(serializers.Serializer):
    assetId = serializers.CharField(max_length=64, required=False, allow_blank=True)
    key = serializers.CharField(max_length=512, required=False)
    url = serializers.URLField(required=False)

    def validate(self, attrs):
        if not (attrs.get("assetId") or attrs.get("key") or attrs.get("url")):
            raise serializers.ValidationError({"nonFieldErrors": ["assetId or key or url is required"]})
        return attrs


class TeachingTagsSerializer(serializers.Serializer):
    levels = serializers.ListField(child=serializers.CharField(max_length=32), allow_empty=True)
    examTags = serializers.ListField(child=serializers.CharField(max_length=32), allow_empty=True)

class PublicPreviewSerializer(serializers.Serializer):
    isPublishable = serializers.BooleanField()
    blockingReasons = serializers.ListField(child=serializers.CharField())


def public_preview(tp: TutorProfile):
    reasons = []
    if not (tp.first_name and tp.last_name):
        reasons.append("name_required")
    if not tp.headline:
        reasons.append("headline_required")
    if not tp.avatar_url:
        reasons.append("avatar_required")
    if not (tp.bio and len(tp.bio) >= 120):
        reasons.append("bio_too_short")
    # Monthly courses are the only teaching products now
    if not tp.group_courses.filter(status__in=["published", "in_progress", "full"]).exists():
        reasons.append("no_course")
    if tp.kyc_status not in ("not_required", "verified"):
        reasons.append("kyc_required")
    return {"isPublishable": len(reasons) == 0, "blockingReasons": reasons}


# ---------------- Public Search Serializers -----------------

class TutorSearchItemSerializer(serializers.Serializer):
    id = serializers.IntegerField(source="user_id")
    fullName = serializers.SerializerMethodField()
    hasIndividualOffer = serializers.BooleanField()
    hasGroupCourse = serializers.BooleanField()
    subjects = serializers.ListField(child=serializers.CharField())
    headline = serializers.CharField()
    description = serializers.CharField(source="bio")
    monthlyPriceUzs = serializers.IntegerField(source="monthly_price_uzs")
    rating = serializers.DecimalField(max_digits=3, decimal_places=2)
    reviewsCount = serializers.IntegerField(source="reviews_count")
    studentsCount = serializers.IntegerField(source="students_count")
    lessonsCount = serializers.IntegerField(source="lessons_count")
    languages = serializers.ListField(child=serializers.CharField())
    levels = serializers.ListField(child=serializers.CharField())
    isVerified = serializers.BooleanField()
    isOnline = serializers.BooleanField()
    availabilitySummary = serializers.DictField()
    badges = serializers.ListField(child=serializers.CharField())
    media = serializers.DictField()

    def get_fullName(self, obj: TutorProfile):
        # Support both model instance and pre-built dict item
        if isinstance(obj, dict):
            first = obj.get("first_name") or ""
            last = obj.get("last_name") or ""
        else:  # model or any object with attributes
            first = getattr(obj, "first_name", "") or ""
            last = getattr(obj, "last_name", "") or ""
        full = f"{first} {last}".strip()
        return full or first or last or ""


class TutorSearchCursorSerializer(serializers.Serializer):
    cursor = serializers.CharField(required=False, allow_blank=True)
    limit = serializers.IntegerField(required=False, min_value=1, max_value=50, default=20)
    q = serializers.CharField(required=False, allow_blank=True, max_length=120)
    subject = serializers.CharField(required=False, allow_blank=True, max_length=64)
    level = serializers.CharField(required=False, allow_blank=True, max_length=32)
    lang = serializers.CharField(required=False, allow_blank=True, max_length=8)
    priceMin = serializers.IntegerField(required=False, min_value=0)
    priceMax = serializers.IntegerField(required=False, min_value=0)
    ratingMin = serializers.IntegerField(required=False, min_value=0, max_value=5)
    availableAt = serializers.CharField(required=False, allow_blank=True, max_length=32)
    sort = serializers.ChoiceField(required=False, choices=["relevance", "rating", "price_low", "price_high"], default="relevance")

    def validate(self, attrs):
        pmin = attrs.get("priceMin")
        pmax = attrs.get("priceMax")
        if pmin is not None and pmax is not None and pmin > pmax:
            raise serializers.ValidationError({"priceMin": ["priceMin <= priceMax bo‘lishi kerak"], "priceMax": ["priceMax >= priceMin bo‘lishi kerak"]})
        # availableAt validation
        avail = attrs.get("availableAt")
        if avail:
            if avail not in {"today", "this_week", "online_now"}:
                # attempt parse ISO datetime
                dt = parse_datetime(avail)
                if not dt:
                    raise serializers.ValidationError({"availableAt": ["today|this_week|online_now yoki ISO datetime"]})
        # cursor base64 json validation (optional)
        cur = attrs.get("cursor")
        if cur:
            try:
                data = json.loads(base64.b64decode(cur + "==").decode("utf-8"))
                if not isinstance(data, dict) or "id" not in data:
                    raise ValueError
            except Exception:
                raise serializers.ValidationError({"cursor": ["Invalid cursor"]})
        return attrs


class TutorSearchOutSerializer(serializers.Serializer):
    items = TutorSearchItemSerializer(many=True)
    cursor = serializers.DictField()
    facets = serializers.DictField()
