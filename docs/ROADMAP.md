# Next work

## Release gates

1. Install and lock dependencies. Run strict TypeScript checking, ESLint, Vitest, production bundle, Pytest and PostgreSQL CI in a networked environment. Add browser automation for the full two-session event.
2. Exercise real Supabase email confirmation, RLS, pooler concurrency, Vercel routing and all four Judge0 runtimes in staging. Confirm compiler dialects, resource errors and network isolation. Verify the scheduler drains a representative contest load.
3. Rehearse registration, practice, scheduled start, emergency extension, provider disruption and result publication. Review privacy, access logs, backup restoration and data deletion with the host.

## Improvements after validation

- Split aggregate polling into incremental history, notice and standings updates. Add a materialized score projection if contention warrants it.
- Add queue age, provider latency and failed-job dashboards, staff audit browsing and bulk rejudge. Consider signed callbacks only with a provider that can authenticate them.
- Add account recovery UI, configurable retention, team transfer review and richer school eligibility policies. Current setup is draft-only, including fixes to problem statements. Use announcements for corrections after release.
- Add accessibility testing across screen readers and shared-device session policies. Expand language detection tests against actual provider labels.
