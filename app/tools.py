import os
from uuid import UUID

import httpx
from pydantic import BaseModel

from .models import CreateRequest, FindCustomer, GetStatus


class Customer(BaseModel):
    id: UUID
    email: str
    name: str


class RequestStatus(BaseModel):
    id: UUID
    status: str


class Tools:
    def __init__(self, client=None):
        self.client = client or httpx.Client(
            base_url=os.environ["CRM_URL"],
            timeout=3,
            headers={"Authorization": f"Bearer {os.environ['CRM_TOKEN']}"},
        )

    def call(self, name: str, args: dict, identity) -> dict | None:
        if name == "find_customer":
            parsed = FindCustomer.model_validate(args)
            response = self.client.get("/customers", params={"email": parsed.email.lower()})
            response.raise_for_status()
            body = response.json()
            return Customer.model_validate(body).model_dump(mode="json") if body else None
        if name == "create_request":
            parsed = CreateRequest.model_validate(args)
            response = self.client.post(
                "/requests", json=parsed.model_dump(mode="json"), headers={"Idempotency-Key": str(identity)}
            )
        elif name == "get_status":
            parsed = GetStatus.model_validate(args)
            response = self.client.get(f"/requests/{parsed.request_id}")
        else:
            raise ValueError("Unknown tool")
        response.raise_for_status()
        result = RequestStatus.model_validate(response.json())
        if name == "get_status" and result.id != parsed.request_id:
            raise ValueError("CRM returned a different request")
        return result.model_dump(mode="json")

    def close(self):
        self.client.close()
