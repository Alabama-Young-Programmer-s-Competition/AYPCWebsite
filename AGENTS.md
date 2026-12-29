# AYPC development

- Read README.md and the relevant guide under docs before changing a workflow. Keep both Vercel project roots independently buildable.
- Use semantic HTML, CSS and plain TypeScript modules, small helpers and semantic controls. Check narrow screens, keyboard focus and both themes. Keep server time and authorization authoritative.
- Keep FastAPI handlers small. Validate payloads with Pydantic. Put event rules in services and external execution in judging. Bind all SQL values. Lock the competition before mutating scoring data. Never return a database record containing a solution or test through an unreviewed response.
- Never run submitted or reference code on the application host. Mock judging is for local fixtures and CI. Never commit environment files or include real student records in tests.
- Add a forward SQL migration for deployed schema changes. Review RLS, test SQLite compatibility and update the database guide.
- Run the README checks. Include tests for both allowed and denied requests. State which checks could not run and why. Keep changes scoped and update documentation with behavior.
- Do not deploy, create accounts or send data to outside services without authorization.
