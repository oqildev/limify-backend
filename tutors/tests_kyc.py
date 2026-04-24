import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from core.utils_files import build_key
from tutors.models import TutorKycDocument, TutorProfile


@pytest.mark.django_db
def test_tutor_kyc_attach_creates_doc_and_sets_pending():
    User = get_user_model()
    u = User.objects.create_user(phone="+998900000099", password="pass12345")
    tp = TutorProfile.objects.create(user=u)

    api = APIClient()

    key = build_key("private", "kyc", str(u.id), "document", "passport.bin")
    resp = api.post(
        "/v1/tutors/kyc",
        {
            "docId": "document",
            "key": key,
            "filename": "passport.png",
            "contentType": "image/png",
            "sizeBytes": 123,
        },
        format="json",
    )
    assert resp.status_code == 401  # not authenticated

    api.force_authenticate(user=u)

    resp = api.post(
        "/v1/tutors/kyc",
        {
            "docId": "document",
            "key": key,
            "filename": "passport.png",
            "contentType": "image/png",
            "sizeBytes": 123,
        },
        format="json",
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["docId"] == "document"
    assert data["key"] == key
    assert data["status"] == "pending"

    tp.refresh_from_db()
    assert tp.kyc_status == "pending"

    doc = TutorKycDocument.objects.get(tutor=tp, key=key)
    assert doc.key == key
    assert doc.filename == "passport.png"
    assert doc.content_type == "image/png"
    assert int(doc.size_bytes) == 123

    resp = api.get("/v1/tutors/kyc")
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) == 1
    assert items[0]["docId"] == "document"


@pytest.mark.django_db
def test_tutor_kyc_attach_rejects_foreign_key_prefix():
    User = get_user_model()
    u1 = User.objects.create_user(phone="+998900000101", password="pass12345")
    u2 = User.objects.create_user(phone="+998900000102", password="pass12345")

    tp1 = TutorProfile.objects.create(user=u1)
    TutorProfile.objects.create(user=u2)

    api = APIClient()
    api.force_authenticate(user=u1)

    foreign_key = build_key("private", "kyc", str(u2.id), "document", "x.bin")
    resp = api.post(
        "/v1/tutors/kyc",
        {"docId": "document", "key": foreign_key},
        format="json",
    )
    assert resp.status_code == 400
    assert "Invalid key" in resp.json().get("detail", "")

    assert TutorKycDocument.objects.filter(tutor=tp1).count() == 0


@pytest.mark.django_db
def test_tutor_kyc_attach_rejects_invalid_doc_id():
    User = get_user_model()
    u = User.objects.create_user(phone="+998900000201", password="pass12345")
    TutorProfile.objects.create(user=u)

    api = APIClient()
    api.force_authenticate(user=u)

    key = build_key("private", "kyc", str(u.id), "document", "something.bin")
    resp = api.post(
        "/v1/tutors/kyc",
        {"docId": "not_a_real_type", "key": key},
        format="json",
    )
    assert resp.status_code == 400
    body = resp.json()
    assert body.get("code") == "KYC_INVALID_DOC_ID"


@pytest.mark.django_db
def test_tutor_kyc_attach_rejects_invalid_content_type():
    User = get_user_model()
    u = User.objects.create_user(phone="+998900000202", password="pass12345")
    TutorProfile.objects.create(user=u)

    api = APIClient()
    api.force_authenticate(user=u)

    key = build_key("private", "kyc", str(u.id), "document", "file.bin")
    resp = api.post(
        "/v1/tutors/kyc",
        {"docId": "document", "key": key, "contentType": "application/octet-stream"},
        format="json",
    )
    assert resp.status_code == 400
    body = resp.json()
    assert body.get("code") == "KYC_INVALID_CONTENT_TYPE"


@pytest.mark.django_db
def test_tutor_kyc_presign_returns_upload_headers():
    User = get_user_model()
    u = User.objects.create_user(phone="+998900000203", password="pass12345")
    TutorProfile.objects.create(user=u)

    api = APIClient()
    api.force_authenticate(user=u)

    resp = api.post(
        "/v1/tutors/kyc/presign",
        {
            "docId": "document",
            "filename": "passport.pdf",
            "contentType": "application/pdf",
            "contentLength": 12345,
        },
        format="json",
    )

    assert resp.status_code == 200
    data = resp.json()
    assert "uploadUrl" in data
    assert "uploadHeaders" in data
    assert data["uploadHeaders"]["Content-Type"] == "application/pdf"
    assert data["uploadHeaders"]["Cache-Control"] == "private, max-age=0, no-cache"
