from contextlib import asynccontextmanager
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, HTTPException
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from . import auth, db
from .models import CreateRequest, FindCustomer


@asynccontextmanager
async def lifespan(app):
    db.initialize()
    yield


app = FastAPI(title="Training CRM", lifespan=lifespan, dependencies=[Depends(auth.crm)])


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/customers")
def find_customer(email: str):
    try:
        args = FindCustomer(email=email)
    except ValidationError as error:
        raise HTTPException(422, "Invalid email") from error
    with db.connect() as connection:
        return connection.execute(
            "SELECT id,email,name FROM customers WHERE email=lower(%s)", (args.email,)
        ).fetchone()


@app.post("/requests")
def create_request(body: CreateRequest, idempotency_key: UUID = Header()):
    payload = body.model_dump(mode="json")
    with db.connect() as connection:
        if not connection.execute("SELECT id FROM customers WHERE id=%s", (body.customer_id,)).fetchone():
            raise HTTPException(404, "Customer not found")
        row = connection.execute(
            """
            INSERT INTO requests(id,idempotency_key,body) VALUES (%s,%s,%s)
            ON CONFLICT(idempotency_key) DO UPDATE SET idempotency_key=requests.idempotency_key
            RETURNING id,body,status
        """,
            (uuid4(), idempotency_key, Jsonb(payload)),
        ).fetchone()
        if row["body"] != payload:
            raise HTTPException(409, "Idempotency key reused with a different payload")
        return {"id": row["id"], "status": row["status"]}


@app.get("/requests/{request_id}")
def get_status(request_id: UUID):
    with db.connect() as connection:
        row = connection.execute("SELECT id,status FROM requests WHERE id=%s", (request_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Request not found")
        return row
