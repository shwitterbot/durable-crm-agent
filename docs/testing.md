# Testing and failure demonstration

## Local suite

Use a dedicated database. Integration fixtures truncate its tables.

```sh
uv sync --frozen --extra test
docker compose up -d db
docker compose exec -T db createdb -U crm crm_test
TEST_DATABASE_URL=postgresql://crm:crm@localhost:55433/crm_test uv run pytest -v
uv run ruff check .
```

Without TEST_DATABASE_URL, database tests are explicitly skipped.
CI supplies an isolated PostgreSQL 16 service on Python 3.11–3.13, uploads JUnit
reports and also builds the Docker image.

## Real process-death test

tests/test_process_crash.py starts a CRM HTTP subprocess, then runs
app/demo.py. The script:

1. Saves a conversation and completes find_customer.
2. Starts a worker with a crash hook scoped to the session.
3. Commits create_request in CRM and exits the worker with code 86 before local acknowledgement.
4. Checks that CRM has one request while the agent has not saved its request ID.
5. Waits for lease expiration and starts a new worker.
6. Replays the same action key, verifies status and persists the final reply.
7. Asserts one CRM request, two create attempts and a completed session.

The fault hook is an explicit CLI flag used by the demo. Normal worker operation
does not inject failures. Only the worker is killed; CRM and PostgreSQL remain up.

## Other failure tests

- Eight concurrent same-key CRM calls create one request.
- A changed payload under the same key returns 409.
- A transport loses a response after CRM commits; retry recovers.
- An expired lease rejects a stale worker's completion.
- Repeated connection failures exhaust the bounded retry budget.
- Urgent requests wait for operator approval.
- Rejection and unknown customers never queue creation.
- Duplicate messages replay safely; concurrent turns do not overwrite each other.
- Incomplete user input triggers clarification.

OpenAI extraction is optional. Deterministic parser tests exercise demo mode.
Live extraction quality must be measured separately with API credentials.

## Verified browser and container run

The full Docker Compose stack was exercised locally. The browser checks used
the actual agent, worker and CRM containers with the demo extractor. They covered
clarification, successful creation, restoring a saved session after reload,
operator approval, a 390 px mobile viewport and JavaScript error collection.

The captured initial workflow is shown in demo-ui.png. recovery-run.json records
the independently executed process-death scenario under Docker Compose.
