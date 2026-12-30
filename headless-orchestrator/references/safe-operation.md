# Safe Operation

Read when estimating cost/time, monitoring a batch, limiting spend, or
isolating writes.

## Estimate before committing

When asked "how much will it cost and how long?", don't guess: measure a sample
and extrapolate.

```bash
# cost per deliverable, measured from what's already done
sqlite3 ~/.local/share/opencode/opencode.db "
SELECT COUNT(DISTINCT s.id) AS deliverables,
       ROUND(SUM(json_extract(m.data,'\$.cost')),4) AS usd,
       ROUND(SUM(json_extract(m.data,'\$.cost'))/COUNT(DISTINCT s.id),4) AS per_unit
FROM session s JOIN message m ON m.session_id=s.id
WHERE s.title LIKE '<prefix>%';"
```

With that: `pending x cost_per_unit` gives the budget, and
`pending / measured_rate` the time. Always give a range, not a single number:
rate varies with unit complexity.

Real orders of magnitude from a documentation project with a cheap flash model:
**~$0.018 per deliverable** of ~600 lines with verifications against an
external source, at **2-3 deliverables per minute** with ten agents. That is,
a 120,000-line corpus for about **$5**. Useful for calibrating expectations:
delegation is almost always cheaper than people assume.

## Monitor spend

The cheap worker is only cheap if you verify it. opencode records the cost of
each message; sum by session and log it:

```bash
sqlite3 ~/.local/share/opencode/opencode.db "
SELECT ROUND(SUM(json_extract(data,'\$.cost')),4) AS usd,
       SUM(json_extract(data,'\$.tokens.input'))  AS input_tokens,
       SUM(json_extract(data,'\$.tokens.output')) AS output_tokens
FROM message WHERE session_id='<ses_id>';"
```

Two uses: justify delegation with numbers, and detect an agent in a loop (cost
spikes without deliverables appearing).

## Isolate the work

Ensure the agent can't break anything important:

- **Scoped folder** with `--dir`, and in `AGENTS.md` an explicit list of what
  is read-only.
- **Git**: if the work modifies existing code, give it its own worktree
  (`git worktree add ../agent-work agent-branch`) and review the diff before
  merging. If the work only **adds** new files, frequent commits suffice: the
  diff tells you what it touched.
- Commit after each batch: you can always roll back to the last known-good state.

## Windows notes (untested)

On Windows, the SQLite database path differs:

```powershell
$DB = "$env:LOCALAPPDATA\opencode\opencode.db"
sqlite3 $DB "SELECT ..."
```

If `sqlite3` is not in PATH, install via `winget install sqlite.sqlite` or use
the portable binary from sqlite.org.
