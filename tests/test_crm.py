from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4


def payload():
    return {
        "customer_id": "11111111-1111-1111-1111-111111111111",
        "subject": "Ошибка печати",
        "description": "Не печатается накладная.",
        "priority": "normal",
    }


def test_concurrent_retries_create_one_request(crm, database):
    headers = {"Authorization": "Bearer test-crm", "Idempotency-Key": str(uuid4())}
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(lambda _: crm.post("/requests", json=payload(), headers=headers), range(8)))
    assert all(response.status_code == 200 for response in responses)
    assert len({response.json()["id"] for response in responses}) == 1
    with database.connect() as connection:
        assert connection.execute("SELECT count(*) AS n FROM requests").fetchone()["n"] == 1
    assert (
        crm.post("/requests", headers=headers, json={**payload(), "subject": "Другой запрос"}).status_code
        == 409
    )


def test_crm_auth_and_argument_validation(crm):
    assert crm.get("/customers", params={"email": "anna@example.com"}).status_code == 401
    headers = {"Authorization": "Bearer test-crm"}
    assert crm.get("/customers", params={"email": "invalid"}, headers=headers).status_code == 422
    assert crm.post("/requests", json=payload(), headers=headers).status_code == 422
    assert crm.get(f"/requests/{uuid4()}", headers=headers).status_code == 404
