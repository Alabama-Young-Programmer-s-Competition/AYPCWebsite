# Security model

Supabase Auth verifies email credentials. The backend validates each bearer session against the configured project and obtains account roles from protected profiles and staff grants. Frontend controls are convenience only. Authenticated database clients can read only their own profile. Privileged backend queries carry the authorization burden. Server deployments must never enable development identities.

Submission sources are untrusted text. The external judge or the separate organizer worker executes programs. No subprocess, shell or interpreter is invoked by the app. Test inputs and code cross a third-party trust boundary. Use a patched, isolated, non-networked provider with appropriate deletion and data-processing terms. Restrict judge assignment to trusted volunteers. They can inspect source and detailed case output. A private report is visible to all staff in that event.

Statements use Marked with a strict DOMPurify tag allowlist and embedded images disabled. Other user content renders as text. Logo URLs must use HTTPS. CSV export guards common spreadsheet formula prefixes. Private responses request no caching. Code is limited by UTF-8 byte length, request models reject unknown fields and the database enforces per-team submission throttling. The API uses explicit origins and bearer tokens instead of ambient cookies.

## Before real competitions

- Keep test cases, database credentials, worker credentials, access tokens and student code out of logs. Rotate leaked secrets immediately. Use MFA for organizers and audit privileged role grants in Supabase.
- Put request-size and IP throttles at the edge, including chunked uploads and rejected requests. Application limits count committed actions. Configure Auth anti-abuse measures. Add restrictive security headers and test Monaco workers under the chosen CSP.
- Verify RLS and cross-team denials against actual Supabase accounts. Review staff removals and conflicts of interest manually. Authorization cannot retract previously downloaded data. Eligibility rules and affiliations require organizer review.
- Obtain school approval for student data handling, retention and exports. Agree on deletion, backups and restore tests. Do not store unnecessary personal information. Limit remote logo hosting to trusted domains.
- Drafts are scoped by identifiers in browser local storage and cleared on explicit logout. They are readable by scripts on that origin and anyone with access to the browser profile. Use separate profiles on shared devices and clear site data after use. Protect against XSS and avoid third-party scripts.
- Database transactions serialize by event. Benchmark queue depth, lock waits, Auth load and large aggregate responses. Add observability before scaling. Run an operational rehearsal for provider failure, rejudge, freezes and interrupted workers. Review internal errors manually before publishing. No independent security audit or managed-service verification is implied.

## Experimental Java boundary

The CheerpJ demo must stay on loopback with reviewed synthetic pairs. Browser interception does not guarantee network isolation. Previously loaded vendor scripts, open channels and the shared Java runtime remain in scope. The program and harness share writable files and process state, so returned status and streams cannot be trusted for arbitrary Java. Capture limits bound those buffers only. The optional Mac rehearsal guard samples aggregate renderer RSS growth after compilation. It can miss short spikes or reuse of committed memory, count shared pages twice, or attribute browser and runtime activity to the program. It places no hard cap on compiler, browser or Java heap memory. Treat measured memory failures as provisional and review them before scoring. The timer limits the driver's wait and initiates browser shutdown. It does not measure CPU time.

Before using competitor code, require an execution boundary with enforced memory and CPU limits, no outbound network during execution, independent result capture and teardown, and isolated per-case storage. Verify these properties with synthetic tests and review the runtime and licensing before enabling a production worker. Never use real private inputs to test the CDN path.

The separate-browser CheerpJ check reduces data shared across compilation and execution. It checks fixed Java 17 class names, headers and sizes and keeps stdin out of the compiler browser. It retains the same fixture-only restrictions. Browser request interception, shared Java output files and sampled memory are still insufficient for production judging.

The hosted option is off by default. It requires an authenticated worker and explicit administrator approval for each immutable Java source. Approval is a human trust decision, not proof of safety. Never approve unknown or obfuscated programs. The shared worker credential grants access to case inputs and reviewed source. Use a dedicated least-privilege organizer account, isolate the machine, and keep private information out of test inputs. Do not enable this mode for unrestricted public submissions.
