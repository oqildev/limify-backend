from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from messaging.models import Message
from students.models import StudentProfile
from uuid import UUID


@pytest.mark.django_db
def test_direct_message_publish_payload_matches_realtime_contract(monkeypatch):
    user_model = get_user_model()
    tutor_user = user_model.objects.create_user(phone="+998901120001", password="pass12345")
    student_user = user_model.objects.create_user(phone="+998901120002", password="pass12345")
    StudentProfile.objects.create(user=student_user, avatar_url="https://cdn.example.com/avatars/student-1.jpg")

    calls: list[dict] = []

    def _fake_publish_chat_event(*, event_type, conversation_id, payload, raw=None, sender_user_id=None):
        calls.append(
            {
                "event_type": event_type,
                "conversation_id": str(conversation_id),
                "payload": payload,
                "raw": raw,
                "sender_user_id": sender_user_id,
            }
        )
        return 1

    monkeypatch.setattr("messaging.views.publish_chat_event", _fake_publish_chat_event)
    monkeypatch.setattr("messaging.views.transaction.on_commit", lambda fn: fn())

    api = APIClient()
    api.force_authenticate(user=student_user)

    conv_resp = api.post(
        "/v1/conversations/create",
        {"tutorId": tutor_user.id, "studentId": student_user.id},
        format="json",
    )
    assert conv_resp.status_code == 201
    conversation_id = conv_resp.json()["id"]

    msg_resp = api.post(
        f"/v1/conversations/{conversation_id}/messages",
        {"body": "Salom realtime"},
        format="json",
    )
    assert msg_resp.status_code == 201

    assert len(calls) == 1
    event = calls[0]
    assert event["event_type"] == "message:new"
    assert event["conversation_id"] == conversation_id

    payload = event["payload"]
    assert payload["conversationId"] == conversation_id
    assert payload["body"] == "Salom realtime"
    assert payload["content"] == "Salom realtime"
    assert payload["id"] == payload["messageId"]
    assert payload["sender"]["uuid"]
    UUID(payload["sender"]["uuid"])
    assert payload["sender"]["role"] == "student"
    assert payload["sender"]["avatarUrl"] == "https://cdn.example.com/avatars/student-1.jpg"

    list_resp = api.get("/v1/conversations")
    assert list_resp.status_code == 200
    items = list_resp.json().get("items", [])
    assert items
    peer = items[0]["peer"]
    assert peer["uuid"]
    UUID(peer["uuid"])


@pytest.mark.django_db
def test_direct_message_allows_attachment_only_payload(monkeypatch):
    user_model = get_user_model()
    tutor_user = user_model.objects.create_user(phone="+998901120003", password="pass12345")
    student_user = user_model.objects.create_user(phone="+998901120004", password="pass12345")

    monkeypatch.setattr("messaging.views.transaction.on_commit", lambda fn: fn())
    monkeypatch.setattr("messaging.views.publish_chat_event", lambda **kwargs: 1)

    api = APIClient()
    api.force_authenticate(user=student_user)

    conv_resp = api.post(
        "/v1/conversations/create",
        {"tutorId": tutor_user.id, "studentId": student_user.id},
        format="json",
    )
    assert conv_resp.status_code == 201
    conversation_id = conv_resp.json()["id"]

    msg_resp = api.post(
        f"/v1/conversations/{conversation_id}/messages",
        {
            "body": "",
            "attachmentKey": f"private/chat/{conversation_id}/tmp/test.jpg",
            "attachmentType": "image/jpeg",
            "attachmentName": "test.jpg",
        },
        format="json",
    )

    assert msg_resp.status_code == 201
    message_id = msg_resp.json()["messageId"]
    message = Message.objects.get(id=message_id)
    assert message.body == ""
    assert message.attachment_key.endswith("test.jpg")


@pytest.mark.django_db
def test_direct_message_rejects_when_body_and_attachment_missing():
    user_model = get_user_model()
    tutor_user = user_model.objects.create_user(phone="+998901120005", password="pass12345")
    student_user = user_model.objects.create_user(phone="+998901120006", password="pass12345")

    api = APIClient()
    api.force_authenticate(user=student_user)

    conv_resp = api.post(
        "/v1/conversations/create",
        {"tutorId": tutor_user.id, "studentId": student_user.id},
        format="json",
    )
    assert conv_resp.status_code == 201
    conversation_id = conv_resp.json()["id"]

    msg_resp = api.post(
        f"/v1/conversations/{conversation_id}/messages",
        {"body": ""},
        format="json",
    )

    assert msg_resp.status_code == 400


@pytest.mark.django_db
def test_presign_download_can_force_attachment_disposition(monkeypatch):
    user_model = get_user_model()
    tutor_user = user_model.objects.create_user(phone="+998901120007", password="pass12345")
    student_user = user_model.objects.create_user(phone="+998901120008", password="pass12345")

    captured: dict = {}

    def _fake_generate_presigned_s3_url(**kwargs):
        captured.update(kwargs)
        return "https://example.com/presigned"

    monkeypatch.setattr("messaging.views.generate_presigned_s3_url", _fake_generate_presigned_s3_url)

    api = APIClient()
    api.force_authenticate(user=student_user)

    conv_resp = api.post(
        "/v1/conversations/create",
        {"tutorId": tutor_user.id, "studentId": student_user.id},
        format="json",
    )
    assert conv_resp.status_code == 201
    conversation_id = conv_resp.json()["id"]
    key = f"private/chat/{conversation_id}/tmp/demo.jpg"

    resp = api.get(
        f"/v1/conversations/{conversation_id}/attachments/presign-download",
        {"key": key, "download": "1", "filename": "demo.jpg"},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["url"] == "https://example.com/presigned"
    assert body["disposition"] == "attachment"
    assert body["filename"] == "demo.jpg"
    assert captured["key"] == key
    assert captured["response_content_disposition"] == 'attachment; filename="demo.jpg"'
