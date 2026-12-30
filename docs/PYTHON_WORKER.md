# Run AYPC’s WebAssembly judge on your Mac

The organizer worker runs on your computer alongside the website. It pulls one test case at a time over HTTPS. Python runs in a pinned CPython WASI module. C and C++ can be enabled with a locally installed WASI LLVM toolchain that passes the worker's C17 and C++17 checks. AYPC keeps expected answers in Supabase and calculates verdicts and scores. Your computer needs Python 3.12 or newer and internet access. Keep it awake while submissions are being judged.

## 1. Install and check the sandbox

Run these commands from the repository root. They install Wasmtime in a local virtual environment and download a pinned CPython WASI build. The project verifies the archive checksum before installing it.

```sh
python3 -m venv judge_worker/.venv
judge_worker/.venv/bin/python -m pip install -r judge_worker/requirements.txt
judge_worker/.venv/bin/python -m judge_worker.runtime
judge_worker/.venv/bin/python -m judge_worker.worker --check
```

The check exercises stdin and stdout, errors, timeouts, memory and output limits, and isolation from a host file and the worker secret. Fix a failed check before proceeding. The worker repeats this check every time it starts. The default runtime is the [CPython WASI 3.14.11 distribution](https://github.com/brettcannon/cpython-wasi-build/releases/tag/v3.14.11) running in [Wasmtime](https://pypi.org/project/wasmtime/51.0.0/).

The worker does not invoke the Mac's native compiler. C and C++ are enabled only when `--llvm PATH` points to a directory containing `clang.wasm`, `wasm-ld.wasm`, and a `sys/` WASI sysroot. The worker compiles with separate compiler and linker Wasm modules. At startup it compiles, links, and runs a C17 stdin/stdout program and a C++17 program using `iostream` and `vector`, then checks that both reject invalid source. A toolchain failing any check is not advertised. It also needs `sys/lib/wasm32-wasi/crt1.o`; the C++ check verifies that the standard library and ABI libraries can link. The adapter has not yet been verified against a released toolchain on this Mac, so C and C++ stay disabled until those checks pass. Do not use `--llvm` for a live event until the exact toolchain files have been reviewed and the checks pass.

## 2. Enable Python judging on the site

1. Finish any existing Judge0 jobs before switching the deployment. Keep the first Python event in Draft during setup.
2. Run [002_worker_heartbeat.sql](../supabase/migrations/002_worker_heartbeat.sql) and [003_worker_languages.sql](../supabase/migrations/003_worker_languages.sql), in that order, once in your existing Supabase project's SQL Editor. They create protected worker capability heartbeats. Your existing Supabase credentials cover them.
3. In `aypc-api`, set `JUDGE_PROVIDER=worker` in Production. Generate a secret with `openssl rand -hex 32`, save it privately, and add that exact value as the Sensitive Production variable `WORKER_SECRET`. Redeploy `aypc-api` and `aypc-web` from the code version that includes the worker.
4. For an existing draft, open **Setup** and save the settings to select the languages that appear in **Judge → Check**. For a new event in worker mode, Python is the default. C and C++ only appear after a worker passes their startup checks. Java is not available in this local worker yet. Each account can exist without joining a competition; only assigned or approved team members can submit. For each problem, save private test inputs and expected outputs. A reference solution is optional.

## 3. Start and verify the worker

Use the Mac’s default zsh shell from the repository root.

```zsh
export BACKEND_URL=https://aypc-api.vercel.app
read -rs 'WORKER_SECRET?AYPC worker secret: '
printf '\n'
export WORKER_SECRET
judge_worker/.venv/bin/python -m judge_worker.worker
```

After a reviewed C/C++ toolchain is installed in the required layout, add `--llvm /absolute/path/to/toolchain` to the command. The worker verifies the toolchain before advertising `c` and `cpp`. Omit the option when using Python only.

In AYPC, go to the draft’s **Overview → Judge → Check**. You should see **Python 3 (AYPC WebAssembly worker)**.

Stop the worker with Ctrl+C. During an outage jobs remain in the database. An interrupted job becomes available again after its lease expires. Use a trusted Mac account and keep the worker secret private. Wasmtime limits guest memory, execution time and output. Python receives read access only to its standard library. The C/C++ compiler receives read-only toolchain files and a temporary writable work directory with a monitored size cap. The resulting program runs in a new store with no mounted files. Wasmtime and compiler modules are security dependencies. Use a separate, minimally privileged Mac account for real contests. The worker compiles C/C++ once for every test case, which is safe for the MVP but adds judging time. Java is not advertised or supported by this worker. WASI Python and C/C++ do not provide every feature of desktop runtimes.

For a SQLite dry run, start the backend with `APP_ENV=development LOCAL_DEMO=1 JUDGE_PROVIDER=worker` and the same `WORKER_SECRET`. Use a newly initialized demo database, set `BACKEND_URL=http://127.0.0.1:8000`, and pass `--allow-local` to the worker. Production always uses HTTPS.
