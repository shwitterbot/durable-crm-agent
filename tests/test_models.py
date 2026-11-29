from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.models import CreateRequest, Draft


def test_invalid_tool_arguments_are_rejected():
    with pytest.raises(ValidationError):
        Draft(email="not-an-email")
    with pytest.raises(ValidationError):
        CreateRequest(customer_id=uuid4(), subject="x", description="short", priority="critical")
    with pytest.raises(ValidationError):
        Draft(admin_override=True)


def test_draft_can_hold_partial_fields():
    assert Draft(email="anna@example.com").subject is None
