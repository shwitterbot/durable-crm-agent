import os

import pytest
from fastapi.testclient import TestClient

from app import db
from app.crm import app as crm_app


@pytest.fixture
def database(monkeypatch):
    dsn = os.getenv("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")
    monkeypatch.setenv("DATABASE_URL", dsn)
    monkeypatch.setenv("CRM_TOKEN", "test-crm")
    monkeypatch.setenv("DEMO_TOKEN", "test-user")
    monkeypatch.setenv("OPERATOR_TOKEN", "test-operator")
    db.initialize()
    with db.connect() as connection:
        connection.execute("TRUNCATE tool_calls,actions,messages,sessions,requests CASCADE")
    return db


@pytest.fixture
def crm(database):
    with TestClient(crm_app) as client:
        yield client
