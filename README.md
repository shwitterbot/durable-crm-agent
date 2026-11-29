# Durable CRM Agent

[![CI](https://github.com/shwitterbot/durable-crm-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/shwitterbot/durable-crm-agent/actions/workflows/ci.yml)

A recoverable agent that turns a conversation into a CRM request. It asks for
missing fields, finds a customer, pauses urgent requests for operator approval,
creates a request and reports its status.

**FastAPI · PostgreSQL · validated tools · durable actions · crash recovery**

![Intake conversation and execution journal](docs/demo-ui.png)

## Start the demo

Requires Docker Compose. Demo mode works without an API key.

```sh
git clone https://github.com/shwitterbot/durable-crm-agent.git
cd durable-crm-agent
cp .env.example .env
docker compose up --build -d
```

Open [the intake UI](http://localhost:8010). Enter DEMO_TOKEN from .env, start a
conversation and write “Не работает печать накладной”. The agent asks for the
missing email. Reply “anna@example.com” and follow the tool journal.

Use “Срочно исправить печать, anna@example.com” for the approval path. Enter
OPERATOR_TOKEN in the operator field to approve or reject. The fictional CRM
contains anna@example.com and ivan@example.com.

The UI can restore the last session after reload. Tokens stay in browser memory.
Only the session UUID is saved in localStorage.

## Prove recovery after a crash

Run this with the demo stack up and no other pending conversations:

```sh
docker compose stop worker
docker compose run --rm worker python -m app.demo
docker compose start worker
```

The script kills a real worker process after CRM saves the request and before
the agent stores the result. After the lease expires it starts another process,
repeats the same-key call and verifies one request in CRM.

A [recorded Docker Compose run](docs/recovery-run.json) produced:

```text
worker exit code          86
requests before restart    1
requests after restart     1
create attempts            2
final state        completed
```

The first attempt is recorded as lease_expired with unknown outcome. The replay
is recorded as success. This run used the deterministic demo extractor, real
HTTP calls between containers and PostgreSQL 16.
[Crash boundaries and concurrency design](docs/architecture.md)

## Tools and state

| Tool | Validated arguments | Effect |
| --- | --- | --- |
| find_customer | email | Finds a seeded CRM customer |
| create_request | customer_id, subject, description, priority | Creates or replays one same-key request |
| get_status | request_id | Confirms the persisted CRM request status |

```mermaid
flowchart LR
  U["Conversation"] --> D[("Draft + messages")]
  D --> F["find_customer"]
  F --> A{"Urgent?"}
  A -->|"yes"| H["Operator approval"]
  A -->|"normal"| C["create_request"]
  H -->|"approved"| C
  C --> S["get_status"]
  S --> R[("Saved final reply")]
  C -->|"response lost"| L["Lease / retry"]
  L -->|"same key"| C
```

Requests, messages and tool attempts are inspectable in PostgreSQL. Session JSON
includes draft fields, action states and the attempt journal. The worker uses
a bounded retry budget and reports uncertainty to a human after exhaustion.

## Use an OpenAI model

Set EXTRACTOR_MODE=openai and OPENAI_API_KEY in .env, then recreate the agent:

```sh
docker compose up -d --force-recreate agent
```

OpenAI mode uses gpt-5-mini to extract a structured draft from natural language.
Demo mode uses a small deterministic parser for the examples above. Approval and
CRM execution policies run in server code in both modes. Live model extraction
quality has not been evaluated yet.

## API

The agent API is at [localhost:8010/docs](http://localhost:8010/docs).

- POST /sessions starts a conversation.
- POST /sessions/{id}/messages accepts a UUID message ID and text.
- GET /sessions/{id} returns saved state, messages and tool attempts.
- POST /sessions/{id}/approval requires the operator token.

CRM runs at [localhost:8011/docs](http://localhost:8011/docs). Agent calls require
DEMO_TOKEN, operator calls require OPERATOR_TOKEN, and CRM requires CRM_TOKEN.
All use the Authorization: Bearer header.

## Tests

```sh
uv sync --frozen --extra test
uv run pytest -v
```

Database tests require a disposable PostgreSQL database. The full CI suite covers
a real worker crash, lost responses, concurrent retries, stale leases, approval,
message replay and Pydantic validation. [Full testing instructions](docs/testing.md)

The development graph preserves feature branches, implementation commits, tests
and merge commits with their real timestamps.

## Limits

The CRM and shared tokens are for a local learning demo with fictional records.
One workflow creates one request per session. The same idempotency key survives
retries and process restarts. Starting a new session creates a new workflow, so
a human must reconcile an uncertain old request before manually resubmitting it.
