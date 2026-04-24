import pytest
from django.contrib.auth import get_user_model

User = get_user_model()


@pytest.mark.django_db
def test_email_normalized_and_unique_case_insensitive():
    u1 = User.objects.create(phone="+998901112233", email="TestEmail@Example.com")
    assert u1.email == "testemail@example.com"  # normalized lower
    # Attempt different casing duplicate
    with pytest.raises(Exception):  # IntegrityError expected
        User.objects.create(phone="+998901112234", email="testEMAIL@example.com")


@pytest.mark.django_db
def test_blank_email_becomes_null():
    u = User.objects.create(phone="+998901112240", email="   ")
    assert u.email is None


@pytest.mark.django_db
def test_phone_unique():
    User.objects.create(phone="+998901112250")
    with pytest.raises(Exception):  # IntegrityError from unique constraint
        User.objects.create(phone="+998901112250")
