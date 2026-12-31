# Use DOMjudge for AYPC judging

AYPC handles accounts, submissions, eligibility, timing and scoring. A separate DOMjudge 9.0 installation compiles submissions and runs its imported test cases. Use a staging AYPC backend and a private DOMjudge contest for the first rehearsal.

## Set up the judge

1. Set up a DOMserver with HTTPS and at least one Linux judgehost. A Linux machine with the required cgroups can run the judgehost directly. The Vercel backend calls the API. [DOMjudge installation checklist](https://www.domjudge.org/docs/manual/9.0/quick-install.html) · [Judgehost requirements](https://www.domjudge.org/docs/manual/9.0/install-judgehost.html)
2. In DOMjudge, create a private contest, an enabled relay team, and a service account with API reader and API writer roles. Keep the service account separate from the judgehost account. Set the DOMjudge contest window to cover the AYPC window. AYPC sends the original submission timestamp, including on retries.
3. In the AYPC problem editor, use **Download DOMjudge package** and import the ZIP into the DOMjudge contest from the jury interface. The ZIP includes private cases. Keep it private. Give each AYPC problem, including bonuses, its own DOMjudge problem and record both IDs. The AYPC problem list in the dashboard API returns the ID in its `id` field. Confirm the expected outputs, checker behavior, time limits, memory, and compiler versions on DOMjudge. The export transfers the base time limit. Configure remote language factors and any other limits in DOMjudge and verify parity before launch. [DOMjudge problem format](https://www.domjudge.org/docs/manual/9.0/problem-format.html)

Apply `supabase/migrations/006_domjudge.sql` after 005 and before deploying the updated API. Wait for pending jobs to finish on the previous provider before switching. The provider selector applies to the entire backend deployment. Existing job leases stay with their original provider.

Set these variables in the AYPC **backend** environment. Use the exact API root for the installed version, including the API version segment if required. Keep the password and worker secret in sensitive variables. Enter JSON values as single-line strings.

```dotenv
JUDGE_PROVIDER=domjudge
DOMJUDGE_API_URL=https://judge.example.org/api/v4
DOMJUDGE_USERNAME=aypc-relay
DOMJUDGE_PASSWORD=<service-account-password>
DOMJUDGE_CONTESTS={"aypc-event-id":{"contest":"domjudge-contest-id","team":"domjudge-relay-team-id","problems":{"aypc-problem-id":"domjudge-problem-id"}}}
DOMJUDGE_LANGUAGES={"python":"python3","c":"c","cpp":"cpp","java":"java"}
```

The language mappings above are defaults. Check the IDs against the installed API. Configure the existing authenticated scheduler to POST `/api/v1/judging/reconcile` every few seconds with the `WORKER_SECRET` bearer token as described in [Deployment](DEPLOYMENT.md). The old Mac worker does not process DOMjudge jobs.

## Rehearse the switch

1. Check **Setup → Provider** and start a staging competition. Launch verifies language IDs, problem mappings and the relay team through DOMjudge's API. Confirm the judgehost is connected separately in the DOMjudge jury interface.
2. Submit a known passing and failing program from AYPC. Include a Java program using `Main`. Confirm verdicts arrive in AYPC and verify scores, retries and time limits.
3. End a staging contest while a test submission is pending. Confirm the AYPC submission is cancelled and results are publishable. DOMjudge may finish the remote run after AYPC invalidates its lease.

AYPC remains the official scoreboard. DOMjudge receives source under the dedicated relay team and reports aggregate verdicts. This first adapter uses full-credit scoring and supports main-round problems, including bonuses. Practice rounds, partial credit, in-portal reference validation and individual case results are unavailable in this mode. Validate reference submissions in DOMjudge. Rejudging in AYPC sends a new DOMjudge submission with a new attempt ID.

The integration uses DOMjudge's caller-assigned submission IDs to recover from lost responses and polls judgements by submission ID. Mock HTTP tests cover this contract. A rehearsal against the live installed version is required before competition use. [DOMjudge 9.0 submission API source](https://github.com/DOMjudge/domjudge/blob/9.0.0/webapp/src/Controller/API/SubmissionController.php)
