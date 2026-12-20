# SaaS Metrics pipeline

The production pipeline behind the SaaS Metrics Power BI report: Salesforce-style source files are loaded to Snowflake and shaped by dbt into the tables the report reads. It replaces a Power Query prototype and must reproduce its numbers.

## Language

### The two versions

**Prototype**:
The original report model, whose tables are shaped by Power Query and DAX calculated tables and columns. It defines the expected numbers.
_Avoid_: old version, legacy, v1

**Production**:
The same report model with every table read from a Snowflake mart built by dbt.
_Avoid_: new version, v2, the dbt version

**Hybrid model**:
The production model during the build, in which some tables already come from Snowflake and the rest still come from the prototype's Power Query.

### Proof of equality

**Parity**:
Prototype and production giving the same result for the same as-of date.
_Avoid_: reconciliation, validation, matching

**Table parity**:
Parity of one mart against the prototype table it replaces, row by row and column by column.

**Page parity**:
Parity of every number a report page shows: each measure the page uses, at the page's default state and by each dimension its visuals group by.

**Parity report**:
The published result of a page-parity run: per page, the figures compared, the differences found and the tolerance applied.

### Time

**As-of date**:
The day the data is cut at: the run day in UTC, capped at the last day the source data covers. No row created after it is loaded.
_Avoid_: today, current date, refresh date

**Last closed month**:
The latest calendar month that ended on or before the as-of date.

### Layers

**Source file**:
One file as delivered by the source system or the synthetic data generator, before any change.

**Raw table**:
A source file landed in Snowflake unchanged, every column as text.

**Mart**:
A dbt table with the grain and columns of one report-model table; the only thing the report reads.
_Avoid_: final table, reporting table, gold

**Report-side object**:
Anything that stays in the Power BI model because it answers to a reader's click: measures, slicer parameter tables, field parameters, help and glossary texts.

### Business terms carried from the report

**Win-back window**:
The number of days after a contract ends within which a returning customer counts as a late renewal, not as churn followed by reactivation. A reader's choice, so ARR marts hold one copy per window step.

**ARR snapshot**:
ARR per account at each month end, with the movement class (new, expansion, contraction, churn, reactivation) against one, three and twelve months earlier.

**Stage entry**:
The first time an opportunity entered an open stage, with the stage it went to next and when.
