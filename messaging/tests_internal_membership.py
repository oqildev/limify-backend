from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from messaging.models import Conversation


@pytest.mark.django_db
def test_internal_membership_accepts_numeric_user_id_path():
    User = get_user_model()
    tutor = User.objects.create_user(phone="+998901130001", password="pass12345")
    student = User.objects.create_user(phone="+998901130002", password="pass12345")
    conv = Conversation.objects.create(tutor=tutor, student=student)

    api = APIClient()
    resp = api.get(f"/v1/internal/conversations/{conv.public_id}/members/{student.id}/")

    assert resp.status_code == 200
    assert resp.json()["isMember"] is True


@pytest.mark.django_db
def test_internal_membership_accepts_uuid_user_id_path():
    User = get_user_model()
    tutor = User.objects.create_user(phone="+998901130003", password="pass12345")
    student = User.objects.create_user(phone="+998901130004", password="pass12345")
    conv = Conversation.objects.create(tutor=tutor, student=student)

    api = APIClient()
    resp = api.get(f"/v1/internal/conversations/{conv.public_id}/members/{student.uuid}/")

    assert resp.status_code == 200
    body = resp.json()
    assert body["isMember"] is True
    assert body["conversationId"] == str(conv.public_id)


@pytest.mark.django_db
def test_internal_membership_uuid_non_member_returns_false():
    User = get_user_model()
    tutor = User.objects.create_user(phone="+998901130005", password="pass12345")
    student = User.objects.create_user(phone="+998901130006", password="pass12345")
    outsider = User.objects.create_user(phone="+998901130007", password="pass12345")
    conv = Conversation.objects.create(tutor=tutor, student=student)

    api = APIClient()
    resp = api.get(f"/v1/internal/conversations/{conv.public_id}/members/{outsider.uuid}/")

    assert resp.status_code == 200
    assert resp.json()["isMember"] is False
