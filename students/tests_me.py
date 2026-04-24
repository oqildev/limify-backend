import pytest
from django.contrib.auth import get_user_model

from students.models import StudentProfile


User = get_user_model()


@pytest.mark.django_db
def test_patch_students_me_syncs_user_name_fields(client):
    user = User.objects.create(
        phone="+998901230099",
        first_name="OldFirst",
        last_name="OldLast",
    )
    StudentProfile.objects.create(
        user=user,
        first_name="OldFirst",
        last_name="OldLast",
    )

    client.force_authenticate(user=user)
    resp = client.patch(
        "/v1/students/me",
        {"firstName": "NewFirst", "lastName": "NewLast"},
        format="json",
    )

    assert resp.status_code == 200, resp.data

    user.refresh_from_db()
    profile = user.student_profile

    assert user.first_name == "NewFirst"
    assert user.last_name == "NewLast"
    assert profile.first_name == "NewFirst"
    assert profile.last_name == "NewLast"
