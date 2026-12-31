# REST API v1

Use `/api/v1` as the base. FastAPI exposes interactive documentation at `/docs` and the schema at `/openapi.json`. Send JSON and an Authorization bearer token from Supabase. Responses are JSON objects, lists or null for commands. Errors carry a detail string. Expect 401 for authentication, 403 for permissions, 404 for absent resources, 409 for conflicts, 422 for invalid data, 429 for throttling and 503 for provider availability.

| Path | Methods and behavior |
|---|---|
| /me | GET profile, language registry and demo flags |
| /competitions | GET eligible competitions, POST a new draft as admin |
| /judging/status | GET discovered versions as staff |
| /judging/reconcile | POST a bounded worker batch using a separate bearer secret |
| /judging/worker/preflight | POST a checked language list with the worker bearer secret to verify worker mode and read access to queue and heartbeat columns. Returns ready, languages and demo. No heartbeat, lease or test data. |
| /judging/worker/claim | POST with the worker bearer secret and its checked language list in local worker mode. Returns one leased case whose language matches the worker, or null. The payload contains source, language, input and limits, never expected output. |
| /judging/worker/result | POST with the worker bearer secret and the job ID, lease, execution status and output. A stale lease returns 409. The server compares the output and records the verdict. |

Hosted CheerpJ workers must provide `reviewed_java: true` with Java in both preflight and claim requests. This requires JAVA_REVIEW_ENABLED=1. Only approved Java jobs are eligible for those workers.

The remaining paths are relative to `/competitions/{cid}`.

| Path | Methods and behavior |
|---|---|
| / | GET dashboard or PUT full name and config using the event URL without trailing slash |
| /actions | POST register, ready, reopen, start, extend, freeze, unfreeze, end, publish or archive in the action field. Extend accepts minutes. |
| /divisions, /divisions/{id} | POST create, PUT replace, DELETE unused division |
| /teams, /teams/join | POST team name, school and division_id or POST an invite |
| /teams/{id}, /teams/{id}/members | PUT with approved query flag or PUT membership with user_id and enabled |
| /users/{role} | PUT judge or disabled with user_id and enabled |
| /problems, /problems/{id}, /order | POST create, PUT replace, DELETE remove, POST ordered ID array. Read released problems from the dashboard. |
| /problems/{id}/tests | GET admin-only problem with tests. POST to /tests/validate to enqueue saved reference. |
| /submissions | POST source, problem_id, language and request_id. GET history with offset and size (1–100). |
| /submissions/{id}/java-review | POST an admin decision of approve or reject for a pending Java submission. The decision is audited. |
| /submissions/{id} | GET source and authorized details. POST to /rejudge for a new generation. |
| /leaderboard, /leaderboard/export | GET division-ranked rows or admin CSV |
| /announcements, /clarifications | POST message, optionally problem_id for a question. PUT /clarifications/{id} with answer, shared, resolved. |

Example for the local fixture only

```sh
curl -H 'Authorization: Bearer student' -H 'Content-Type: application/json' \
  -d '{"source":"# MOCK_ACCEPT","language":"python","problem_id":"ferry","request_id":"fixture-1"}' \
  http://localhost:8000/api/v1/competitions/invitational/submissions
```

Keep the same request ID across retries of a submission. Generate a new one for new work. Submission creation returns 202 with its ID. Read history or open a verdict for details.


## Manual launch and draft saves

With all five timestamps (opens, closes, start, practice, freeze) zero, the competition uses manual timing. Admins can POST `{"action":"start"}` to /actions from draft, registration or ready. This locks problem definitions and registration and starts the full duration on the server clock. Registration stays open until an admin closes it or starts the event. Any nonzero timestamp selects scheduled mode, with the existing registration and start checks. Switching to manual clears all dates. Both modes require rules, valid settings, published main problems covering each division and a working judge for the selected languages.

Draft settings PUT and division writes return the saved name, config, divisions, public problem fields and launch checklist. Settings saves include updated standings. Problem POST and PUT return the problem ID and the same draft fields under `setup`. Edits also refresh reference history and the pending count. These admin-only responses let the portal update without fetching another dashboard. Private cases and reference source remain on the separate test endpoint.

## Integrity

Under `/competitions/{cid}/integrity`, POST /agreement acknowledges the live agreement. POST /events accepts an events array with client key, kind, at (Unix milliseconds), and where applicable problem_id, language, amount and source (edit events only). The API derives identity and team, validates enabled features and released problems, and limits ingestion to 12 committed requests per minute per account. Batches accept 1–32 events. The public settings document uses `config.integrity`.

Admin only, GET the integrity base path with optional team ID, problem ID, kind, status and offset filters for 50 newest items per page. GET /{event_id} for evidence. PUT the same path with status (reviewing, dismissed or resolved) and notes. POST /scan/{problem_id} with optional starter in a JSON object after competition end. Expired admin evidence returns 410. See [Integrity](INTEGRITY.md).

## Contest operations

GET /discover returns signed-in competition listings. Under /competitions/{cid}, GET ?compact=true omits the user directory and individual standings parts. GET /spectator returns the projector data. GET /preview/{team} is administrator-only and returns the team's post-agreement view without the invite code, member list or admin controls. DELETE requires an administrator and confirm={cid}. The portal separately confirms the event name. Settings PUT returns null outside draft. Live timing changes go through extend. Reopen applies to ready events.

The leaderboard uses global rank and retains division_rank. hide_board excludes standings from participant and spectator responses. Freeze preserves the captured order and placements while updating only the requesting team's statistics. Staff see current results. End removes the freeze.

Problem saves accept language_seconds, bonus_of, allowed_languages, eligibility, prize, prize_only and files keyed by png or pdf. Omit a file to keep it, send an empty string to remove it. GET /problems/{id}/assets/{kind} returns base64 content. POST /clarifications/{id}/replies accepts message and parent_id referencing the question, its answer (answer- followed by the question ID) or an earlier reply in that thread.
