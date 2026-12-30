---
name: headless-orchestrator
description: |
  Direct headless AI agents (opencode, Command Code, Antigravity CLI) from a
  supervisor agent (Claude Code / Opus) to execute long-running batch jobs,
  independent audits, and mass generation while the principal decides, reviews,
  and course-corrects. Use when the user says "orchestrate agents", "run agents
  overnight", "batch generate", "use cheap models as workers", "delegate to
  opencode", or when there is too much material to produce with an expensive
  model alone. Covers preflight checks, one-deliverable-per-call discipline,
  resumable sessions, parallelism, validators with positive controls, stall
  detection, retries, provider fallback, and protection against accidental
  personal API billing.
metadata:
  author: ANGELBERRIOS23
  upstream: https://github.com/ANGELBERRIOS23/headless-orchestrator
  language: en-US
license: MIT
allowed-tools:
  - Bash
  - Read
  - Write
  - Edit
  - Glob
  - Grep
---

# Headless Agent Orchestration

**Pattern: you decide and review; the harnesses execute.** The principal agent
(expensive, smart -- e.g. Opus 5, Fable 5) plans, chunks work, judges quality,
and course-corrects. The worker agents (cheap -- e.g. DeepSeek V4 Flash,
Gemini Flash, Codex) do the heavy lifting headlessly via subscription. The user
talks only to the principal.

Use when there is too much material to produce (tens or hundreds of files,
repetitive research, mass generation) and doing it all with the expensive model
is not cost-justified.

## Six mandatory gates before launching workers

Do not launch workers until all six gates are checked:

1. **Scope:** one call produces ONE deliverable, with exact path and completion
   criteria.
2. **Source:** the prompt specifies what source material governs and provides it
   or a tool to retrieve it. A filename alone does NOT prove content.
3. **Validator:** an executable check on the result exists. If the validator
   reports zero defects, it must first be tested with a planted defect it should
   detect (positive control).
4. **Subscription:** the chosen model belongs to the authenticated plan (NOT a
   personal API key). In opencode, `opencode-go/deepseek-v4-flash` is
   subscription; `deepseek/deepseek-v4-flash` may bill a personal API.
5. **Capacity:** available RAM was measured and parallelism calculated from real
   per-process consumption; never copy a number from another machine.
6. **Persistence:** the worker writes early, uses `.done` markers only after
   verification, and can resume without repeating finished work.

For dataset audits, mappings, or semantic rules, also apply lessons 20-28
before distributing work.

## Preflight checklist

```bash
opencode --version                 # installed?
opencode auth list                 # which providers are authenticated?
opencode models | head -40         # which models are available?
commandcode status                 # subscription authenticated?
commandcode --list-models          # models available?
vm_stat                            # real memory before parallelizing
```

Log the version, exact model, and preflight result. Choose a cheap and capable
model for the worker. Check whether the provider supports `--variant` or
`--effort`; do not assume a flag valid for one harness works for another.

## Basic invocation

```bash
opencode run --dir <project> -m <provider/model> --variant max --auto \
  --print-logs --log-level INFO --title "<label>" "<instruction>" \
  > output.out 2> output.log < /dev/null
```

| Flag | Purpose |
|---|---|
| `--dir` | Working directory. Limits what the agent can touch |
| `-m` | `provider/model` |
| `--variant` | Reasoning level (`max`, `high`...) if provider supports it |
| `--auto` | Auto-approve permissions: **mandatory in headless**, otherwise blocks |
| `--print-logs` | Sends logs to stderr -- session ID is captured from there |
| `-s <ses_id>` | Resume a session keeping its memory |
| `--title` | Label the session for later identification |

Always redirect `< /dev/null` and launch with `nohup ... & disown` so it
survives if the parent process ends.

## Method and references

Load only the block that applies. Read
[base lessons 1-19](references/lessons-base.md) when designing a new batch,
resuming work, or diagnosing failures. Read
[audit lessons 20-28](references/lessons-audit.md) when reviewing datasets,
catalogs, mappings, validators, or coverage.

By task, also load:

- [Safe operation](references/safe-operation.md): when estimating cost/time,
  monitoring a batch, limiting spend, or isolating writes.
- [Harness selection](references/harnesses.md): when using Command Code,
  combining providers, calculating quotas, or creating a custom API harness.
- [Resumable pattern](references/orchestrator-pattern.md): when you need a
  batch script with locks and markers.
- [Diagnostics](references/diagnostics.md): when a session ends without a
  deliverable, seems to overflow context, or you need to measure cost/tokens.

## How to write instructions

An `AGENTS.md` at the project root loads automatically in each invocation: put
permanent rules there (safety limits, available tools, quality criteria). The
prompt for each call carries only the concrete task.

An instruction that works well has: **what exact file** to produce, **the
structure** it must follow, **hard rules** (what is forbidden), **where to
find** the material, and **when to stop**.

Give tools, not just instructions. If the work requires verifying data against
a source, write a script (`tools/verify.py`) and document how to use it: a
cheap agent with a good tool outperforms an expensive one guessing.

## Supervision

Don't poll in a loop. Launch in background and monitor **three things**,
because each fails differently:

| What | Signal something is wrong |
|---|---|
| New deliverables | counter not increasing (stall, lesson 10) |
| Living agents | all dead and queue not done |
| Living master | dead master means agents in flight finish alone, no relay |

```bash
prev=0; stalled=0
while true; do
  sleep 240
  n=$(ls "$LOGS"/*.done 2>/dev/null | wc -l | tr -d ' ')
  a=$(ps -eo command= | grep -c "[o]pencode run")
  m=$(ps -eo command= | grep -c "[o]rchestrate")
  echo "[$(date +%H:%M)] $n/$TOTAL done - $a agents - master=$m"

  [ "$n" -ge "$TOTAL" ] && { echo "COMPLETE"; break; }
  [ "$a" -eq 0 ] && [ "$m" -eq 0 ] && { echo "ALL DEAD -- relaunch"; break; }
  [ "$n" -eq "$prev" ] && stalled=$((stalled+1)) || stalled=0
  [ "$stalled" -ge 6 ] && { echo "STALLED 24 min"; break; }
  prev=$n
done
```

Three details that cost hours if missed:

- **`grep -c "[o]pencode run"`, not `pgrep -f`.** The bracket prevents the
  pattern from matching itself; `pgrep -f` may return zero even when `ps` shows
  the processes.
- **Count `.done` files, not destination files.** With multiple agents writing
  to the same folder, another agent's file makes you think this one finished.
- **Never close the monitor just because there are no agents**: it could be the
  gap between two launches. Also require that the master is dead.

Check work **while it runs**, not just at the end: if quality is degrading
mid-batch, you've caught it while you can still stop them.

## When it makes mistakes, let it fix them

Don't manually fix what the worker can fix: it's cheaper and scales better.
Send it an audit task with concrete instructions -- what to review, with what
tool, and **to fix, not just report**.

What IS your job: review samples, detect the error pattern, and fix the
**instruction** or **tool** that caused it.

## Design for crashes

A multi-hour job WILL be interrupted: the harness kills the process tree, the
provider fails, someone closes the terminal. The question is not if, but how
much it costs when it happens. Three measures make it nearly free:

1. **Completion markers** (`.done` per unit): on relaunch, the orchestrator
   skips what's done and continues where it was.
2. **Commit after each batch**: generated work is beyond reach of any
   subsequent interruption.
3. **Small units**: if each call produces one file, an interruption costs at
   most that file -- not the entire session.

Proven in practice: an interruption killed the master process, all
orchestrators, and all agents simultaneously. On relaunch, the script
recognized 26 completed deliverables, skipped them, and continued from #27.
Real cost of the interruption: zero files.

## Reference table

| When to read | File |
|---|---|
| Batches, resumption, and diagnosis: lessons 1-19 | `references/lessons-base.md` |
| Datasets, mappings, and validators: lessons 20-28 | `references/lessons-audit.md` |
| Costs, supervision, resumption, and isolation | `references/safe-operation.md` |
| Command Code, multiple providers, custom API | `references/harnesses.md` |
| Complete resumable orchestrator script | `references/orchestrator-pattern.md` |
| Diagnostics and opencode database queries | `references/diagnostics.md` |
