# Team workflow

Start with the README demo. If this checkout has no Git metadata, initialize a local main branch using `git init -b main` in a writable checkout. Review `git status --short` before staging files. Keep a private GitHub remote and configure required CI checks and review for main.

1. Open an issue with an example workflow and expected behavior. Create a short branch such as `feature/team-approval`.
2. Add a test that exercises the changed rule. Change the API and the typed client together. Keep database migrations forward-only after release.
3. Run all README checks. For UI work include desktop and mobile screenshots using fictional data. Test both themes. For access changes test competitor, assigned judge, unrelated team and admin.
4. Review the staged diff for credentials, generated databases and student records. Open a small pull request with test results, deployment effects and rollback notes. Have another developer review before merge.

Keep dependency changes explicit. Generate package-lock.json on a connected machine, review it, then use npm ci in CI. Record provider differences and any event policy changes in the guides.
