from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app import jobs, state
from app.agent import create_app
from app.extraction import DemoExtractor
from app.models import Message
from app.tools import Tools
from app.worker import run_once

TEXT = "Не работает печать накладной, anna@example.com"


def bridge(crm, lose_first=False):
    lost = False

    def handle(request):
        nonlocal lost
        response = crm.request(
            request.method, str(request.url), content=request.content, headers=dict(request.headers)
        )
        if request.method == "POST" and lose_first and not lost:
            lost = True
            raise httpx.ReadTimeout("Response lost after CRM commit", request=request)
        return httpx.Response(response.status_code, content=response.content, headers=response.headers)

    return Tools(
        httpx.Client(
            base_url="http://testserver",
            headers={"Authorization": "Bearer test-crm"},
            transport=httpx.MockTransport(handle),
        )
    )


def start(text=TEXT):
    session = state.new_session()
    state.submit(session["id"], Message(id=uuid4(), text=text), DemoExtractor())
    return session["id"]


def test_timeout_after_commit_replays_without_duplicate(crm, database):
    identity = start()
    tools = bridge(crm, lose_first=True)
    for _ in range(4):
        run_once(tools, backoff=0)
    result = state.session(identity)
    assert result["state"] == "completed"
    (create,) = [action for action in result["actions"] if action["tool"] == "create_request"]
    assert create["attempts"] == 2
    assert [call["outcome"] for call in create["calls"]] == ["error", "success"]
    with database.connect() as connection:
        assert connection.execute("SELECT count(*) AS n FROM requests").fetchone()["n"] == 1
    assert str(result["request_id"]) in result["messages"][-1]["text"]


def test_operator_approval_is_enforced(crm, database):
    identity = start("Срочно, " + TEXT)
    tools = bridge(crm)
    run_once(tools)
    assert state.session(identity)["state"] == "awaiting_approval"
    assert not run_once(tools)
    with TestClient(create_app(DemoExtractor())) as client:
        url = f"/sessions/{identity}/approval"
        assert (
            client.post(
                url, json={"approved": True}, headers={"Authorization": "Bearer test-user"}
            ).status_code
            == 401
        )
        assert (
            client.post(
                url, json={"approved": True}, headers={"Authorization": "Bearer test-operator"}
            ).status_code
            == 200
        )
        assert (
            client.post(
                url, json={"approved": True}, headers={"Authorization": "Bearer test-operator"}
            ).status_code
            == 409
        )
    run_once(tools)
    run_once(tools)
    assert state.session(identity)["state"] == "completed"


def test_rejection_never_creates_request(crm, database):
    identity = start("Срочно, " + TEXT)
    tools = bridge(crm)
    run_once(tools)
    state.approve(identity, False)
    assert not run_once(tools)
    assert state.session(identity)["state"] == "rejected"
    with database.connect() as connection:
        assert connection.execute("SELECT count(*) AS n FROM requests").fetchone()["n"] == 0


def test_clarification_and_message_replay(database):
    identity = state.new_session()["id"]
    parser = DemoExtractor()
    first = Message(id=uuid4(), text="Не работает печать накладной")
    assert state.submit(identity, first, parser)["state"] == "collecting"
    assert state.submit(identity, first, parser)["state"] == "collecting"
    with pytest.raises(state.Conflict):
        state.submit(identity, first.model_copy(update={"text": "Другой текст"}), parser)
    result = state.submit(identity, Message(id=uuid4(), text="anna@example.com"), parser)
    assert result["state"] == "queued"
    assert len(result["actions"]) == 1


def test_unknown_customer_requires_human(crm, database):
    identity = start(TEXT.replace("anna@example.com", "missing@example.com"))
    run_once(bridge(crm))
    result = state.session(identity)
    assert result["state"] == "needs_human"
    assert len(result["actions"]) == 1


def test_expired_lease_fences_stale_worker(database):
    identity = start()
    first = jobs.claim(30)
    assert jobs.claim() is None
    with database.connect() as connection:
        connection.execute(
            "UPDATE actions SET lease_until=now()-interval '1 second' WHERE id=%s", (first["id"],)
        )
    second = jobs.claim()
    assert first["id"] == second["id"]
    assert first["lease_token"] != second["lease_token"]
    assert not jobs.complete(first, None)
    assert jobs.complete(second, None)
    assert state.session(identity)["state"] == "needs_human"
    assert state.session(identity)["actions"][0]["calls"][0]["outcome"] == "lease_expired"


def test_retry_budget_is_bounded(database):
    identity = start()

    def handle(request):
        raise httpx.ConnectError("Offline", request=request)

    tools = Tools(httpx.Client(base_url="http://crm", transport=httpx.MockTransport(handle)))
    for _ in range(7):
        run_once(tools, backoff=0)
    result = state.session(identity)
    assert result["state"] == "needs_human"
    assert result["actions"][0]["attempts"] == 5
    assert result["actions"][0]["state"] == "dead"


def test_concurrent_turns_do_not_overwrite_each_other(database):
    barrier = Barrier(2)

    class SlowExtractor(DemoExtractor):
        def extract(self, text, previous):
            barrier.wait(timeout=5)
            return super().extract(text, previous)

    identity = state.new_session()["id"]

    def send(_):
        try:
            state.submit(identity, Message(id=uuid4(), text=TEXT), SlowExtractor())
            return "ok"
        except state.Conflict:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(send, range(2))) == ["conflict", "ok"]
    result = state.session(identity)
    assert len(result["actions"]) == 1
    assert len([message for message in result["messages"] if message["role"] == "user"]) == 1


def test_turn_order_uses_database_sequence(database):
    identity = state.new_session()["id"]
    result = state.submit(identity, Message(id=uuid4(), text="Не работает печать накладной"), DemoExtractor())
    assert [message["role"] for message in result["messages"]] == ["assistant", "user", "assistant"]


def test_demo_worker_can_target_one_session(database):
    first, second = start(), start()
    action = jobs.claim(session_id=second)
    assert action["session_id"] == second
    assert state.session(first)["actions"][0]["attempts"] == 0
