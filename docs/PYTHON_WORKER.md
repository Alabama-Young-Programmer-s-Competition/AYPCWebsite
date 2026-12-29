# Run AYPC’s Python judge on your Mac

The Python worker runs on your computer alongside the website. It pulls one test at a time over HTTPS and runs Python in WebAssembly. AYPC keeps the expected answers in Supabase and calculates verdicts and scores. Your computer needs Python 3.12 or newer and internet access. Keep it awake while submissions are being judged.

## 1. Install and check the sandbox

Run these commands from the repository root. They install Wasmtime in a local virtual environment and download a pinned CPython WASI build. The project verifies the archive checksum before installing it.

```sh
python3 -m venv judge_worker/.venv
judge_worker/.venv/bin/python -m pip install -r judge_worker/requirements.txt
judge_worker/.venv/bin/python -m judge_worker.runtime
judge_worker/.venv/bin/python -m judge_worker.worker --check
```

The check exercises stdin and stdout, errors, timeouts, memory and output limits, and isolation from a host file and the worker secret. Fix a failed check before proceeding. The worker repeats this check every time it starts. The default runtime is the [CPython WASI 3.14.11 distribution](https://github.com/brettcannon/cpython-wasi-build/releases/tag/v3.14.11) running in [Wasmtime](https://pypi.org/project/wasmtime/51.0.0/).

## 2. Enable Python judging on the site

1. Finish any existing Judge0 jobs before switching the deployment. Keep the first Python event in Draft during setup.
2. Run [002_worker_heartbeat.sql](../supabase/migrations/002_worker_heartbeat.sql) once in your existing Supabase project’s SQL Editor. The migration creates a protected last-seen record. Your existing Supabase credentials cover it.
3. In `aypc-api`, set `JUDGE_PROVIDER=worker` in Production. Generate a secret with `openssl rand -hex 32`, save it privately, and add that exact value as the Sensitive Production variable `WORKER_SECRET`. Redeploy `aypc-api` and `aypc-web` from the code version that includes the worker.
4. For an existing draft, open **Setup** and save the settings to select Python as the only language. For a new event in worker mode, Python is the default. Review each saved reference solution and convert it to Python as needed.

## 3. Start and verify the worker

Use the Mac’s default zsh shell from the repository root.

```zsh
export BACKEND_URL=https://aypc-api.vercel.app
read -rs 'WORKER_SECRET?AYPC worker secret: '
printf '\n'
export WORKER_SECRET
judge_worker/.venv/bin/python -m judge_worker.worker
```

In AYPC, go to the draft’s **Overview → Judge → Check**. You should see **Python 3 (AYPC WebAssembly worker)**. To verify a real run, save `print(input())` as the draft Echo problem’s reference solution with `hello` as the private input and expected output. Open the problem and click **Validate saved tests**. The reference run should be **Accepted** in Submissions. Try a deliberately wrong reference and verify **Wrong Answer** before restoring the correct version. Rehearse concurrent submissions before a real competition.

Stop the worker with Ctrl+C. During an outage jobs remain in the database. An interrupted job becomes available again after its lease expires. Use a trusted Mac account and keep the worker secret private. Wasmtime limits the guest’s WebAssembly memory, execution time and output. The guest receives the submission, one test input and read access to the Python standard library. The runtime is a security dependency. Keep it updated, and use a separate, minimally privileged account for real contests. One worker processes one test at a time. The configured time limit includes Python startup and applies to wall time. WASI Python lacks some OS and third-party features of desktop Python.

For a SQLite dry run, start the backend with `APP_ENV=development LOCAL_DEMO=1 JUDGE_PROVIDER=worker` and the same `WORKER_SECRET`. Use a newly initialized demo database, set `BACKEND_URL=http://127.0.0.1:8000`, and pass `--allow-local` to the worker. Production always uses HTTPS.
