from uuid import uuid4

from psycopg.types.json import Jsonb

from . import db
from .state import add_message, enqueue

MAX_ATTEMPTS = 5


def dead(connection, action):
    connection.execute(
        "UPDATE actions SET state='dead',lease_token=NULL,lease_until=NULL WHERE id=%s", (action["id"],)
    )
    connection.execute("UPDATE sessions SET state='needs_human' WHERE id=%s", (action["session_id"],))
    add_message(
        connection,
        action["session_id"],
        "Не удалось подтвердить результат CRM. Нужна сверка оператором перед повторным созданием.",
    )


def claim(lease_seconds: int = 30, session_id=None) -> dict | None:
    with db.connect() as connection:
        action = connection.execute(
            """
            SELECT * FROM actions
            WHERE ((state='pending' AND available_at<=now())
               OR (state='running' AND lease_until<now()))
               AND (%s::uuid IS NULL OR session_id=%s)
            ORDER BY available_at,id FOR UPDATE SKIP LOCKED LIMIT 1
        """,
            (session_id, session_id),
        ).fetchone()
        if action is None:
            return None
        if action["state"] == "running":
            connection.execute(
                """
                UPDATE tool_calls SET outcome='lease_expired',finished_at=now(),
                detail='Outcome unknown; action may be retried with the same key'
                WHERE action_id=%s AND outcome='running'
            """,
                (action["id"],),
            )
        if action["attempts"] >= MAX_ATTEMPTS:
            dead(connection, action)
            return None
        token = uuid4()
        row = connection.execute(
            """
            UPDATE actions SET state='running', attempts=attempts+1,lease_token=%s,
                lease_until=now() + make_interval(secs => %s)
            WHERE id=%s RETURNING *
        """,
            (token, lease_seconds, action["id"]),
        ).fetchone()
        connection.execute(
            "INSERT INTO tool_calls(action_id,attempt) VALUES (%s,%s)", (row["id"], row["attempts"])
        )
        return row


def owned(connection, action):
    return connection.execute(
        """
        SELECT * FROM actions WHERE id=%s AND state='running' AND lease_token=%s FOR UPDATE
    """,
        (action["id"], action["lease_token"]),
    ).fetchone()


def complete(action, result):
    with db.connect() as connection:
        if not owned(connection, action):
            return False
        connection.execute(
            """
            UPDATE actions SET state='done',result=%s,lease_token=NULL,lease_until=NULL WHERE id=%s
        """,
            (Jsonb(result), action["id"]),
        )
        connection.execute(
            """
            UPDATE tool_calls SET outcome='success',finished_at=now()
            WHERE action_id=%s AND attempt=%s
        """,
            (action["id"], action["attempts"]),
        )
        session = connection.execute(
            "SELECT * FROM sessions WHERE id=%s FOR UPDATE", (action["session_id"],)
        ).fetchone()
        identity = session["id"]
        if action["tool"] == "find_customer":
            if result is None:
                connection.execute("UPDATE sessions SET state='needs_human' WHERE id=%s", (identity,))
                add_message(connection, identity, "Клиент не найден. Оператор должен проверить email.")
            elif session["draft"]["priority"] == "urgent":
                connection.execute("UPDATE sessions SET state='awaiting_approval' WHERE id=%s", (identity,))
                add_message(connection, identity, "Срочная заявка ожидает согласования оператора.")
            else:
                args = {field: session["draft"][field] for field in ("subject", "description", "priority")}
                enqueue(connection, identity, "create_request", {**args, "customer_id": result["id"]})
        elif action["tool"] == "create_request":
            connection.execute("UPDATE sessions SET request_id=%s WHERE id=%s", (result["id"], identity))
            enqueue(connection, identity, "get_status", {"request_id": result["id"]})
        elif action["tool"] == "get_status":
            connection.execute("UPDATE sessions SET state='completed' WHERE id=%s", (identity,))
            add_message(
                connection, identity, f"Заявка {result['id']} существует в CRM. Статус: {result['status']}."
            )
        return True


def fail(action, detail: str, retryable: bool, backoff: int | None = None):
    with db.connect() as connection:
        if not owned(connection, action):
            return False
        connection.execute(
            """
            UPDATE tool_calls SET outcome='error',detail=%s,finished_at=now()
            WHERE action_id=%s AND attempt=%s
        """,
            (detail, action["id"], action["attempts"]),
        )
        if not retryable or action["attempts"] >= MAX_ATTEMPTS:
            dead(connection, action)
        else:
            delay = min(2 ** action["attempts"], 30) if backoff is None else backoff
            connection.execute(
                """
                UPDATE actions SET state='pending',lease_token=NULL,lease_until=NULL,
                    available_at=now()+make_interval(secs => %s) WHERE id=%s
            """,
                (delay, action["id"]),
            )
        return True
