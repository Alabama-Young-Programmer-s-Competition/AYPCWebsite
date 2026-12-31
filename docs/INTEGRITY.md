# Running an integrity review

Choose settings before opening registration. Explain allowed resources, accessibility accommodations and how teams can contest a finding. No rule changes eligibility, verdicts, standings or Java safety approval.

- **Agreement** requires each eligible competitor to acknowledge the rules before accessing live problems or submitting. Practice is outside monitoring. The portal describes enabled checks even without the agreement.
- **Monitoring** records problem opens, submissions and initial judging completions when any tracking feature is on. AYPC has no separate Run button. Visibility changes, window focus, fullscreen exits, editor paste sizes and history are individually optional. Fullscreen is voluntary. Browser fullscreen support varies. Large-paste warnings can work locally with paste recording off.
- **History** saves changed Monaco drafts about every 45 seconds, on large additions, language changes, navigation and submission. Snapshots are scoped to account, team, problem and language, up to 64 KiB each. They can contain unfinished work. With history off, paste monitoring records length only. No clipboard polling, screenshots or off-site tracking.
- **Delivery** uses a 15-second batch timer, up to 32 events and 150 KB of snapshot payload per request, retrying with stable IDs. A per-tab session buffer holds up to 64 records and 180,000 source characters across reloads. Sign out on shared devices. Offline, hidden, discarded or closed pages and late batches can lose events. Server receipt time is authoritative. Client times, source and counts are untrusted, even when plausible.

## Reviewing signals

Use **Integrity** to filter by team name, problem, activity and status. Refresh explicitly to keep your place while reading. Select **View code** on successive snapshots to review development. Use **Review** to add notes, begin review, dismiss or resolve. Manual submission review lets admins open a case from a submitted row with an explanation. This never holds up judging. Reviewed counts include dismissed and resolved cases. An unresolved match counts both teams.

Defaults flag pastes of 300 characters, four tab departures or three fullscreen exits in five minutes, or additions of 500 characters within 30 seconds before submission or within one minute after returning from 120 seconds away. Addition size measures the largest single net insertion since a snapshot. Absence signals require both tab and history monitoring. These thresholds can be changed in Setup. Focus loss alone never flags. File uploads, accessibility tools, formatting, device dialogs, network issues and ordinary problem-solving can explain records. Review context and ask teams for an explanation before taking action. There is no AI classifier.

## Comparing submissions

After the event select a problem, expand **Compare submissions**, enter any shared starter code and run the scan. The scan compares the latest live submission per team and language within that problem, including unsuccessful attempts. It never compares reference solutions. It compares only different teams using the same language. Use both source buttons to check the normalized matching excerpt in context.

The lightweight lexer skips whitespace and ordinary comments. It compares sets of eight-token sequences, subtracts sequences from supplied starter code, and skips solutions with fewer than 35 distinct remaining sequences. The score is twice the intersection size divided by the sum of the two set sizes. The default review threshold is 85%. Very short programs, common templates, unusual literals, renamed variables and reordered code can produce misleading results. This is not a complete language parser.

Each scan samples at most 32 latest team/language entries ordered by language then team ID, reads the first 4,000 tokens per entry and stores at most 50 qualifying pairs. The interface warns on a partial scan. Repeat scans preserve existing reviews and do not retract earlier flags. Larger events need a paginated offline review process before relying on coverage.
