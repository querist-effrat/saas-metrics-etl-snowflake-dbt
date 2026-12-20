# Source data stays private in a public repo

The repo is public as a portfolio of the SQL, dbt and Snowflake work, but the source files (synthetic Salesforce-style CSVs) stay in a private repo by the owner's decision (2026-12-20). The loader's code is public and reads the private files with a secret; the repo publishes code, test results and aggregated parity reports, never rows.

## Consequences

- A reader cannot run the project on this data; the README says so and the parity reports stand in for a run.
- CI needs a token to the private data repo; pull requests from forks cannot build.
- Nothing row-level (table-parity diffs, seeds built from source data, sample rows in docs) may be committed.
