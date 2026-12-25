# Local tools

Run these commands using the installed skill directory. The installer uses `CODEX_HOME` when set and defaults to `~/.codex`. In PowerShell, set the paths for your installation.

~~~powershell
$profileRoot = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$skillRoot = Join-Path $profileRoot 'skills/task-orchestrator'
$python = Join-Path $profileRoot 'skill-runtimes/task-orchestrator/venv/Scripts/python.exe'
~~~

On macOS and Linux, use the same profile directory and the interpreter at `skill-runtimes/task-orchestrator/venv/bin/python`. In a POSIX shell, omit the leading `&` and invoke the interpreter as `"$python"`. For a custom installation, locate the skill directory using the actual path to `SKILL.md`.

The core commands run on Python 3.11 or later without the virtual environment. Reading Office documents, PDF files, and Excel workbooks requires the packages in `scripts/requirements.txt`. Compressed logs require either `zstandard` or Python's built-in `compression.zstd`. Use a suitable alternative if a component is unavailable. Install dependencies during normal work only when requested.

## Choose a subagent

~~~powershell
& $python -I -B "$skillRoot/scripts/route.py"
& $python -I -B "$skillRoot/scripts/route.py" --leader gpt-6.3-astra --eligible gpt-6.2-sol gpt-6-luna --work 80000 50000 3000 --fixed 12000 9000 1200 --leader-extra 2500 0 250 --worker-extra 1500 0 300 --miss 0.1 --retry 0.15
~~~

The first command displays rates. The second uses illustrative counts. Set `--leader` to the actual model in the main chat and list only models that meet the quality and access requirements under `--eligible`. Each token triple gives total input, the cached portion of that input, and output including reasoning. Count reasoning tokens once.

- `--work` is the part of the task that can be delegated. `--fixed` is the work that stays in the main chat in either scenario.
- `--worker-work` overrides the subagent's token estimate. It defaults to the counts in `--work`.
- `--leader-extra` and `--worker-extra` account for handoff, verification, and reporting on each side. Include only costs not already counted.
- `--miss` is the fraction of previously cached input for the delegated work that is billed as uncached. `--retry` is the probability of one additional subagent pass at the same estimated cost. Both accept values from 0 to 1. When estimates are uncertain, compare scenarios and state your assumptions. If you expect no benefit, work directly unless the user has set a different objective.
- Check model and reasoning effort availability in the active catalog. Reasoning effort can change token usage. Estimate it from the task and compare complete solutions that meet the same quality bar. The calculator estimates Codex Standard credits. Check speed, surcharges, and account-specific terms separately.

## Audit usage on request

~~~powershell
& $python -I -B "$skillRoot/scripts/compare.py" --thread $threadId --models gpt-6.2-sol gpt-6.3-astra
& $python -I -B "$skillRoot/scripts/compare.py" --input 100000 --cached 95000 --output 1000 --replay 5000
~~~

Set `$threadId` to the UUID of the local chat the user selected. Read chat logs only for a requested audit. The script uses the local `state_5.sqlite` database and `.jsonl` or `.jsonl.zst` logs. The audit includes descendant threads by default. Use `--main-only` to audit just the selected thread. The report first groups observed usage by model and reasoning effort and estimates its cost at the selected rates. It then prices the same total usage for one model at a time. In the manual example, `--input` includes the `--cached` portion, and `--output` includes reasoning. Use `--replay` to see how the estimate changes when a specified number of cached tokens are billed as uncached.

Both calculators query only the public OpenAI rate table and send no task content. Rates are cached for the current UTC date under `LOCALAPPDATA/codex-task-orchestrator` or, when `LOCALAPPDATA` is unset, under `~/.cache/codex-task-orchestrator`. Use `--refresh` to fetch rates again or `--offline` to use the bundled dated snapshot without a network request. Use the rates from the date of the work when estimating historical charges. API pricing and subscription limits follow their own terms. Describe calculated figures as estimates unless you can verify the actual savings or charges. [Codex pricing](https://learn.chatgpt.com/docs/pricing) · [API pricing](https://developers.openai.com/api/docs/pricing)

## Read documents, large text files, and logs

~~~powershell
& $python -I -B "$skillRoot/scripts/context.py" "requirements.docx" --find "sign-up criteria" --limit 4 --chars 2400
& $python -I -B "$skillRoot/scripts/context.py" "export.log" --find "timeout" --limit 5
~~~

MarkItDown extracts text locally from PDF, DOCX, PPTX, XLS, and XLSX. The script reads supported plain-text and source files directly. The `--find` search matches word prefixes and requires all search terms to appear in the same excerpt window. Line numbers refer to the extracted text. Windows overlap, so the count of matching windows can include several hits for the same event. Use `--limit` to cap the number of excerpts and `--chars` to cap their combined length. Set `--encoding` if the text file uses a different encoding from the UTF-8 default. The SQLite FTS5 index exists only in process memory. Omit `--find` to preview the beginning of the file. If you need to run several checks on a supported converted document and have permission to create a file, use `--save-md "new.md"` to save the complete extracted text to a new local Markdown file. Use streaming filters for large logs. Check the original for scans and complex layouts.

## Calculate full totals

~~~powershell
& $python -I -B "$skillRoot/scripts/aggregate.py" "report.csv" --by month currency --sum budget actual
& $python -I -B "$skillRoot/scripts/aggregate.py" "report.xlsx" --sheet "Actuals" --by "Month" --sum "Amount"
& $python -I -B "$skillRoot/scripts/aggregate.py" "test-runs.csv" --by build --sum passed failed --once planned_tests
~~~

Use `--once` with `--by` to count a numeric field once per group. The script stops if the values within a group differ. Confirm the level of detail of the measure before using `--once`. For disjoint test suites in a single run per build, sum passed and failed tests across suites. If every suite repeats the planned count for that build, count it only once. Keep currencies and units separate when reporting totals.

The script accepts CSV, TSV, and XLSX. For CSV files that use locale-specific delimiters, decimal marks, or character encodings, set the matching options. For example, use `--delimiter ";" --decimal "," --encoding cp1251` for a Windows-1251 file with semicolon separators and decimal commas. The default encoding is UTF-8. Put headers on the first row. Use `--sheet` to select a worksheet when the workbook has more than one. The script includes hidden and filtered-out rows, sums decimal values, and reconciles group sums with the overall total. By default, it displays the first 20 groups. Use `--limit` to display a different number, up to 100. Check `partial_groups` to see whether more groups exist. Confirm the data's level of detail and check that each measure can be summed across the selected rows. A formula, error, or missing value in a selected numeric field stops the calculation. Use dedicated spreadsheet tools for complex workbooks.
