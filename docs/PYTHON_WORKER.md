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

This checks the language standard macros, input, output, C++ sorting through bits/stdc++.h, rejection of invalid code and a C isolation probe. If the toolchain lacks the GNU umbrella header, the worker supplies a header for common C++17 library facilities. It does not implement GNU extensions or missing libc++ and compiler-runtime symbols. Both languages must pass for this invocation to start. Omit `--llvm` to run Python alone.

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

After the chosen check passes, start the SQLite worker demo described below. Replace `--check` with `--allow-local` and use the same loopback `BACKEND_URL` and `WORKER_SECRET` as the demo setup. Submit `FERRY_FIXTURE` from [cheerpj.py](../judge_worker/cheerpj.py) for Ferry Tickets. The Python handoff and routing tests simulate browser responses. The original CDN rehearsal passed on the organizer’s Mac. Recheck the updated harness and limits before relying on its behavior. Use both paths for synthetic local fixtures only.

### CheerpJ separate-browser check on Mac

```sh
judge_worker/.venv/bin/python -m judge_worker.java_rehearsal --split-check
```

This opt-in check uses the installed CheerpJ 5.1 CDN runner, Java 17, Playwright, Chromium and the Mac memory monitor. No AYPC API or worker secret is needed. The compiler browser receives the fixed source without stdin. The record check transfers Main.class and Main$Pair.class. The driver checks the Java 17 header and a 32 KiB bound per class. After the compiler browser closes, a second browser prepares its trusted harness, blocks new intercepted requests, imports the classes and then receives the synthetic stdin. The test also checks malformed source and a missing loader. The CDN must be reachable during startup.

These two browsers share the trusted Python driver. The execution harness still shares Java runtime state with the fixture. The header check is not bytecode verification. This experiment cannot take arbitrary source or receive live jobs. It does not change the previously tested `--full` flow.

### Combined competition rehearsal (Mac)

From the repository root, with the existing local Python WASI runtime, LLVM toolchain, frontend dependencies, backend and worker environments, Playwright and Chromium installed, run

```sh
judge_worker/.venv/bin/python -m judge_worker.java_rehearsal --full
```

This includes the memory and offline execution checks described below. It requires the CheerpJ CDN for startup and compilation. It never connects to a deployed AYPC API. The generated loopback site and SQLite database are temporary. Do not use real submissions or private test data.

The student browser uploads a deliberately incorrect Python answer followed by correct Java, Python, C17 and C++17 solutions to Ferry Tickets. Each real worker claim must match the current built-in fixture and one of the two seeded inputs. The run checks the public freeze against the administrator's score, access denials, Python rejudging, duplicate scoring, late submission rejection, publication, CSV export and the final leaderboard. Admin actions use the temporary API. Expect Redstone Rovers in first place with 100 points and one solve. The Java-only commands below remain available.

Each Java browser checks for a previous local storage marker. Its harness refuses an existing class directory or verdict before compiling the fixture. These checks detect some accidental state reuse. They do not prove isolation from arbitrary code.

### Automated Java portal rehearsal (Mac)

From the repository root with the backend and worker virtual environments, frontend dependencies, Playwright and Chromium headless shell under `judge_worker/.venv/browsers` installed, run

```sh
judge_worker/.venv/bin/python -m judge_worker.java_rehearsal
```

This requires internet access to the CheerpJ CDN. The command builds a temporary portal, runs the standalone CDN checks and starts one disposable loopback server on a random port with fresh SQLite data. A headless browser chooses the student demo account and uploads the built-in Java source for Ferry Tickets through the editor. The worker runs two cases with the normal 45-second deadline per case. The test checks that the UI shows Accepted, 2/2, first place, 100 points and one solve, then shuts down the site. A pass covers this trusted fixture only. Keep CheerpJ disabled for real competitions.

The rehearsal also checks a 65,537-byte stdout fixture and a sleeping fixture. They are unavailable to queue callers. The harness bounds stdout at 64 KiB and stderr and compiler diagnostics at 8 KiB each. The driver injects synthetic stdin after compilation and times the Java run call separately using the configured wall time. It includes Java startup overhead. The outer browser deadline still applies. Both local and CDN modes now reject unapproved source/input pairs.

To test whether the runtime can run without further asset requests, use

```sh
judge_worker/.venv/bin/python -m judge_worker.java_rehearsal --offline-execution
```

This still loads the CDN for compilation. The harness warms up Scanner, reflection and Thread.sleep using fixed synthetic data before compiling Main. A 10 ms sleep must print `awake` within one second. In a separate browser the four-second sleep must finish offline within eight seconds and print `awake`. Only then does the rehearsal repeat that same input with the one-second cutoff. Blocked CDN byte ranges are compared in memory against that successful control, including request counts. Any new range, extra retry or non-range request makes a timeout inconclusive. Queue jobs never use this exception. Diagnostics omit URLs. Before adding stdin the driver installs a deny-all request handler for the browser context. A failure can indicate lazy runtime loads or a wall timeout. Compare with the default rehearsal to distinguish a request dependency. A pass only covers these fixtures and intercepted requests. See [security limits](SECURITY.md).

### Mac memory rehearsal

```sh
judge_worker/.venv/bin/python -m judge_worker.java_rehearsal --offline-execution --memory-guard
```

Before starting the site, the rehearsal checks a blank Chromium page with a small calculation and a fixed 24 MiB browser allocation against an 8 MiB growth threshold. Expect `Renderer memory check passed.` before the regular checks. A failed preflight stops the rehearsal. This is a browser allocation test, not a Java heap test.

The opt-in monitor uses the disposable browser's DevTools process list and macOS `/bin/ps` for renderer IDs and resident memory only. Immediately before the timed Java call it measures aggregate renderer RSS. It samples roughly every 150 ms and at completion. Growth over the problem's memory allowance cancels the evaluation, discards output and triggers browser shutdown. Missing measurements are infrastructure failures. The monitor adds some overhead to the timed run. No extra package or elevated permission is required. Do not disable sandboxing if the monitor fails.

## 2. Enable worker judging on the site

1. Finish any existing Judge0 jobs before switching the deployment. Keep the first event in Draft during setup. Finish any pending Java jobs before upgrading. Hosted worker mode defaults to Java off. The opt-in reviewed mode below uses CheerpJ. The separate Java WASI adapter remains local.
2. If not already applied, run [002_worker_heartbeat.sql](../supabase/migrations/002_worker_heartbeat.sql) and [003_worker_languages.sql](../supabase/migrations/003_worker_languages.sql), in that order, once in your existing Supabase project's SQL Editor. They create protected worker capability heartbeats. Your existing Supabase credentials cover them.
3. In `aypc-api`, set `JUDGE_PROVIDER=worker` in Production. Generate a secret with `openssl rand -hex 32`, save it privately, and add that exact value as the Sensitive Production variable `WORKER_SECRET`. Redeploy `aypc-api` and `aypc-web` from the code version that includes the worker.
4. For an existing draft, open **Setup** and save the settings to select the languages that appear in **Judge → Check**. For a new event in worker mode, Python is the default. C and C++ only appear after a worker passes their startup checks. Leave Java disabled until verified. Each account can exist without joining a competition; only assigned or approved team members can submit. For each problem, save private test inputs and expected outputs. A reference solution is optional.

## 3. Start and verify the worker

From the repository root, use the verified **backend** production origin from your Vercel project (HTTPS with no path). Check that this is the exact origin of the frontend's PUBLIC_API_URL without the trailing /api/v1 before entering the worker secret. Never use a preview URL supplied by another person. Do not paste the secret into a command or chat.

```zsh
read 'AYPC_API?Verified HTTPS API origin: '
judge_worker/.venv/bin/python -m judge_worker.worker --site "$AYPC_API" --llvm judge_worker/.llvm --preflight
```

The worker runs its local sandbox checks first, then prompts privately for WORKER_SECRET. Preflight checks the new endpoint, authentication, worker mode, non-demo response and read access to the queue and heartbeat columns. It does not advertise online status, read test inputs, claim jobs or verify database write permissions. A 404 usually means an old backend deployment or wrong origin. A 403 means to verify the secret and deployment access. A 409 means to check JUDGE_PROVIDER.

When ready to handle real queued jobs on this backend, start the worker in that terminal. It repeats the checks and asks for the secret again.

```zsh
judge_worker/.venv/bin/python -m judge_worker.worker --site "$AYPC_API" --llvm judge_worker/.llvm
```

Omit `--llvm judge_worker/.llvm` from both commands for Python alone. The existing BACKEND_URL and WORKER_SECRET environment workflow remains available without `--site`.

In the admin portal, open **Setup → Provider → Check**. Confirm the connected languages, select the ones you want under Languages and save. The list refreshes without clearing other draft edits. Only a running worker advertises support. Start with a controlled staging event and synthetic fixtures before inviting participants. The worker may claim jobs from any event on the connected backend.

Stop the worker with Ctrl+C. During an outage jobs remain in the database. An interrupted job becomes available again after its lease expires. Use a trusted Mac account and keep the worker secret private. Wasmtime limits guest memory, execution time and output. Python receives read access only to its standard library. The C/C++ compiler receives read-only toolchain files and a temporary writable work directory with a monitored size cap. The resulting program runs in a new store with no mounted files. Wasmtime and compiler modules are security dependencies. Use a separate, minimally privileged Mac account for real contests. The worker keeps up to eight compiled C/C++ modules in memory under a 16 MiB combined Wasm file budget. Each case starts a fresh Wasmtime store with its own stdin, time and memory limits. Restart the worker after installing a different toolchain. WASI Python and C/C++ do not provide every feature of desktop runtimes.

For a SQLite dry run, start the backend with `APP_ENV=development LOCAL_DEMO=1 JUDGE_PROVIDER=worker` and the same `WORKER_SECRET`. Use a newly initialized demo database, set `BACKEND_URL=http://127.0.0.1:8000`, and pass `--allow-local` to the worker. Production always uses HTTPS.

## 4. Reviewed Java on the hosted site

This experimental option is for trusted, individually reviewed console programs. It does not provide unattended isolation of untrusted Java. Use a staging deployment with synthetic data until the browser path and residual risks have been reviewed. Keep the CheerpJ logo and meet the vendor's licence conditions.

1. Deploy both updated projects. The backend needs `JUDGE_PROVIDER=worker`, a private `WORKER_SECRET`, and `JAVA_REVIEW_ENABLED=1`. Redeploy after changes. This uses the existing submissions, audit and heartbeat tables through migration 003.
2. On the Mac with the existing Python, C/C++ and CheerpJ setup, run `sh scripts/start-site-worker.sh`. Supply the verified backend HTTPS origin without /api/v1 and enter the secret privately. The worker checks its runtimes and the API before claiming work. Append `--preflight` to exit before claiming. No additional API keys are required.
3. In a draft, open **Setup → Provider → Check**, select Java and save. Java uploads must use Main.java in the default package. The class transfer accepts up to 64 ASCII class filenames, 32 KiB per class and 256 KiB total.
4. Open **Submissions → Awaiting review**. An administrator must inspect the complete program before approval. Reject anything unclear, obfuscated or unsafe. Only approve trusted console programs using ordinary stdin and stdout. Approval queues one job per case. The Mac returns output and the backend compares it and updates scores. Rejected submissions never run. Resolve pending reviews before publication.
5. Finish active jobs before disabling this option. Stop the worker with Ctrl+C. For Python/C/C++ only, use section 3.

The browser runner obtains the hosted runtime over the network. The compiler browser receives source without private stdin. The second browser blocks new intercepted requests before importing classes and stdin. Expected answers remain on the backend. A slow browser launch can exceed the 65-second worker deadline and trigger retries. See [security limitations](SECURITY.md).

## 5. Automatic Java through Judge0

Keep `JUDGE_PROVIDER=worker` to run Python, C, and C++ on the Mac. For automatic Java, configure `WORKER_JAVA_PROVIDER=judge0` and the existing `JUDGE0_URL` and provider credentials in the AYPC backend. Use a trusted HTTPS Judge0 instance with a supported Java version and enforced sandbox, network and resource limits. Judge0 receives Java source and private case inputs. Expected answers stay in AYPC. The backend requests network access disabled for each submission. Verify what the Judge0 installation enforces in staging.

Configure an external scheduler to call AYPC's bearer-protected `POST /api/v1/judging/reconcile` as described in [Deployment](DEPLOYMENT.md). In this mode that endpoint processes Java only. Finish existing Java reviews and drain jobs before changing modes. Start the Mac worker with:

```sh
sh scripts/start-site-worker.sh --managed-java
```

Check **Setup → Provider**, then verify an accepted Java program, a compiler error and a timeout in staging. Automated Java requires the separate Judge0 service and scheduler. The local CheerpJ path still requires manual review. These changes add no new database migration beyond the repository's existing migration sequence.
