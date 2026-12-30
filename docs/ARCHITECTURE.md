# Architecture

The browser authenticates directly with Supabase Auth. It uses a bearer access token for the versioned FastAPI API. The service verifies the token with Auth on each request and reads roles from PostgreSQL. A profile belongs to one hosting organization. Judge grants are competition-specific. The browser never asks PostgREST for event data.

- `frontend/src/main.ts` owns session, navigation and refresh. Pages share the typed View contract. Monaco loads on demand in a local worker. Draft keys include user, contest, team, problem and language. Signing out clears drafts on that browser.
- `backend/main.py` exports the ASGI application. `app/security.py` resolves identity and the event transaction. Routes call domain services, using one small SQL adapter. SQLite shares the portable migration prefix for local use.
- `services/events.py` resolves release windows and validates changes. `management.py` builds role-specific views. `scoring.py` derives standings from immutable submission times and current verdicts. `judging/` separates external I/O from queue ownership.

## Browser implementation

The build renders two static pages with the shared header in frontend/index.html. The build adds section navigation to the homepage. The portal uses its workspace navigation after sign-in. The public homepage at `/` uses frontend/pages/home.html for event details, announcements, registration information, and the contest guide. Edit that file when the organizer supplies confirmed details or published links. The competition portal at `/portal/` loads the sign-in and workspace code from main.ts. Both pages share the theme preference in site.ts.

Standard TypeScript modules generate the changing workspace sections using the escaping helper in components/ui.ts. Dynamic attribute values must be quoted. Never interpolate untrusted data as an attribute name, raw HTML, a URL scheme or a class of executable content. Problem Markdown is separately sanitized. Event delegation handles clicks and forms. State refresh leaves editors and active forms intact.

CSS lives in src/style.css, including Tailwind utilities compiled by the CLI. The public pages and portal share light and dark tokens. Organizer accent colors apply to workspace primary buttons with contrast-preserving tones. On narrow screens, workspace navigation opens as a drawer and wide tables scroll within their sections. The small build.mjs script bundles browser TypeScript, Monaco and its worker with esbuild. Node is needed only during build or local development. Vitest is used solely for testing and can bring its own transitive tooling. The static deployment serves dist. Run npm run dev for automatic rebuilds and reload the browser after edits.

## State and consistency

Draft → registration → ready → live → finished → published → archived. Opening registration validates rules, divisions, release flags, languages and schedule. Configuration locks then. Access to signups additionally checks the configured opening time. Closing registration early and starting early are explicit staff actions. Scheduled transitions materialize on the next event transaction using server time. No request is required at the exact start. A scheduled start retains its original end even if the first request arrives late. Manual starts use the actual launch time. Optional practice problems are accessible from practice start until launch and never count toward standings.

Event operations serialize on a PostgreSQL competition row. Local SQLite uses an immediate transaction. Workers claim short leases separately, release the transaction during external calls and lock the competition again before persisting results. A scheduled freeze captures the previous table before processing the first post-cutoff result. Staff see current standings. Participants still see personal verdicts. Manual unfreeze overrides the schedule. Publication clears the freeze, requires a drained queue and disallows further rejudging.

The browser polls the selected event every 12 seconds while visible (every 4 seconds in the local demo) and refreshes after mutations. Scheduled polls skip busy periods and wait for the previous poll to finish. A single aggregate response keeps views consistent. This trades read scalability for simplicity. Measure lock contention, Auth traffic and response size before increasing team capacity. The UI countdown interpolates from the latest server time. The server checks deadlines again independently.
