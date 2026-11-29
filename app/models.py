from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Email = str


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Draft(StrictModel):
    email: str | None = Field(default=None, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=200)
    subject: str | None = Field(default=None, min_length=3, max_length=120)
    description: str | None = Field(default=None, min_length=10, max_length=2000)
    priority: Literal["normal", "urgent"] | None = None


class Message(StrictModel):
    id: UUID
    text: str = Field(min_length=1, max_length=2000)


class FindCustomer(StrictModel):
    email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=200)


class CreateRequest(StrictModel):
    customer_id: UUID
    subject: str = Field(min_length=3, max_length=120)
    description: str = Field(min_length=10, max_length=2000)
    priority: Literal["normal", "urgent"]


class GetStatus(StrictModel):
    request_id: UUID


class Approval(StrictModel):
    approved: bool
