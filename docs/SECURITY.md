# Security model

Supabase Auth verifies email credentials. The backend validates each bearer session against the configured project and obtains account roles from protected profiles and staff grants. Frontend controls are convenience only. Authenticated database clients can read only their own profile. Privileged backend queries carry the authorization burden. Server deployments must never enable development identities.

Submission sources are untrusted text. Only Judge0 executes programs. No subprocess, shell or interpreter is invoked by the app. Test inputs and code cross a third-party trust boundary. Use a patched, isolated, non-networked provider with appropriate deletion and data-processing terms. Restrict judge assignment to trusted volunteers. They can inspect source and detailed case output. A private report is visible to all staff in that event.

Statements use Marked with a strict DOMPurify tag allowlist and embedded images disabled. Other user content renders as text. Logo URLs must use HTTPS. CSV export guards common spreadsheet formula prefixes. Private responses request no caching. Code is limited by UTF-8 byte length, request models reject unknown fields and the database enforces per-team submission throttling. The API uses explicit origins and bearer tokens instead of ambient cookies.

## Before real competitions

- Keep test cases, database credentials, worker credentials, access tokens and student code out of logs. Rotate leaked secrets immediately. Use MFA for organizers and audit privileged role grants in Supabase.
- Put request-size and IP throttles at the edge, including chunked uploads and rejected requests. Application limits count committed actions. Configure Auth anti-abuse measures. Add restrictive security headers and test Monaco workers under the chosen CSP.
- Verify RLS and cross-team denials against actual Supabase accounts. Review staff removals and conflicts of interest manually. Authorization cannot retract previously downloaded data. Eligibility rules and affiliations require organizer review.
- Obtain school approval for student data handling, retention and exports. Agree on deletion, backups and restore tests. Do not store unnecessary personal information. Limit remote logo hosting to trusted domains.
- Drafts are scoped by identifiers in browser local storage and cleared on explicit logout. They are readable by scripts on that origin and anyone with access to the browser profile. Use separate profiles on shared devices and clear site data after use. Protect against XSS and avoid third-party scripts.
- Database transactions serialize by event. Benchmark queue depth, lock waits, Auth load and large aggregate responses. Add observability before scaling. Run an operational rehearsal for provider failure, rejudge, freezes and interrupted workers. Review internal errors manually before publishing. No independent security audit or managed-service verification is implied.
