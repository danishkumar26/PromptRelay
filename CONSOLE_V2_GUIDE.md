# Console v2 guide

Console v2 is available at `/ui/` when the gateway runs. It adds historical analytics, observed provider health, monthly budget views, a versioned route editor and a streaming playground.

## Start locally

Install `requirements.txt` and run `python -m uvicorn gateway:app --reload` from the project directory. Open `http://localhost:8000/ui/`. For simulated traffic and a populated history, run `python tools/demo_console.py` and open `http://127.0.0.1:8765/ui/`.

The demo uses a temporary database and simulated provider responses. Its historical records are illustrative.

## Views

- Overview shows selected-window totals, trends and recent requests.
- Analytics adds filters, pagination, bucket inspection and CSV export.
- Providers shows observed success rate, latency, sample count, configured aliases and recent attempts. Fewer than five attempts produces Unknown. The current Healthy threshold is a 95% success rate.
- Budgets shows monthly UTC token and estimated USD commitments, pending reservations and daily team detail. USD values are available when monetary budgets are configured.
- Routes supports draft validation, ordered fallbacks, publication and revision restoration. Publication affects new requests. An outdated base revision produces a conflict.
- Playground supports conversation turns, generation options, streaming, stop and tab-local history. Anthropic streaming remains unavailable.

## Data and configuration

Console events and route revisions share the SQLite ledger database selected by `PROMPTRELAY_LEDGER`. Events contain request metadata and attempt outcomes. Prompt and response text are excluded from the event store. Playground history is held in browser session storage and can be cleared in the interface.

Set `PROMPTRELAY_CONSOLE_RETENTION_DAYS` to control event retention, from 1 to 365 days. The default is 30. Pruning runs at startup and daily. Ledger records and route revisions have separate lifecycles.

Before the first publication, the gateway reads `routes.json` or the file selected by `PROMPTRELAY_ROUTES`. The first publication snapshots that file as revision `file`. After publication, the latest database revision supplies the active routes. Restore the `file` revision to republish the original snapshot.

## API

The versioned endpoints are under `/console/v2`. Use `/overview`, `/analytics`, `/requests`, `/providers`, `/budgets` and `/budgets/{team}` for reporting. Time windows require timezone-aware timestamps and may span at most 30 days.

Read `/routes` for the active revision. Submit a draft to `POST /routes/validate` and publish with `PUT /routes`, including `expected_revision` and `aliases`. Read `/routes/revisions` for history and use `POST /routes/revisions/{id}/restore` with the current expected revision to restore a snapshot.

Chat responses include `X-Request-ID` and, when available, `X-PromptRelay-Provider`. Event reporting is completed after the response lifecycle. A newly completed request may appear on the next refresh.

## Validation and limits

Run `python -m pytest -q` for API and accounting tests. The console is intended for the current single-deployment SQLite prototype. Historical views begin when v2 recording starts. Large windows may require narrower filters. Live provider behavior, distributed storage and deployment performance still require validation.
