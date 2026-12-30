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

### C17 and C++17

The tested [WAPM clang revision](https://github.com/wapm-packages/clang/tree/5b36e27758085fa5b11c30de25e4ed80edaf365f) is an old experimental toolchain. The local installation is ignored by Git. On another machine, place the two Wasm modules and the extracted sysroot (named `sys/`) together in `judge_worker/.llvm/`. Verify the files against a trusted source. The observed SHA-256 hashes identify the tested modules only.

| Module | SHA-256 |
| --- | --- |
| clang.wasm | 310e582869203573dbbb7a06d8d5e8f9b457261f3b488bf2a37de85d227450ab |
| wasm-ld.wasm | cbc8a094232577e3f349aecb8fffcae21a5f4b64df05deda50ebdad3f671e88a |

The sysroot needs include/, include/c++/v1/ and lib/wasm32-wasi/ with crt1.o, libc.a, libc++.a and libc++abi.a. The worker runs both tools inside Wasmtime. For the tested Clang hash it supplies missing header types and instantiates libc++ templates locally. The legacy WASI bridge translates seek and file metadata layouts. Legacy poll_oneoff returns ENOSYS. Some compiler builtins, long double operations and library features may fail to link. Review the toolchain and test representative solutions for each problem before a contest.

```sh
judge_worker/.venv/bin/python -m judge_worker.worker --check --llvm judge_worker/.llvm
```

This checks the language standard macros, input, output, C++ sorting, rejection of invalid code and a C isolation probe. Both languages must pass for this invocation to start. Omit `--llvm` to run Python alone.

### Java 17 (experimental)

No compatible distribution has been verified. The adapter requires standalone WASI command modules `javac.wasm` and `java.wasm` and read-only `lib/` mounted at /lib. A native JDK cannot be used. The compiler must accept `javac -proc:none --release 17 -encoding UTF-8 -d /work/classes /work/Main.java`. The runtime must accept `java -cp /classes Main` with only /classes and /lib mounted read-only. Both must export _start and support WASI stdio.

Run `judge_worker/.venv/bin/python -m unittest judge_worker.test_java` for fixture tests. With a reviewed distribution, add `--java judge_worker/.java --check` to the worker invocation to compile a record, read two integers, verify their sum, and reject malformed Java. Leave the flag off until verified. Missing or failing requested toolchains stop startup before the worker contacts the API.

### Local browser Java 17 proof of concept

[BrowserCode](https://browsercode.io/java/run-in-browser) uses CheerpJ to compile and run Java in the browser. In Safari on the organizer's Mac, selecting Java 17 and running the program below compiled successfully. Entering `31 11` in the terminal printed `42` and the program exited with code 0.

```java
import java.util.Scanner;

public class Main {
    record Pair(int a, int b) {}

    public static void main(String[] args) {
        var in = new Scanner(System.in);
        var pair = new Pair(in.nextInt(), in.nextInt());
        System.out.println(pair.a() + pair.b());
    }
}
```

This verifies that the organizer's Mac can execute a Java 17 console program in WebAssembly. BrowserCode is a manual test surface. It does not process AYPC jobs, and its runtime does not implement the worker's WASI interface.

The [automated Java fixture](../judge_worker/cheerpj_probe/Main.java) tests the inner compile and run cycle. Open a disposable BrowserCode Java project, select Java 17, replace `Main.java` with the fixture, and select **Run**. The fixture invokes `ToolProvider.getSystemJavaCompiler()`, runs a fixed solution with two in-memory stdin streams, asserts exact stdout including the final newline, and checks that malformed source generates compiler diagnostics. The browser probe passed both cases (`31 11` produced `42`, and `-5 8` produced `3`) and rejected the malformed program. No terminal input is needed.

Use this fixture for development checks only. It runs trusted source in the same Java runtime as the test harness. A contest runner needs a fresh browser execution environment for each case and must collect output and enforce limits outside the Java program.

### CheerpJ queue demo

The experimental CheerpJ adapter starts a disposable Chromium session for each trusted Java fixture and posts the result under the original lease. The browser receives source, stdin and limits. The API credentials and expected answers stay outside the browser. The parent sets a 45-second browser deadline. The prototype does not enforce competition CPU and memory limits. It accepts only the built-in Java fixtures and connects only to an HTTP loopback API.

Both modes require Playwright in the worker's virtual environment and a Chromium executable. The runner page displays the supplied CheerpJ wordmark on both light and dark backgrounds.

**CDN mode.** Use the [official CheerpJ 5.1 loader](https://cheerpj.com/docs/changelog) with Java 17. Only the CDN demo permits a runtime frame from `https://cjrtnc.leaningtech.com` during compiler startup. Outbound browser requests are limited to GET and HEAD requests to the vendor's runtime origin, with redirects and WebSockets blocked. The runner also restricts stdin to the built-in synthetic test inputs. The check verifies exact stdout for `31 11`, rejects malformed Java, and simulates a missing loader before any Java runs.

Standalone `--check` allows 150 seconds per Java fixture on a cold browser start. Queue jobs still have the 45-second deadline. Timeout errors identify the phase that was running.

```sh
judge_worker/.venv/bin/python -m judge_worker.worker --check \
  --cheerpj-cdn --chromium /path/to/chromium
```

**Local bundle mode.** Use an [authorized self-hosted CheerpJ distribution](https://cheerpj.com/docs/licensing) with the Java 17 toolchain and `loader.js`. The browser driver serves runtime assets from the local directory and rejects requests outside its synthetic origin.

```sh
judge_worker/.venv/bin/python -m judge_worker.worker --check \
  --cheerpj-assets /path/to/cheerpj-runtime \
  --chromium /path/to/chromium
```

After the chosen check passes, start the SQLite worker demo described below. Replace `--check` with `--allow-local` and use the same loopback `BACKEND_URL` and `WORKER_SECRET` as the demo setup. Submit `FERRY_FIXTURE` from [cheerpj.py](../judge_worker/cheerpj.py) for Ferry Tickets. The Python handoff and routing tests simulate browser responses. Real Chromium execution and production isolation remain unverified. Use both paths for synthetic local fixtures only.

## 2. Enable worker judging on the site

1. Finish any existing Judge0 jobs before switching the deployment. Keep the first Python event in Draft during setup.
2. Run [002_worker_heartbeat.sql](../supabase/migrations/002_worker_heartbeat.sql) and [003_worker_languages.sql](../supabase/migrations/003_worker_languages.sql), in that order, once in your existing Supabase project's SQL Editor. They create protected worker capability heartbeats. Your existing Supabase credentials cover them.
3. In `aypc-api`, set `JUDGE_PROVIDER=worker` in Production. Generate a secret with `openssl rand -hex 32`, save it privately, and add that exact value as the Sensitive Production variable `WORKER_SECRET`. Redeploy `aypc-api` and `aypc-web` from the code version that includes the worker.
4. For an existing draft, open **Setup** and save the settings to select the languages that appear in **Judge → Check**. For a new event in worker mode, Python is the default. C and C++ only appear after a worker passes their startup checks. Leave Java disabled until verified. Each account can exist without joining a competition; only assigned or approved team members can submit. For each problem, save private test inputs and expected outputs. A reference solution is optional.

## 3. Start and verify the worker

Use the Mac’s default zsh shell from the repository root.

```zsh
export BACKEND_URL=https://aypc-api.vercel.app
read -rs 'WORKER_SECRET?AYPC worker secret: '
printf '\n'
export WORKER_SECRET
judge_worker/.venv/bin/python -m judge_worker.worker
```

For the local C/C++ installation, add `--llvm judge_worker/.llvm` to the command. The worker verifies the toolchain before advertising `c` and `cpp`. Omit the option when using Python only.

In AYPC, go to the draft’s **Overview → Judge → Check**. You should see **Python 3 (AYPC WebAssembly worker)**.

Stop the worker with Ctrl+C. During an outage jobs remain in the database. An interrupted job becomes available again after its lease expires. Use a trusted Mac account and keep the worker secret private. Wasmtime limits guest memory, execution time and output. Python receives read access only to its standard library. The C/C++ compiler receives read-only toolchain files and a temporary writable work directory with a monitored size cap. The resulting program runs in a new store with no mounted files. Wasmtime and compiler modules are security dependencies. Use a separate, minimally privileged Mac account for real contests. The worker compiles C/C++ once for every test case, which is safe for the MVP but adds judging time. WASI Python and C/C++ do not provide every feature of desktop runtimes.

For a SQLite dry run, start the backend with `APP_ENV=development LOCAL_DEMO=1 JUDGE_PROVIDER=worker` and the same `WORKER_SECRET`. Use a newly initialized demo database, set `BACKEND_URL=http://127.0.0.1:8000`, and pass `--allow-local` to the worker. Production always uses HTTPS.
