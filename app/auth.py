import hmac
import os

from fastapi import Header, HTTPException


def require(variable: str, authorization: str):
    token = os.getenv(variable, "")
    if not token or not hmac.compare_digest(authorization, f"Bearer {token}"):
        raise HTTPException(401, "A valid bearer token is required")


def customer(authorization: str = Header(default="")):
    require("DEMO_TOKEN", authorization)


def operator(authorization: str = Header(default="")):
    require("OPERATOR_TOKEN", authorization)


def crm(authorization: str = Header(default="")):
    require("CRM_TOKEN", authorization)
