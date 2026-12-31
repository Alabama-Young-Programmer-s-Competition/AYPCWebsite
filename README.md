# Alabama Young Programmer's Competition

AYPC is a competition host for a single organization running multiple events. The HTML, CSS and TypeScript client and FastAPI service are independent Vercel projects. Supabase owns identity and PostgreSQL storage. Automatic judging can run through Judge0 or the organizer's WebAssembly worker. Python, C17 and C++17 have passed local worker checks. C and C++ require a separate WASI LLVM toolchain. The [experimental CheerpJ worker](docs/PYTHON_WORKER.md#4-reviewed-java-on-the-hosted-site) supports admin-reviewed Java 17 programs on a Mac. It is disabled by default.

## Try the local demo

Use Python 3.12, Node 22 and npm. From the repository root, open two terminals. These examples use a POSIX shell.

```sh
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python demo.py
APP_ENV=development LOCAL_DEMO=1 JUDGE_PROVIDER=mock python -m uvicorn main:app --reload
```

```sh
cd frontend
npm install
PUBLIC_LOCAL_DEMO=1 npm run dev
```

Open [localhost:5173](http://localhost:5173) for the public event site and choose **Competition portal** to sign in. Run the initializer once per database. It refuses to overwrite an existing file. Set DEMO_DB to a new filename for both Python commands to create a fresh sandbox. Demo identities are fixed local fixtures, so keep the API bound to loopback. The browser advances demo jobs while open.

1. Select **student** and open Ferry Tickets. Submit a Python draft containing `# MOCK_ACCEPT`. The mock does no execution. Any other ordinary text fails. Inspect the verdict and standings.
2. Open a second browser session as **admin**. Use Overview to freeze, extend, end or publish. Inspect a verdict in Submissions and download the CSV from Leaderboard. The demo starts live and lasts two hours.
3. To rehearse setup, create a new event. Enter rules, choose languages and save. Leave automatic scheduling off to start manually. Add at least one published non-practice problem with tests for every division. Leave the reference solution blank if you already know the expected outputs. Choose **Publish for the main round** under Availability and save the problem. Select **Review setup**, then **Open registration**. Reload the student session to refresh the event list. Register a team, then join from **partner** using the invite code. Approve as needed under People.
4. Choose **Start now** from Setup or Overview. This closes registration. With teams assigned in People you can skip registration entirely. For timed events, enable automatic scheduling in the draft, enter local times, save and open registration to activate it. Assign judges under People. Results become immutable on publication.

## Checks

```sh
(cd backend && .venv/bin/python -m pytest)
(cd frontend && npm run lint && npm run typecheck && npm test && npm run build)
```

The database and scoring tests also run with `cd backend && python -m unittest tests.test_workflow` using just Pydantic 2. CI runs the full commands and checks the migration against PostgreSQL with minimal Auth stubs. Commit the npm lockfile after the first networked install.

For an optional local Mac integration test, see the [Combined competition rehearsal](docs/PYTHON_WORKER.md#combined-competition-rehearsal-mac). It uses synthetic fixtures and a temporary site. Browser Java remains experimental.

## Guides

- [Architecture](docs/ARCHITECTURE.md) and [data model](docs/DATABASE.md)
- [API](docs/API.md) and [judging, test imports and scoring](docs/JUDGING.md)
- [Run the WebAssembly judge on your Mac](docs/PYTHON_WORKER.md)
- [Deployment and first administrator](docs/DEPLOYMENT.md) and [security review](docs/SECURITY.md)
- [Contributing](docs/CONTRIBUTING.md) and [roadmap](docs/ROADMAP.md)

Run a staging rehearsal before hosting students. The managed integrations and serverless capacity need verification in your environment.

## Competition integrity

Apply migration 004 and schedule expiry cleanup as described in [Database](docs/DATABASE.md). In a draft, open **Setup → Integrity settings**, select only the checks you need, and save. All switches default off. The agreement, monitoring and review queue apply to the live round. Review activity under **Integrity**. After the event, select a problem to run a similarity scan. See [Integrity](docs/INTEGRITY.md) for the review process and limits.

## Hosting and registration

Apply [migration 005](supabase/migrations/005_competition.sql) after 004 before upgrading the API. See [Database](docs/DATABASE.md). Sign in and use **Find competitions** to register or join with a team invite. Teammates see the part of each member's email before the @ symbol.

- **Overview** provides a signed-in spectator display and a read-only administrator preview for a selected team after acknowledgment. Use a dedicated ordinary account for projection.
- **Reopen registration** returns a ready competition to registration while keeping its teams. Scheduled events reopen through the scheduled start. Manual events wait for the next admin action.
- **Setup** supports edits through the live round. Scoring changes affect existing results. Use Extend time to adjust a running clock. Deleting an event requires typing its name and permanently removes its event records, including review and audit history.
- **Problems** supports an introductory statement, separate constraints, examples, a PNG diagram and a downloadable PDF. To use Typst, export a PDF in your authoring environment and attach it. The repository has no bundled Typst runtime or sandboxed compiler. Existing sanitized Markdown stays readable. Each attachment has a 1 MiB limit and PNG dimensions are limited to 4096 per side. Use trusted author-provided PDFs. Signature checks cannot certify PDF content.
- To create a bonus, choose a published main problem in **Bonus challenge**. Give the variant its own title, tests, divisions, eligibility and reward. Prize-only variants contribute zero points, solves or penalties. The accepted entries table lists candidates for manual eligibility review. Language restrictions are enforced on submission.
- **End early** and the scheduled deadline both cancel unfinished attempts, including pending Java reviews. Finish any desired reviews and rejudging before ending. Standings then show final placements when visible. Select **Publish results** to publish explicitly.

## DOMjudge

To run judging on a separate DOMjudge installation, follow [DOMjudge setup](docs/DOMJUDGE.md) for the migration, environment variables, problem import and staging rehearsal.
