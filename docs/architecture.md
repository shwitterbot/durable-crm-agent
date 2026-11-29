# Recovery model

## Durable boundaries

The CRM, intake API and worker are separate processes. PostgreSQL stores the
conversation, validated action arguments, leases and tool-call attempts. The
worker calls CRM over HTTP. No transaction spans the HTTP boundary.

Each queued action has a UUID. For create_request this UUID becomes the
Idempotency-Key header on every delivery. CRM stores it under a unique constraint
with the normalized request body. Concurrent deliveries return the same request.
Reusing a key with a different body returns 409.

The worker commits an intent before invoking a tool. After the remote response,
one transaction stores the result, marks the attempt successful and queues the
next action or persists the final assistant reply.

## Crash windows

| Failure boundary | Recovery |
| --- | --- |
| Before action is claimed | The action remains pending |
| After claim, before HTTP | Lease expires and another worker claims it |
| After CRM commit, before response | Retry uses the original action UUID |
| After response, before local acknowledgement | Same-key replay returns the existing CRM request |
| During local completion transaction | PostgreSQL rolls back all local completion changes |
| After completion, before browser receives reply | Browser reloads the saved session |
| After all retry attempts are exhausted | Session enters needs_human for reconciliation |

Delivery is at least once. The unique CRM key makes repeated deliveries produce
one request for one create action. This guarantee depends on retaining the
idempotency row. A new session intentionally starts a new workflow and a new key.

## Leases and concurrency

Workers claim actions with SELECT FOR UPDATE SKIP LOCKED. A lease token fences
completion writes. Once a new worker claims an expired action, a late response
from the previous owner cannot advance the workflow. External execution can
overlap after lease expiry; the CRM idempotency constraint still deduplicates it.

The default lease is 30 seconds and HTTP timeout is three seconds. Five attempts
are allowed, with persisted exponential backoff capped at 30 seconds. Network
timeouts, HTTP 429 and 5xx are retried. Other 4xx and malformed results require
human review. Expired running attempts are recorded as lease_expired, preserving
that their remote outcome was unknown.

User messages carry UUIDs and replay identical content safely. Concurrent turns
use a session version check, so model inference runs outside a row lock and a
stale turn receives 409. Messages have a database sequence for stable ordering.

## Approval and trust

The model extracts fields only. Tool sequencing, retry behavior and approval
checks are application logic. Urgent requests pause after customer lookup.
An OPERATOR_TOKEN-protected endpoint must approve them before create_request is
queued. Rejection leaves no request. Model output cannot call that endpoint.

Each tool validates its arguments and response with Pydantic. The browser uses
text nodes for messages and traces. User, operator and CRM tokens are separate.
These are shared demonstration credentials. The loopback deployment and fictional
customer records support a portfolio demo. Multi-tenant authentication, data
retention and a customer-facing hosted rollout need additional implementation.

## Current scope

One request is created per session. A submitted draft is immutable. Unknown
customers require human review. The final get_status tool verifies CRM state
after creation; the UI then displays the last persisted observation. Polling the
session endpoint does not refresh future CRM state changes.

Both services share one PostgreSQL instance for convenient demonstration.
The transport still crosses a real HTTP boundary, and only the CRM implements
the business effect. The schema is initialized for a fresh database; versioned
upgrade migrations are a future requirement before changing deployed schemas.
