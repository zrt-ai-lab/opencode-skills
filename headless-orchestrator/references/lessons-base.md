# Base Lessons (1-19)

## Index

- 1-6: unit of work, persistence, sessions, diagnostics, and RAM
- 7-14: filenames, shell, concurrency, stalls, and executable validation
- 15-19: scope, sources, measurement, contamination, and paths

## 1. One call = one deliverable

The most important rule. In headless mode, opencode **exhausts its turn at
~15-25 steps** and terminates. If you ask for twelve files, it delivers one or
two and exits.

Chunk into small units: one file, one section, one module per invocation. Then
iterate with a script (see `references/orchestrator-pattern.md`).

## 2. Write to disk as it goes

The most expensive failure: investigates forty steps, dies, and leaves nothing.
Always instruct it:

> Write the file as soon as you have the first section, even incomplete, and
> keep adding. A half-written file on disk is worth more than a perfect one
> that was never saved.

## 3. Capture the session ID and save it

It doesn't come via stdout: it appears in logs with `--print-logs`.

```bash
grep -oE 'created id=ses_[A-Za-z0-9]+' output.log | head -1
```

Record it in a project log. With `-s <ses_id>` the full session resumes: if
work gets cut, the research already done is not lost -- just tell it "you
already researched, now write".

## 4. Compaction doesn't exist in headless

`opencode run -s <id> --command compact` returns `UnknownError`. `/compact`
only works in the TUI. If a session gets heavy, **open a new one**: context
that matters must be on disk (`AGENTS.md`, prior deliverables), not in session
memory.

## 5. Diagnose with data, not hunches

opencode stores everything in SQLite. Before blaming context or quota, look at
the numbers:

```bash
DB=~/.local/share/opencode/opencode.db
sqlite3 "$DB" "SELECT json_extract(data,'\$.tokens.input'),
  json_extract(data,'\$.cost'), json_extract(data,'\$.finish')
  FROM message WHERE session_id='<ses_id>'
  AND json_extract(data,'\$.role')='assistant' ORDER BY time_created DESC LIMIT 5;"
```

`finish=unknown` with 0 tokens is a transient provider failure: retry. Don't
confuse it with context overflow -- check `tokens.input` against the model's
real limit.

## 6. Parallel yes, but the ceiling is your machine

Multiple modules/groups at once works well. Four precautions:

- **Stagger** launches by a few seconds: avoids cache collisions.
- **Never two orchestrators on the same queue** without partitioning or
  reserving: they'll do the same work (lesson 9).
- **Each agent writes to its own folder.** A shared file (a common log) gets
  corrupted by simultaneous writes: give each one its own progress file.
- **Measure the ceiling, don't assume it.** The limit is not the provider: it's
  local RAM. Each agent is a Node process consuming memory; when exhausted the
  system starts paging and throughput collapses.

Real measurement on a 10-core laptop:

| Agents | Load | Free RAM | Throughput |
|---|---|---|---|
| 3 | low | plenty | 0.6 docs/min |
| ~12 | 1.4x CPUs | ~2 GB | **2.0 docs/min** -- optimal |
| ~18 | 2.5x CPUs | **0 GB** | 1.3 docs/min -- degraded |

Past the optimum, you produce *less* with more processes. Monitor two signals
before scaling up:

```bash
uptime | sed 's/.*averages*: //' | awk -v c=$(sysctl -n hw.ncpu) \
  '{printf "load %s (%.1fx CPUs)\n", $1, $1/c}'
vm_stat | awk '/Pages free/{f=$3} /Pages inactive/{i=$3} \
  END{printf "Available RAM: %.2f GB\n", (f+i)*4096/1073741824}'
```

Rule of thumb: **load near 1x CPU count and at least 1-2 GB free RAM.** If RAM
approaches zero, reduce agents immediately -- it's not just slower, you can
make the machine unusable.

## 7. Don't trust the filename

opencode sometimes names the deliverable its own way even if you give the exact
path. To verify completion, check if a new file appeared, and leave your own
marker (`.done`) to enable resumption.

**But don't check by counting files.** With multiple agents writing to the same
folder, the file *another* agent creates raises the counter and this one passes
without having written anything. Happened: five deliverables were marked done
without existing, invisible until a later audit.

Compare against **this** call's log, which belongs to this call and no other:

```bash
if [ -n "$(find "$DEST" -name '*.md' -newer "$LOGS/$s.out" 2>/dev/null)" ]; then
  touch "$LOGS/$s.done"
fi
```

## 8. The orchestrator must survive the shell that launched it

The most baffling failure, because it leaves no error trace. If you launch the
orchestrator with `nohup ... &` from a tool call, **the script dies when that
call ends**, but the `opencode` instances it already started stay alive. The
result is deceiving: some files are generated -- those from in-flight calls --
and the queue stops silently.

Two rules:

- Launch the orchestrator **in a way that survives the call**. Which works
  depends on the environment, and must be **measured, not assumed** (see box).
- Use **a single master process** that traverses everything with limited
  parallelism (three or four at a time), instead of eight loose scripts.

> **Correction measured 2026-08-04.** This lesson used to say "use
> `run_in_background` from the harness, never `nohup ... &`". Testing showed
> the opposite on Claude Code on macOS:
>
> | Method | What happened |
> |---|---|
> | `run_in_background: true` | harness **killed it after 55 min**, twice |
> | `nohup setsid ...` | died instantly: **`setsid` doesn't exist on macOS** |
> | `nohup ... & disown` | **survived** between calls and kept working |
>
> The test costs one minute and removes all doubt:
>
> ```bash
> nohup bash -c 'for i in $(seq 1 40); do echo "alive $i" >> /tmp/p.log; sleep 5; done' \
>   >/dev/null 2>&1 </dev/null & disown
> # in the NEXT call, check if the counter grew
> wc -l < /tmp/p.log
> ```

```bash
# master: wait for a free slot before launching the next group
for g in $GROUPS; do
  while [ "$(jobs -pr | wc -l | tr -d ' ')" -ge "$PARALLEL" ]; do sleep 10; done
  bash tools/orchestrate.sh "$g" &
  sleep 5
done
wait
```

## 9. Two orchestrators on the same queue do the same work

The most expensive failure that gives no error. If you launch two orchestrators
on the same work queue, **both traverse the list in the same order and pick the
same item**. Two agents write the same file and the second to finish overwrites
the first. No error, no warning: you just pay twice for one deliverable.

**The `.done` marker is not enough.** It's written *after* finishing, so two
orchestrators starting simultaneously both see "pending" and both begin.

Real measurement, a job of 581 documents with four masters alive by mistake:

| | |
|---|---|
| Documents worked twice | **88** |
| Wasted cost | **$1.63** |
| Of total job cost | **13.1%** |

The worst started **12 seconds** apart.

**Two defenses, and both should be used:**

**a) Partition the queue.** Each orchestrator traverses a different range. The
simplest: one goes forward, another backward:

```bash
# normal orchestrator
i=0
while [ "$i" -lt "$total" ]; do doc="${DOCS[$i]}"; i=$((i+1)); ...

# reverse orchestrator: same list, opposite direction
i=$((total-1))
while [ "$i" -ge 0 ]; do doc="${DOCS[$i]}"; i=$((i-1)); ...
```

**b) Atomic reservation before starting.** `mkdir` fails if the directory
already exists, and that check is atomic -- unlike `[ -f ... ]`, which has a
window between checking and creating:

```bash
if ! mkdir "$LOGS/$s.lock" 2>/dev/null; then
  echo "-> taken by another: $s"; continue
fi
...
rmdir "$LOGS/$s.lock" 2>/dev/null   # release ALWAYS, even on failure
```

**Always release the reservation.** If you only release on success, a failure
leaves the item locked forever and no orchestrator retries it.

## 10. An agent can stay alive for hours producing nothing

`ps` says it's working. The queue says it's not progressing. Both are right:
opencode is waiting for the provider, or stuck in silent retries, and the
process doesn't die.

Measured in a real job: five agents were alive for **7h 18min** and the last
deliverable was from **almost five hours ago**. No error in any log. Killed and
relaunched; the job finished in two hours.

**Monitor deliverables, not processes.** A monitor that only checks `pgrep`
greenlights a multi-hour stall:

```bash
prev=0; stalled=0
while true; do
  sleep 240
  n=$(ls "$LOGS"/*.done 2>/dev/null | wc -l | tr -d ' ')
  [ "$n" -eq "$prev" ] && stalled=$((stalled+1)) || stalled=0
  [ "$stalled" -ge 6 ] && { echo "STALLED"; pkill -f "opencode run"; break; }
  prev=$n
done
```

Kill and relaunch is cheap: `.done` markers skip what's done. Leaving it hung
is not.

## 11. Check the first deliverable before scaling

The temptation when it works is to increase parallelism. If the agent is doing
harm, all you achieve is multiplying it.

Takes two minutes: open the diff of the first completed file and **verify one
concrete claim against the source**. With that, scaling from 4 to 16 agents
becomes a decision, not a gamble.

If the diff is wrong, you've lost one file. If you don't check, you lose 190.

## 12. Give a verification tool, not just instructions

A cheap worker with a source it can query outperforms an expensive one guessing.
The difference is not the model: it's whether it can check what it claims.

In practice: instead of "verify the data is correct", give it the reference
data on disk and the exact command to query it.

```
Search with:
  grep -A8 '^### Item N\.' reference/<file>.md
Compare with what the document says. If it matches, remove the warning.
If it doesn't match, DO NOT remove: note what it actually says.
Everything you write in quotes must be there literally.
```

Sign it's working well: the agent starts correcting *you*. One detected that
the task list I gave it referenced items from the wrong source file, said so,
and verified against the correct one.

## 13. macOS bash is 3.2 and is missing things

`mapfile` (or `readarray`) **doesn't exist**. The worst part is how it fails:
the array stays empty, the loop never enters, and the error appears at the end
as `unbound variable`, far from the cause.

```bash
# doesn't work on macOS
mapfile -t FILES < <(grep -oE '...' list.md)

# portable
FILES=()
while IFS= read -r line; do FILES+=("$line"); done < <(grep -oE '...' list.md)
```

Same family: `timeout` also missing (it's in coreutils), and **zsh doesn't
word-split unquoted variables** like bash -- `for x in $list` iterates one
single element with everything inside. If the orchestrator acts weird on mac,
suspect the shell before the agent.

## 14. Give it a test it can apply itself

Better than a source it can query: a **checkable criterion** of whether it got
it right. When the agent can verify itself before delivering, it self-corrects,
and you can reject bad output by machine without reading it.

Real case: had to produce output that must be consistent with existing data.
The key insight: **the existing fragment is the beginning of the correct
output**. If the database has "Users can configure their pref", the correct
text starts the same way.

```python
def splice_match(old, new):
    o, n = normalize(old), normalize(new)
    if len(o) < 25: return 1.0  # nothing to compare
    return difflib.SequenceMatcher(None, o[:260], n[:260]).ratio()
# require >= 0.72 to accept
```

A plausible but wrong output **doesn't match and is rejected automatically**.
Of 63 deliveries, the filter set aside 31 without me reading any.

**How to find the test:** what relationship must the deliverable have with
something you already have? If the work is completing, it must splice. If it's
translating, numbers and proper nouns must be preserved. If it's summarizing,
it can't contain anything not in the original. There almost always is one.

## 15. Frame the broad question, not just the narrow one

An agent answered precisely what I asked -- "is the identifier correct?" -- and
missed the real error, which was in the **category prefix**: the document
referenced `DB table users.id` when it should have been `auth.users.id`. The
identifier was correct in both tables.

The narrow question produced a correct and useless answer. Always close with
the open question:

> Is there anything else in this reference that doesn't match?

## 16. Before chunking, ask if there's a bulk source

Chunking into batches and distributing among agents is the default pattern, and
sometimes it's exactly the wrong pattern.

Measured case: had to complete 1,046 items that were truncated. Chunked into
371 batches of three and put five agents to fetch them one by one. Going at
**75 items per hour**.

Then tried: download the **complete official source** and extract all truncated
items in one pass. **208 items in two minutes**, with better provenance.

The rule: **if deliverables share a common source, find it before distributing**.
One agent per item makes sense when each item lives in a different place; not
when all thousand are in the same file.

## 17. Measure the real defect rate before launching the second round

The detector said **768 items truncated**. Was going to chunk them and launch
another batch of agents. Checked six at random: **one** was actually truncated.
The other five terminated perfectly; the detector flagged them because the last
line wasn't data -- it was metadata or **a note I had written myself**.

After separating data from metadata before measuring: **212 actually truncated**.
Was about to pay three rounds of agents to fix 556 things that weren't broken.

The rule: **a heuristic detector's count is a hypothesis, not a fact.** Before
converting it into agent work, sample randomly and inspect. If false positive
rate exceeds 20%, fix the detector first -- it's much cheaper than fixing the
dataset.

## 18. The agent's commentary ends up inside the deliverable

Agents think aloud, and that reasoning sticks to the product. In this session,
**38 cases** appeared of text like this inside the output:

> ...the function returns null. **Note: the API docs don't mention this edge case...**

This would have shipped as part of the deliverable.

Two measures, both needed:

- **In the prompt**, an explicit place for comments (`**Source:**`,
  `**Verified with:**`) and the prohibition of mixing them with the product.
- **A filter that doesn't depend on format.** Obedient agents mark their notes
  in italics; others don't. What IS constant is the **vocabulary**: the
  deliverable domain doesn't say "the database", "the splice", "the API
  returned", "verified against". Recognizing commentary by what it says catches
  agents that didn't follow format too.

Applies to any domain: in code it'd be `// TODO: check if this compiles`, in a
report "couldn't find the 2023 figure, used 2022".

## 19. Parameterize paths before there's a second round

The orchestrator had the batch list, output folder, and marker folder
hardcoded. Works perfectly -- until there's a round 2 on what round 1 didn't
get: the `.done` files from the first make the second skip all batches and
finish in zero seconds, reporting success.

```bash
BATCHES="${BATCHES:-work/batches.json}"
DEST="${DEST:-work/output}"
LOGS="${LOGS:-work/logs}"
export BATCHES DEST LOGS  # heredoc python is ANOTHER process: without export it doesn't see them
```

That `export` is half the trick and always forgotten: the shell variable exists
for the script but not for the `python3 - <<'PY'` it launches inside.
