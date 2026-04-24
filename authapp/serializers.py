# authapp/serializers.py
from rest_framework import serializers

class SignupStartSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=[("student", "student"), ("tutor", "tutor")])
    # Common
    phone = serializers.CharField()
    password = serializers.CharField(min_length=8)
    acceptTerms = serializers.BooleanField()
    # Student-only (tutor uchun optional)
    firstName = serializers.CharField(min_length=2, max_length=60, required=False, allow_blank=True)
    lastName = serializers.CharField(min_length=2, max_length=60, required=False, allow_blank=True)
    birthDate = serializers.DateField(required=False)
    location = serializers.CharField(max_length=120, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)

    def validate_email(self, value):
        """Case-insensitive uniqueness check before starting signup.

        We allow empty/omitted email. If provided, we ensure no other user
        already owns it (case-insensitive). The service layer repeats a similar
        guard, but doing it here gives earlier feedback and avoids creating
        redundant signup sessions.
        """
        if not value:
            return value
        from django.contrib.auth import get_user_model
        User = get_user_model()
        if User.objects.filter(email__iexact=value.strip()).exists():
            raise serializers.ValidationError("Email already in use")
        return value

    def validate(self, attrs):
        role = attrs.get("role")
        # Student uchun majburiy maydonlar
        if role == "student":
            missing = []
            for f in ("firstName", "lastName", "birthDate", "location", "email"):
                if not attrs.get(f):
                    missing.append(f)
            if missing:
                raise serializers.ValidationError({f: ["This field is required for student"] for f in missing})
        # Tutor uchun faqat phone/password/acceptTerms kifoya – qolganlar onboardingda
        return attrs

class SignupResendSerializer(serializers.Serializer):
    signupToken = serializers.CharField()

class SignupVerifySerializer(serializers.Serializer):
    signupToken = serializers.CharField()
    # Exactly 6 digits
    code = serializers.RegexField(regex=r"^[0-9]{6}$", min_length=6, max_length=6)
    deviceId = serializers.CharField(required=False, allow_blank=True)

class LoginSerializer(serializers.Serializer):
    phone = serializers.CharField()
    password = serializers.CharField()
    rememberMe = serializers.BooleanField(required=False)
    deviceId = serializers.CharField(required=False, allow_blank=True)
