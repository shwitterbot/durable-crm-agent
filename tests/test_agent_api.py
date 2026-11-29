from uuid import uuid4

from fastapi.testclient import TestClient

from app.agent import create_app
from app.extraction import DemoExtractor


def test_api_auth_message_replay_and_missing_session(database):
    with TestClient(create_app(DemoExtractor())) as client:
        assert client.post("/sessions").status_code == 401
        headers = {"Authorization": "Bearer test-user"}
        identity = client.post("/sessions", headers=headers).json()["id"]
        message = {"id": str(uuid4()), "text": "Не работает печать накладной"}
        endpoint = f"/sessions/{identity}/messages"
        assert client.post(endpoint, headers=headers, json=message).json()["state"] == "collecting"
        replay = client.post(endpoint, headers=headers, json=message)
        assert len([item for item in replay.json()["messages"] if item["role"] == "user"]) == 1
        assert (
            client.post(
                endpoint, headers=headers, json={**message, "text": "Совсем другое сообщение"}
            ).status_code
            == 409
        )
        assert (
            client.post(endpoint, headers=headers, json={"id": str(uuid4()), "text": " "}).status_code == 422
        )
        assert client.get(f"/sessions/{uuid4()}", headers=headers).status_code == 404
        assert client.get("/").status_code == 200


def test_bad_extraction_does_not_commit_a_user_turn_or_action(database):
    class BrokenExtractor(DemoExtractor):
        def extract(self, text, previous):
            raise ValueError("Malformed model output")

    with TestClient(create_app(BrokenExtractor())) as client:
        headers = {"Authorization": "Bearer test-user"}
        identity = client.post("/sessions", headers=headers).json()["id"]
        response = client.post(
            f"/sessions/{identity}/messages",
            headers=headers,
            json={"id": str(uuid4()), "text": "Не работает печать anna@example.com"},
        )
        assert response.status_code == 502
        saved = client.get(f"/sessions/{identity}", headers=headers).json()
        assert saved["state"] == "collecting"
        assert saved["actions"] == []
        assert len(saved["messages"]) == 1
