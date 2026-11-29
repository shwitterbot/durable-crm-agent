CREATE TABLE IF NOT EXISTS customers (
    id uuid PRIMARY KEY,
    email text UNIQUE NOT NULL,
    name text NOT NULL
);
CREATE TABLE IF NOT EXISTS requests (
    id uuid PRIMARY KEY,
    idempotency_key uuid UNIQUE NOT NULL,
    body jsonb NOT NULL,
    status text NOT NULL DEFAULT 'open',
    created_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO customers VALUES
('11111111-1111-1111-1111-111111111111', 'anna@example.com', 'Анна'),
('22222222-2222-2222-2222-222222222222', 'ivan@example.com', 'Иван')
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS sessions (
    id uuid PRIMARY KEY,
    state text NOT NULL DEFAULT 'collecting',
    draft jsonb NOT NULL DEFAULT '{}',
    version integer NOT NULL DEFAULT 0,
    request_id uuid,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS messages (
    id uuid PRIMARY KEY,
    sequence bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
    session_id uuid NOT NULL REFERENCES sessions(id),
    role text NOT NULL,
    text text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS actions (
    id uuid PRIMARY KEY,
    session_id uuid NOT NULL REFERENCES sessions(id),
    tool text NOT NULL,
    args jsonb NOT NULL,
    state text NOT NULL DEFAULT 'pending',
    attempts integer NOT NULL DEFAULT 0,
    lease_token uuid,
    lease_until timestamptz,
    available_at timestamptz NOT NULL DEFAULT now(),
    result jsonb,
    UNIQUE(session_id, tool)
);
CREATE INDEX IF NOT EXISTS pending_actions ON actions(state, available_at);
CREATE TABLE IF NOT EXISTS tool_calls (
    id bigserial PRIMARY KEY,
    action_id uuid NOT NULL REFERENCES actions(id),
    attempt integer NOT NULL,
    outcome text NOT NULL DEFAULT 'running',
    detail text,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    UNIQUE(action_id, attempt)
);
