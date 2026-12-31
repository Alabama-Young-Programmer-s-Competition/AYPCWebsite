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

### Integrity retention

Apply `supabase/migrations/004_integrity.sql` once before enabling integrity settings. The migration adds a private RLS-protected event table and an owner-run cleanup function. Never grant participants direct database access. The event/team composite key binds the roster, and user, submission and problem IDs reference existing records. A scoped client key deduplicates retries. Settings live in competition_settings JSON and old competitions default to disabled. Existing SQLite demos need a fresh fixture at a new DEMO_DB path or the portable portion of migration 004 through the PostgreSQL-only marker followed by COMMIT.

The API stops serving records at the event end plus the configured 1–90 days (default 14). **Schedule physical deletion separately.** In Supabase Cron with pg_cron enabled, run the following once as database owner, or configure an equivalent trusted scheduled SQL job.

```sql
select cron.schedule('aypc-integrity-retention', '*/15 * * * *',
  'select public.purge_expired_integrity()');
```

The function removes at most 5,000 expired rows per call. Verify the job runs and adjust frequency for volume. For development SQLite databases remove expired fixtures according to your local data policy. The policy covers agreement, telemetry, review notes, comparison excerpts and snapshots. Original submissions, operational audit logs and backups have separate lifetimes.

### Competition migration 005

Run supabase/migrations/005_competition.sql once in the Supabase SQL editor after 004, before changing the API deployment. It adds problem_assets, clarification_replies and four indexes. Both new tables use RLS with direct client access revoked. Existing competitions and problem IDs remain valid. New settings and bonus metadata use existing JSON documents. The portable DDL above the PostgreSQL-only marker plus COMMIT can upgrade an existing SQLite sandbox. New SQLite fixtures apply this automatically.

Problem files use base64 text outside the regularly polled dashboard. PNG and PDF responses require problem visibility. Replies inherit access from their question. A private thread with replies cannot be converted to a public question. Deletion runs under the organization-scoped competition lock with children removed first, including integrity evidence and audit records. Profile and organization rows survive.
