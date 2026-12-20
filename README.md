# SaaS Metrics ETL: Snowflake + dbt

The ETL behind a B2B SaaS metrics report (bookings, pipeline, ARR, retention, unit economics), rebuilt in Snowflake and dbt from a Power Query prototype and proven equal to it by parity tests.

**Status: in progress.** The plan is the [spec](../../issues/1); the work is the open and closed [issues](../../issues) and their pull requests.

## How this was built

1. **Prototype.** The report was first built in Power BI with all data shaping in Power Query and DAX calculated tables, on synthetic Salesforce-style data. That model defines the expected numbers.
2. **Production.** This repo moves that shaping to Snowflake (raw tables) and dbt (staging, intermediate, marts). The report's measures stay in DAX; see [the decision records](docs/adr).
3. **Parity.** A copy of the report model is switched to the dbt marts one table at a time. After every switch each mart is compared with the table it replaces, and every number on every report page is compared between the two models. A pull request merges only when dbt tests and both comparisons pass.

**Who did what.** Effrat Katz directed the work: scope, metric definitions, decisions and the acceptance rules above. The code was written and run by Claude Code (Anthropic's coding agent) working from tickets; commits carry its co-author line. Decisions are recorded in [docs/adr](docs/adr) and the vocabulary in [CONTEXT.md](CONTEXT.md).

**Data.** The source data is synthetic and private. This repo holds code, tests and aggregated comparison results, never rows, so the project cannot be run on that data by a reader.
