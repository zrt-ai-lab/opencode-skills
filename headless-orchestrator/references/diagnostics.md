# Diagnostics: What Actually Happened

opencode stores everything in SQLite. Before guessing the cause of a failure,
look at it.

```bash
DB=~/.local/share/opencode/opencode.db
```

**Windows path:**
```powershell
$DB = "$env:LOCALAPPDATA\opencode\opencode.db"
```

## Recent sessions and what model they used

```bash
sqlite3 -header -column "$DB" "
SELECT substr(id,1,22) AS id, model, substr(title,1,30) AS title,
       datetime(time_updated/1000,'unixepoch','localtime') AS updated
FROM session ORDER BY time_updated DESC LIMIT 10;"
```

The `model` field is JSON: includes `providerID`, model `id`, and `variant`.
Useful to confirm the model and variant you think you're using.

## Tokens, cost, and how each message finished

```bash
sqlite3 "$DB" "
SELECT json_extract(data,'\$.tokens.input')  AS input_tok,
       json_extract(data,'\$.tokens.output') AS output_tok,
       json_extract(data,'\$.cost')          AS cost,
       json_extract(data,'\$.finish')        AS finish
FROM message WHERE session_id='<ses_id>'
  AND json_extract(data,'\$.role')='assistant'
ORDER BY time_created DESC LIMIT 10;"
```

**How to read it:**

- `finish=unknown` with **0 tokens** -> transient provider failure. Retry.
- `input_tok` well below model limit -> **not** context overflow, no matter how
  it looks. Find another cause.
- `input_tok` near the limit -> that IS overflow: open a new session.
- Cumulative cost of a session:

```bash
sqlite3 "$DB" "SELECT COUNT(*), ROUND(SUM(json_extract(data,'\$.cost')),4)
FROM message WHERE session_id='<ses_id>';"
```

## What it responded last

```bash
sqlite3 "$DB" "
SELECT substr(json_extract(data,'\$.text'),1,1200)
FROM part WHERE session_id='<ses_id>'
  AND json_extract(data,'\$.type')='text'
ORDER BY time_created DESC LIMIT 1;"
```

Useful when it finishes without a deliverable: sometimes it explains in text
that it stopped halfway, or that it understood something else.

## How many steps it took and what tools it used

```bash
grep -c "message=loop" output.log                    # loop steps
grep -oE '"?(bash|read|write|edit|glob|grep)"? ' output.log | sort | uniq -c
```

Few steps (less than 5) and no `write` -> never got to produce anything: the
task was too large or the instruction ambiguous.

## False positives when searching for errors

`grep -i error` on the log of a content task returns noise: the word appears
inside the text the agent is writing. Search for patterns only the system
produces:

```bash
grep -oE 'level=ERROR.{0,90}|finish=unknown|AI_APICallError|429 |rate.?limit|quota' output.log
```

## Verify work stayed within bounds

```bash
grep -oE 'write[^"]{0,20}"(/[^"]+)"' output.log | grep -v "<allowed-folder>"
```

No results = the agent didn't write outside its folder.

## List and export sessions

```bash
opencode session list
opencode export <ses_id> > session.json     # complete history
opencode --dir <project> -s <ses_id>        # open in TUI to inspect
```

## Detect duplicate work (lesson 9)

```bash
sqlite3 "$DB" "
SELECT title, COUNT(*) AS times, ROUND(SUM(cost),4) AS usd
FROM session WHERE title LIKE '<prefix>%'
GROUP BY title HAVING COUNT(*) > 1 ORDER BY times DESC;"
```

Distinguish by time gap between sessions with the same title: **few minutes =
collision** (waste); **hours = retry after failure** (legitimate work).

## Windows-specific diagnostics (untested)

```powershell
# Check if agents are alive
Get-Process | Where-Object { $_.CommandLine -match "opencode run" } |
    Select-Object Id, CPU, WorkingSet64, CommandLine

# RAM per agent
Get-Process | Where-Object { $_.CommandLine -match "opencode" } |
    ForEach-Object { "{0} MB - {1}" -f ([math]::Round($_.WorkingSet64/1MB,0)), $_.Id }

# Total system RAM available
$os = Get-CimInstance Win32_OperatingSystem
"{0:N2} GB free of {1:N2} GB" -f ($os.FreePhysicalMemory/1MB), ($os.TotalVisibleMemorySize/1MB)
```
