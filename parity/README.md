# Page-parity harness

One command compares every number each report page shows between two semantic models, **prototype** and **production**, for the same **as-of date**, and writes a **parity report**. It is the acceptance test of the whole migration (ADR 0003): a pull request merges only when it shows no difference on any page.

## How it works

1. **Generate the query list** (once per report change; no model needed).
   `python parity/generate_queries.py <report definition folder>` (or set `PARITY_REPORT_DEFINITION`) reads the report's PBIR files and writes `parity/queries/<page-slug>.json`, one file per page (hidden and tooltip pages included). Per page it writes:
   - one DAX `EVALUATE ... SUMMARIZECOLUMNS(<group-by columns>, <filters>, "name", [measure], ...)` per distinct visual shape: the columns the visual groups by, the measures it shows, and its static filters;
   - one **default-state query**: every distinct measure the page binds, no grouping (`ROW(...)`, inside `CALCULATETABLE` when filters apply);
   - identical queries are merged (the entry lists every visual that uses it);
   - a `skipped` list: every visual or filter that could not be translated, with the reason and what is still covered.
2. **Run** (needs two running Power BI Desktop models, both refreshed for the same as-of date).
   `python parity/run_parity.py --prototype localhost:<port> --production localhost:<port>`
   It first reads `MAX('As Of'[Date])` on both and refuses to compare if they differ (exit 2). Then each query runs on both models.
3. **Compare** (`compare.py`): rows are joined on the group-by columns.
   - text keys exactly (a key pair that differs only by case or trailing space shows up as two one-sided rows with a hint);
   - integer vs integer (counts): must be equal;
   - other numbers: `abs(a-b) <= abs_tol + rel_tol * max(|a|,|b|)`, defaults `1e-9` and `1e-6` (`--rel-tol`, `--abs-tol`; printed in the report);
   - blank vs 0: kind "blank vs zero"; blank vs a value: "blank vs value";
   - a row on one side only, a measure column missing on one side, or a query that fails on either side: differences.
4. **Parity report**: `parity/reports/<as-of-date>/page-parity.md` and `.json`: summary table first (queries, figures compared, differences, skipped visuals per page), then per-page differences (measure, group key, both values, kind). Exit code 1 when any difference exists.

Find the ports of running models with `python parity/run_parity.py --list-instances` (reads `%LOCALAPPDATA%\Microsoft\Power BI Desktop\AnalysisServicesWorkspaces\*\Data\msmdsrv.port.txt`, then asks each for its database name and as-of date).

## Install

- Python 3.12. The generator, comparison, report and tests use only the standard library (tests: `pip install -r parity/requirements-dev.txt`, run `python -m pytest parity`).
- The runner needs `pip install -r parity/requirements.txt` (pythonnet) and Power BI Desktop installed on the same machine: it loads Desktop's own `Microsoft.PowerBI.AdomdClient.dll` (`C:\Program Files\Microsoft Power BI Desktop\bin`; set `ADOMD_DLL` for another location). The model is queried over the local Analysis Services port Desktop opens. All model access is the one function `run_parity.execute(connection, dax)`.

## What is covered

Every measure used by a data visual, at the page's default state and in each grouping its visuals use, for all pages. Static filters of the visual, the page and the report (`In`, comparisons, `And`, `Or`, `Not`, null tests) are applied. A slicer's stored selection (for example the assumption sliders' default values) is applied to every other visual on its page, except where the page's visual interactions say "no filter" for that slicer.

## What is not covered

- Anything depending on a reader's click: cross-filtering between visuals, bookmarks, drillthrough context, a different slicer pick. Only the saved state of the report is compared.
- Filters on a measure, Top N and relative-date filters: the filter is dropped, the unfiltered grouping is compared, and the visual is listed in `skipped` (`filter_dropped`).
- Field-parameter visuals: measures only (`measures_only`), because which field is shown depends on the reader's pick.
- Drillthrough page filters carry no stored value; those pages are compared unfiltered.
- A visual with no measure (for example a glossary table), slicers' own value lists, textboxes, buttons, shapes, images: no query. Dimension values are the concern of table parity.
- Formatting, titles and layout. Parity is about numbers.
- Measures a visual reaches only through conditional formatting or a tooltip page are covered only if some visual binds them.

## Privacy

The query files hold page, visual, measure and column names and filter values that are category labels, never data rows. Parity reports hold aggregated figures; group keys appear only for listed differences (at most `--max-listed` per page, default 20). `--redact-keys` hashes them. Review a report with differences before committing it (CLAUDE.md, ADR 0001).
