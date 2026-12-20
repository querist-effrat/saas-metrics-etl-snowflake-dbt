# The pipeline ends at the mart; measures stay in DAX

"The entire ETL" moves to dbt: every Power Query step, every DAX calculated column and every DAX calculated table that reads data or the as-of date, plus the quota rule that was a Python script. The 825 DAX measures, slicer parameter tables, the field parameter and static text tables stay in the Power BI model, because they answer to a reader's click at query time, which a batch pipeline cannot see. Moving measures to SQL was rejected: it would freeze every slicer combination into tables or need a semantic layer the report cannot read.

## Consequences

- Where a reader's choice changes row-level logic (the win-back window), the mart holds one copy per choice and the report picks the copy.
- The as-of date is a build variable, so columns such as "months back from the as-of date" are computed in dbt and are valid only for that run.
- S&M expenses remain a source file: they are synthetic input data with random noise, not a transformation.
