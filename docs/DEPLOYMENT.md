# Deployment runbook

Use separate staging and production resources. Obtain approval before creating external accounts, publishing a repository or deploying services. The root environment example inventories both projects. Use the example in each app directory for actual configuration. Never paste backend credentials into frontend variables.

## Supabase

1. Create a project near the backend region. Keep the database password in a secret manager. Run the numbered SQL files in order in the SQL editor. Leave seed.sql out of production.
2. Enable email/password Auth and email confirmation. Set the site URL to the deployed frontend's `/portal/` URL and allow only the intended preview and production redirects. Configure email delivery and Auth rate limits. Copy the project URL and publishable key into backend SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY and their PUBLIC_ counterparts in the frontend.
3. Use the [Supabase transaction pooler](https://supabase.com/docs/guides/database/connecting-to-postgres) connection string in DATABASE_URL, including the project-qualified database user and percent-encoded password. The service requires TLS and disables prepared statements. Use a trusted role with table access and RLS bypass. Limit its grants to this application in production. Never distribute the URL to clients.
4. After the first organizer verifies their address, signs in and visits the application, confirm the account UUID with the organizer and Auth dashboard. Run this once in the trusted SQL editor, replacing the UUID. Verify exactly one updated row. Refresh the browser.

```sql
update public.profiles as p set admin=1
from auth.users as u
where p.auth_id=u.id and u.email_confirmed_at is not null
  and u.id='<verified-organizer-uuid>'::uuid
returning p.id,p.email;
```

There is no public administrator signup. Other staff must sign in once to appear in People. Assign judges separately for each event.

## Automatic judging

For Python 3, C17 and C++17, follow the [organizer worker deployment and preflight](PYTHON_WORKER.md#2-enable-worker-judging-on-the-site). For optional Java 17 see [reviewed Java on the hosted site](PYTHON_WORKER.md#4-reviewed-java-on-the-hosted-site). Finish pending jobs before switching providers. It pulls jobs from Vercel and runs them on an organizer computer. The rest of this section covers the optional hosted Judge0 setup.

### Judge0 and reconciliation

Obtain an isolated Judge0 service. Set JUDGE_PROVIDER=judge0, JUDGE0_URL and JUDGE0_KEY on the backend. Use JUDGE0_HEADER=X-Auth-Token for that authentication scheme. For a RapidAPI gateway use X-RapidAPI-Key and set JUDGE0_HOST to the gateway host. Ensure all enabled runtimes and resource limits work. Check the Overview status and execute reference tests for each language.

Generate a random WORKER_SECRET with at least 32 bytes of entropy. Configure a trusted external scheduler or queue worker to issue the following authenticated POST every few seconds during events and reference validation, continuing until pending jobs reach zero. Store the secret in the scheduler's encrypted environment. Do not put secrets in URLs.

```sh
curl --fail --max-time 25 -X POST -H "Authorization: Bearer $WORKER_SECRET" \
  "$BACKEND_URL/api/v1/judging/reconcile"
```

The included runner works from a team-operated machine that stays online during the event. On macOS with zsh, start it from the repository root. Enter the secret when prompted. The terminal hides your input.

```zsh
export BACKEND_URL=https://aypc-api.vercel.app
read -rs 'WORKER_SECRET?AYPC worker secret: '
printf '\n'
export WORKER_SECRET
sh scripts/run-judge-worker.sh --once
```

If the one-time check succeeds, run `sh scripts/run-judge-worker.sh` in the same terminal to process jobs continuously. Stop it with Ctrl+C. The runner only calls the backend, and the backend sends the tests to the configured Judge0 service. It requires curl, an internet connection and the existing Vercel worker secret. Leave the machine awake while judging. For an unattended event, run it under a supervisor that restarts it if the process or host stops.

Minute-level cron is usually too slow for live judging. Each test takes at least two job operations. Budget throughput accordingly. Use bounded concurrent invocations within the provider quota, monitor errors and alert on queue age. Keep function timeouts and database latency within the lease budget. A dropped call recovers by lease expiration. Do not rely on an open dashboard for production processing.

## Vercel projects

1. Initialize Git if needed, review ignored files and commit the sources on a feature branch. Use a private GitHub repository approved by the organizer. Run CI and review the diff before importing.
2. Create a project rooted at `backend/`. Choose [FastAPI](https://vercel.com/docs/frameworks/backend/fastapi). The app is exported by main.py. Supply all backend values from backend/.env.example, with APP_ENV=production and LOCAL_DEMO=0. Set FRONTEND_ORIGINS to the exact frontend origin including scheme and no trailing slash. Separate additional trusted origins with commas and no spaces.
3. Create a separate static project (Other preset) rooted at `frontend/`. Use npm install, npm run build and dist. Set PUBLIC_API_URL to the HTTPS backend origin plus /api/v1, PUBLIC_LOCAL_DEMO=0 and the two public Supabase values. Redeploy on changes to build-time variables.
4. Reconcile final URLs with CORS and Auth redirects. Keep previews separate from production. Verify the public homepage at `/`, direct access to `/portal/`, login, private-data denial, language discovery, scheduler access and a full mock event on staging with real sandbox test programs. Confirm backups, clock handling, freeze, rejudge and CSV export before opening registration.

Free plans can have sleeping databases, email limits, function time and request quotas, slow schedules or restricted judge capacity. Check the actual plans before promising a contest size. Use local fixtures for development, measure realistic load in staging and reduce event size if needed. No paid services are required for the local demo.
