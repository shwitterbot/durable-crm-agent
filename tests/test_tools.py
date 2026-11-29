from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from app.tools import Tools


def test_create_reuses_supplied_idempotency_key():
    calls = []
    request_id = uuid4()

    def handle(request):
        calls.append(request)
        return httpx.Response(200, json={"id": str(request_id), "status": "open"})

    tools = Tools(httpx.Client(base_url="http://crm", transport=httpx.MockTransport(handle)))
    identity = uuid4()
    args = {
        "customer_id": str(uuid4()),
        "subject": "Ошибка печати",
        "description": "Не работает печать накладной.",
        "priority": "normal",
    }
    assert tools.call("create_request", args, identity) == tools.call("create_request", args, identity)
    assert all(request.headers["Idempotency-Key"] == str(identity) for request in calls)


def test_invalid_arguments_never_reach_network():
    calls = []
    tools = Tools(
        httpx.Client(
            base_url="http://crm", transport=httpx.MockTransport(lambda request: calls.append(request))
        )
    )
    with pytest.raises(ValidationError):
        tools.call("find_customer", {"email": "bad"}, uuid4())
    assert calls == []
