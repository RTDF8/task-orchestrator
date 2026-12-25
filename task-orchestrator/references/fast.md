# Before a Codex turn

The ordinary chat keeps its selected model and has already consumed its first context. Use this optional local entry point for a standalone text request you would otherwise paste into a new chat. It does not intercept the desktop app. Prefer regular Codex for tools, repository changes, external research, multi-turn work or sensitive decisions.

Run from a directory of trusted UTF-8 inputs. Substitute the absolute installed path for `scripts/fast.py`. Use Python 3.11+ and on Windows prefer `py -3`. No account or network is needed for offline work. The default JSON response contains `answer` and `receipt`. A miss returns `needs_model` without starting Codex.

```sh
python -I -B scripts/fast.py 'Count distinct values in column "component".' --file issues.csv
python -I -B scripts/fast.py 'Return the value at JSON pointer "/build/tag" as JSON.' --file config.json
python -I -B scripts/fast.py 'Return 1-based line numbers containing literal "timeout" as a JSON array.' --file app.log
```

You can also pipe a UTF-8 JSON object with `prompt` and `files` (a list of relative paths) into the same command without positional arguments. Use `--root` for an explicit source directory. At most 16 ordinary nonempty files, 256 KiB combined. Never submit credentials. Review explicit input paths and the data before live use. No remote or automatic file discovery.

## Local operations

The entire request must match an exact, case-insensitive command. The field name or literal between straight double quotes, backticks or guillemets is case sensitive. Additional filters and ambiguous input abstain. Comma CSV requires a rectangular table with distinct headers. Count values by literal string, preserving case. Empty or padded cells in the selected column abstain. Amounts use decimal arithmetic with up to 32 integer and 12 fractional digits.

| Request template | Output |
|---|---|
| `Count the data rows in the CSV.` | Count excluding header |
| `Count distinct values in column "id".` | Integer |
| `Sum column "net".` or `Посчитай сумму в столбце «net».` | Exact decimal |
| `Find the minimum in column "days".` or `Find the maximum in column "days".` | Decimal |
| `Return counts by column "team" as a JSON object.` | String keys and counts |
| `Верни значение по JSON Pointer «/app/version» в формате JSON.` | RFC 6901 path through objects or arrays |
| `Return lines containing literal "ERROR" as a JSON array.` | Matching lines, without line endings |
| `Return unique lines in first-seen order as a JSON array.` | Unique lines in input order |

## Live use

Add `--execute` only if sending the prompt and all selected files through the signed-in Codex CLI subscription is authorized. The gateway requires a ChatGPT login. It uses a fresh ephemeral read-only thread per attempt, no model tools, no delegation, no alternate API provider. Subscription turns can use quota or credits. Choose `--leader` and `--effort` explicitly to override the default GPT-6.3 Astra High. Unknown model, missing rate, observed exhausted quota or unsupported effort stops model work. Missing windows are labeled unavailable. `--refresh` requests current standard rates before live work. Otherwise the receipt labels the dated bundled card.

Without checks a local miss goes to the primary model and is marked `ungraded`. Homogeneous JSON records may share a column header or use typed tab-separated rows after a round-trip check. This preserves logical fields and order. Repetitive timestamped logs can use a phrase dictionary and explicit original line numbers. The program decodes the log and requires a character-for-character match before sending the shorter representation. A model can still misread a dictionary or a table. For layout-sensitive work or a primary-model control use `--direct`. `--max-tokens` and `--max-credits` are admission limits using a conservative planning reserve and actual completed work. A running turn may exceed them. An overrun is marked and prevents further attempts. A missing meter or unexpected tool aborts the run. Always inspect the receipt, including failures.

## Checked routes

Pass a trusted local `--check acceptance.json` separately. Its tests are never sent. The prompt must state the required answer format. Do not use partial checks as a quality guarantee. Examples follow.

```json
{"type":"expression","variables":["n"],"tests":[[[-4],0],[[0],0],[[7],7]]}
```

Ask for a single integer Python expression such as the nonnegative part of `n`. A bounded interpreter supports names, integer literals, comparisons, conditionals, signs, addition, subtraction, multiplication, floor division and remainder. No execution of returned Python, imports, calls or attributes. Supply 3–256 distinct vectors including boundaries. The contract only establishes tested cases.

```json
{"type":"evidence","fields":{"plan":["free","team"]}}
```

Ask for a JSON object such as `{"plan":{"value":"team","file":"facts.txt","line":2}}`. All fields must be present. Each allowed value must occur literally on the cited 1-based line. This checks provenance and allowed values. It cannot resolve conflicting sources or judge semantics. Use only if this is sufficient.

With a contract, choose the lowest priced qualified available model using effort floors, observed history when enabled, and quota mode. If no suitable discount exists or quota is critical, go direct. A failed contract can escalate once to the primary model if budget permits. All usage is charged including rejected output. A second failure returns no answer. Optional `--reuse-from previous.json` takes an explicitly trusted prior response, requires the same version, request, sources and tests, then checks the answer again. No persistent answer cache by default. Local statistics, if enabled, only receive aggregate data for checked live turns. Store any redirected output privately.
