import pytest
from rest_framework.test import APIClient


@pytest.mark.django_db
def test_levels_unknown_scheme_returns_problem_format():
    api = APIClient()

    resp = api.get("/v1/subjects/levels?scheme=UNKNOWN")

    assert resp.status_code == 400
    assert resp["Content-Type"].startswith("application/problem+json")
    body = resp.json()
    for key in ("type", "title", "status", "detail", "code"):
        assert key in body
    assert body["status"] == 400


@pytest.mark.django_db
def test_subject_levels_not_found_returns_problem_format():
    api = APIClient()

    resp = api.get("/v1/subjects/not-existing-subject/levels")

    assert resp.status_code == 404
    assert resp["Content-Type"].startswith("application/problem+json")
    body = resp.json()
    for key in ("type", "title", "status", "detail", "code"):
        assert key in body
    assert body["status"] == 404