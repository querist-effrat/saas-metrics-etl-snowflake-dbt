# Issue tracker: GitHub

The spec and tickets for this repo are GitHub issues in `querist-effrat/saas-metrics-etl-snowflake-dbt`; use the `gh` CLI. Each ticket is closed by a pull request that carries its test and parity results and a plain-language walkthrough. Pull requests merge without a human review when the merge rule in `CLAUDE.md` is met (owner's decision, 2026-12-20).

- Create: `gh issue create --title "..." --body "..."`; read: `gh issue view <n> --comments`; close through the pull request ("Closes #n").
- Blocking: GitHub issue dependencies where available, else a `Blocked by: #n` line at the top of the body.
- Label for agent-ready tickets: `ready-for-agent`.
- External pull requests are not a request surface.
