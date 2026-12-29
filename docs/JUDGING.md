# Judging and scoring

## Provider contract

The provider discovers languages, creates asynchronous executions and polls provider tokens. It never evaluates source. Configure an HTTPS Judge0 CE-compatible base URL without a trailing submissions path. The API sends a configured authentication header and optional RapidAPI host header. The service discovers IDs from /languages at launch checks and for new jobs. It recognizes Python 3, C, C++ and Java names, prefers explicit C17, C++17 and Java 17 labels, then higher versions. Check actual compiler defaults when the provider only names GCC. Set JUDGE0_STANDARD_FLAGS=1 if the gateway supports custom compiler options for both C and C++. This requests -std=c17 and -std=c++17. Otherwise the provider default dialect applies. Java programs must declare Main.

Judge0 receives base64 source and a single stdin with network disabled, wall and CPU limits, memory in KiB and a file cap. Expected answers remain in the application database. Confirm operator-enforced network isolation, limits and retention before use. See the [Judge0 API](https://ce.judge0.com/). The application uses output comparison after execution. Memory exhaustion detection is best effort because some engines report generic runtime errors.

The local MockJudgeProvider accepts text containing MOCK_ACCEPT, passes case zero for MOCK_PARTIAL and fails other cases. Production defaults to Judge0. Set `JUDGE_PROVIDER=worker` to use the [organizer’s Python WebAssembly worker](PYTHON_WORKER.md). This worker has no access to Supabase. AYPC shares a submission source and one test input over an authenticated lease and compares the reported stdout to the saved expected output on the server.

## Import and validate

Use a UTF-8 JSON array of 1–100 objects. Each string is at most 65,536 characters. Keep the whole save below 3.5 MB. Preserve any required final newline explicitly.

```json
[
  {"stdin":"4 3\n","expected":"5\n"},
  {"stdin":"0 2\n","expected":"0\n"}
]
```

In Problems, add the tests and reference solution. Save, reopen and select **Validate saved tests**. Review the reference row in Submissions. Editing the draft problem clears earlier reference runs. Public examples are independent of scored cases.

- Exact comparison preserves every character. Lines mode tolerates line ending differences and trailing whitespace. Tokens mode splits on whitespace.
- Source is limited to 65,536 UTF-8 bytes. Each team can enqueue ten submissions per minute. A request ID is unique per account and event.
- Each case has an independent leased job. One worker call claims at most eight jobs, using SKIP LOCKED in PostgreSQL. It either sends a new execution or polls a token. No background loop is required.
- Each claim expires after 30 seconds. Pending executions return to the queue after one second. Transient failures back off exponentially. Four failures or exhaustion of the polling budget produces an internal error. The first failing case in input order sets the verdict unless an internal error occurs.
- The service uses authenticated polling. There is no public callback handler. Each completion must match a current lease. Repeated deliveries, stale leases and old rejudge generations cannot add duplicate points. A crash between upstream acceptance and token persistence can cause duplicate provider charges. Monitor usage.
- Rejudge from the submission detail dialog to recompute all tests. The submission keeps its timestamp. Inspect recurring internal errors before publishing.

## Ranking policy

For each scored problem, take the best earned points through the first acceptance. Default scoring requires every case. Partial scoring floors points multiplied by passed/total. Optional penalty points apply to each judged incorrect submission before the first solve, including unsolved problems. The overall score cannot be negative. Internal errors and incomplete submissions do not count. Practice and reference runs never affect standings.

Rank by score within each division. Optional solved-count or fewest-attempts preferences come before time. The default time key is the original timestamp of the last improvement in earned points. Penalties do not reset it. Team name and ID break residual ties. Replacing a verdict recomputes these keys from the ordered submission history.
