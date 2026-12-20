# Parity is proven table by table through a hybrid model

Production is not built beside the prototype and compared once at the end. A copy of the prototype model has its tables switched to Snowflake marts one at a time; after each switch, table parity for that mart and page parity for all pages must pass before the next. A big-bang comparison was rejected because a difference on a page could then come from any of a dozen tables.

## Consequences

- The page-parity harness is built first and proven on two identical models.
- Both models must be refreshed for the same as-of date before a parity run.
- Until the last switch, the hybrid model still needs access to the private source files.
