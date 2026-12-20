# SaaS Metrics ETL (Snowflake + dbt)

## Agent skills

### Issue tracker

Spec and tickets are GitHub issues in this repo. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: `CONTEXT.md` and `docs/adr/`. See `docs/agents/domain.md`.

## Rules

- Never commit rows of source data, row-level differences, credentials, keys or `profiles.yml`. Parity output is aggregated only (ADR 0001).
- Merge rule: a pull request merges when the dbt build and tests pass, table parity (per-column summaries) shows no difference, page parity shows no difference on any page, and the automated code review has no blocking finding. Every pull request body carries a plain-language walkthrough of the SQL and dbt concepts it uses.
- Use the glossary's terms. No `current_date` in models: the as-of date is a dbt variable.
