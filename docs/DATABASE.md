# Database

Apply the SQL migrations in numerical order. Keep subsequent changes in numbered migrations. The SQLite initializer reuses the statements before each PostgreSQL-only marker.

| Relation | Ownership and purpose |
|---|---|
| organizations, profiles | The built-in AYPC organization owns profiles. A generated UUID connects the textual profile key to auth.users. The API creates profiles on first verified sign-in. |
| competitions, competition_settings | Organization-scoped lifecycle, start/end milliseconds and frozen standings. A one-to-one settings document uses the Pydantic Settings schema. |
| competition_staff, divisions | Per-user judge grants and named eligibility groups. Restricted groups require a manual approval. |
| teams, team_members | Each team belongs to one event and division. A composite membership key limits each account to one team per event. |
| problems, problem_divisions, test_cases | Public statement document, separate reference fields and private ordered case rows. The problem save transaction refreshes both the assignment links and document. |
| submissions | Original author, team, source, problem, server timestamp, request key, generation and current verdict. A null team denotes reference validation. |
| judging_jobs, submission_test_results | One outstanding job per generation and case. Result uniqueness and a lease guard reject duplicates. Old generations remain for review. |
| judge_worker_heartbeat, judge_worker_languages | Private authenticated worker liveness and per-language capability timestamps. |
| announcements, clarification_requests | Notices, team questions, shared replies and private staff reports. |
| audit_logs, rate_limits | Staff and membership changes plus expiring request counters. |

Times used for scheduling and ranking are Unix milliseconds. Creation metadata uses database timestamps. Text documents store validated JSON for portability. Edit event data through the API so cross-event checks, JSON fields and normalized links remain consistent.

RLS is enabled throughout. Authenticated users can read only their own profile through the data API. Other direct access defaults to deny. A trusted backend connection bypasses RLS and must always scope queries to the authenticated event. The development SQL seed inserts a fictional draft, teams and problems. Only the SQLite initializer adds fixture accounts and activates the event. Never load predictable demo invitations into production.
