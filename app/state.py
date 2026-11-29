from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from . import db
from .models import Draft, Message


class Conflict(ValueError):
    pass


class Missing(LookupError):
    pass


def add_message(connection, session_id, text, role="assistant", identity=None):
    connection.execute(
        "INSERT INTO messages(id,session_id,role,text) VALUES (%s,%s,%s,%s)",
        (identity or uuid4(), session_id, role, text),
    )


def enqueue(connection, session_id, tool, args):
    connection.execute(
        """
        INSERT INTO actions(id,session_id,tool,args) VALUES (%s,%s,%s,%s)
        ON CONFLICT(session_id,tool) DO NOTHING
    """,
        (uuid4(), session_id, tool, Jsonb(args)),
    )


def session(identity: UUID) -> dict:
    with db.connect() as connection:
        row = connection.execute("SELECT * FROM sessions WHERE id=%s", (identity,)).fetchone()
        if row is None:
            raise Missing("Session not found")
        row["messages"] = connection.execute(
            """
            SELECT id,role,text,created_at FROM messages WHERE session_id=%s ORDER BY sequence
        """,
            (identity,),
        ).fetchall()
        row["actions"] = connection.execute(
            """
            SELECT a.id,a.tool,a.state,a.attempts,a.result,
                   COALESCE(jsonb_agg(jsonb_build_object(
                       'attempt',t.attempt,'outcome',t.outcome,'detail',t.detail
                   ) ORDER BY t.attempt) FILTER (WHERE t.id IS NOT NULL), '[]') AS calls
            FROM actions a LEFT JOIN tool_calls t ON t.action_id=a.id
            WHERE a.session_id=%s GROUP BY a.id ORDER BY a.tool
        """,
            (identity,),
        ).fetchall()
        return row


def new_session() -> dict:
    identity = uuid4()
    with db.connect() as connection:
        connection.execute("INSERT INTO sessions(id) VALUES (%s)", (identity,))
        add_message(connection, identity, "Опишите проблему и укажите email клиента.")
    return session(identity)


def submit(identity: UUID, message: Message, extractor) -> dict:
    before = session(identity)
    with db.connect() as connection:
        seen = connection.execute("SELECT * FROM messages WHERE id=%s", (message.id,)).fetchone()
    if seen:
        if seen["session_id"] != identity or seen["role"] != "user" or seen["text"] != message.text:
            raise Conflict("Message ID was already used for different content")
        return session(identity)
    if before["state"] != "collecting":
        raise Conflict("This workflow is already submitted. Start a new session.")
    draft = extractor.extract(message.text, Draft.model_validate(before["draft"]))
    data = draft.model_dump(mode="json", exclude_none=True)
    data.setdefault("priority", "normal")
    missing = [field for field in ("email", "subject", "description") if not data.get(field)]
    with db.connect() as connection:
        row = connection.execute("SELECT * FROM sessions WHERE id=%s FOR UPDATE", (identity,)).fetchone()
        # Serialize concurrent turns without holding a DB lock during model inference.
        if row["version"] != before["version"]:
            seen = connection.execute("SELECT * FROM messages WHERE id=%s", (message.id,)).fetchone()
            if seen and seen["session_id"] == identity and seen["text"] == message.text:
                return session(identity)
            raise Conflict("Conversation changed. Retry with the same message ID.")
        add_message(connection, identity, message.text, "user", message.id)
        connection.execute(
            """
            UPDATE sessions SET draft=%s,version=version+1,state=%s WHERE id=%s
        """,
            (Jsonb(data), "collecting" if missing else "queued", identity),
        )
        if missing:
            labels = {"email": "email клиента", "subject": "тему", "description": "описание проблемы"}
            add_message(
                connection, identity, "Уточните " + ", ".join(labels[field] for field in missing) + "."
            )
        else:
            enqueue(connection, identity, "find_customer", {"email": data["email"]})
            add_message(connection, identity, "Данные сохранены. Проверяем клиента в CRM.")
    return session(identity)


def approve(identity: UUID, approved: bool) -> dict:
    with db.connect() as connection:
        row = connection.execute("SELECT * FROM sessions WHERE id=%s FOR UPDATE", (identity,)).fetchone()
        if row is None:
            raise Missing("Session not found")
        if row["state"] != "awaiting_approval":
            raise Conflict("This session is not awaiting approval")
        if approved:
            customer = connection.execute(
                """
                SELECT result FROM actions WHERE session_id=%s AND tool='find_customer'
            """,
                (identity,),
            ).fetchone()["result"]
            create_args = {key: row["draft"][key] for key in ("subject", "description", "priority")}
            create_args["customer_id"] = customer["id"]
            enqueue(connection, identity, "create_request", create_args)
        connection.execute(
            "UPDATE sessions SET state=%s WHERE id=%s", ("queued" if approved else "rejected", identity)
        )
        add_message(
            connection,
            identity,
            "Оператор согласовал срочную заявку." if approved else "Оператор отклонил заявку.",
        )
    return session(identity)
