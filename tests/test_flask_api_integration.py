"""Flask route-level smoke tests against the CI test environment."""

import os
import pytest

if not os.getenv("POSTUREAI_DATABASE_URL"):
    pytest.skip("Flask integration smoke tests run in CI.", allow_module_level=True)

os.environ.setdefault("SECRET_KEY", "ci-only-postureai-test-secret")

from web_app import app


@pytest.fixture()
def client():
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    with app.test_client() as test_client:
        yield test_client


def test_health_endpoint_is_public_and_does_not_require_database(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.get_json()["status"] == "ok"


@pytest.mark.parametrize(
    "path",
    ["/camera_frame", "/api/chatbot/history", "/api/workouts"],
)
def test_private_apis_reject_anonymous_requests(client, path):
    if path == "/camera_frame":
        response = client.post(
            path, data=b"not-a-real-frame", content_type="image/jpeg"
        )
    else:
        response = client.get(path)
    assert response.status_code == 401
    assert response.is_json
