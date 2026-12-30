# Harness Selection and Combination

## Index

- Fallback chain
- Multiple harnesses and measurements
- Distribution, quotas, and personal API protection
- Codex CLI integration
- Custom harness and write safeguards
- Windows considerations

## Fallback chain

If the primary provider exhausts its quota, switch and continue:

```bash
-m opencode-go/<model> --variant max    # primary (subscription)
-m <official-provider>/<model>          # fallback (own API)
-m opencode/<model>-free --variant high # last resort (free tier)
```

Retry the primary later: quotas reset.

## Multiple harnesses at once

opencode is not the only headless worker. Five can be orchestrated the same
way, and mixing them multiplies capacity because **each hits a different
limit**: one runs out of RAM, another out of quota window, another out of
monthly allowance. Combining them, no single one is the bottleneck.

| Harness | Headless invocation | Auto-approve | Model example |
|---|---|---|---|
| **opencode** | `opencode run --dir X -m P/M "..."` | `--auto` | `opencode-go/deepseek-v4-flash` |
| **Codex CLI** | `codex --quiet --auto-edit --model M "..."` | `--auto-edit` | `codex/gpt-4.1` |
| **Command Code** | `commandcode -p "..."` | `--yolo --trust` | `deepseek/deepseek-v4-flash` |
| **Antigravity** | `agy -p "..."` | `--dangerously-skip-permissions` | `--model gemini-3.6-flash` |
| **Custom (Python)** | Direct API call | N/A | Bedrock, Vertex, OpenRouter |

All five write files, accept a long prompt, and terminate. That's all that's
needed: **the orchestration script doesn't change, only the invocation line.**

## Codex CLI specifics

Codex CLI (OpenAI) can run fully headless. Key flags:

```bash
codex --quiet \
  --auto-edit \
  --model gpt-4.1 \
  --dir <project> \
  "Your instruction here" \
  > output.log 2>&1
```

| Flag | Purpose |
|---|---|
| `--quiet` | Suppresses interactive TUI, outputs only results |
| `--auto-edit` | Auto-approves file edits without confirmation |
| `--model` | Model to use (gpt-4.1, o4-mini, etc.) |
| `--dir` | Working directory |

**Codex subscription note:** With an active ChatGPT Pro/Plus subscription,
Codex CLI uses your subscription quota. Without it, it bills against your
OpenAI API key. Verify which mode you're in before batch runs.

**Codex + opencode combo example:**

```bash
# opencode handles complex reasoning tasks
RESTO=0 MODELO="opencode-go/deepseek-v4-flash" bash tools/orchestrate.sh

# codex handles straightforward code generation
RESTO=1 HARNESS=codex MODELO="gpt-4.1" bash tools/orchestrate.sh
```

## What to measure before distributing

Don't trust what each promises. Measured in a real sweep, same prompt and same
batch sizes:

| | RAM per agent | Report (median) | Source citation rate |
|---|---|---|---|
| opencode | **587-723 MB** | 160 lines | **92-97%** |
| codex cli | ~400 MB | 120 lines | 85-90% |
| commandcode | 142-160 MB | 61 lines | 73-76% |
| agy | 158 MB | (pending) | (pending) |

Two readings that change the decision:

- **RAM decides how many agents fit.** opencode weighs 4x more, so with the
  same memory you get 4x fewer workers. Codex is in the middle.
- **Shorter reports aren't worse, but leave more to verify.** commandcode
  found the most critical error of the batch yet only cites its source in 73%
  of findings. If there's a filter behind it, that's fine; if the report goes
  directly to a person, it's not.

## Distribution: by index, not by lock competition

```bash
RESTO=0 bash tools/orchestrate.sh         # opencode takes index%3==0
RESTO=1 bash tools/orchestrate_codex.sh   # codex takes index%3==1
RESTO=2 bash tools/orchestrate_cc.sh      # commandcode takes the rest
```

Distributing by index is safer than letting them compete for locks: **they
don't even look at the same item**. The `mkdir` lock remains as a safety net
for the case of accidentally launching two with the same filter.

## Quota calculation

When a harness has a window -- commandcode gives 3 USD credit every 5h -- do
the math before, don't trust it'll stretch:

```
27 batches consumed 76% of the window  ->  2.8% per batch
24% remaining  ->  8 batches fit
```

Give it **eight**, not the fourteen pending. Going over doesn't mean "finishing
tight": it means losing the harness mid-run with dead agents and undelivered
work.

```bash
RESTO=2 LIMIT=8 PARALLEL=8 bash tools/orchestrate_cc.sh
```

## Never the user's personal API

`opencode-go/deepseek-v4-flash` goes through subscription;
`deepseek/deepseek-v4-flash` -- one slash of difference -- bills against the
personal key. The error doesn't warn: it's discovered on the invoice. The check
goes **in the script**, not in anyone's head:

```bash
case "$MODEL" in
  deepseek/*|openai/*|anthropic/*)
    echo "ERROR: '$MODEL' bills against a personal API."; exit 1 ;;
esac
```

## The custom harness (no CLI)

The previous four are programs with their own agent loop. For tasks where **you
already know what to look at** -- reviewing findings, applying pointed
corrections -- that loop wastes turns deciding what to read.

180 lines of Python against a configured API suffice, and are faster:

```python
import urllib.request, json

url = f"https://bedrock-runtime.{REGION}.amazonaws.com/model/{MODEL}/invoke"
body = json.dumps({"anthropic_version": "bedrock-2023-05-31",
                   "max_tokens": 8000,
                   "messages": [{"role": "user", "content": prompt}]}).encode()
r = urllib.request.Request(url, data=body, headers={
    "Authorization": f"Bearer {get_token()}", "Content-Type": "application/json"})
```

Never extract or reuse internal credentials from another CLI. A custom harness
is only launched with a credential explicitly configured for that API and within
the scope authorized by the user.

## Write safeguards (when agents modify existing files)

An agent that corrects is different from one that reports. Three safeguards:

1. **Exact text substitution.** The model must copy the original literally; if
   it doesn't appear in the file, the replacement is not applied.
2. **Only the data, never the prose.** Change the identifier, the reference, or
   the misattributed value. Structure and style stay. A healthy diff has as many
   insertions as deletions.
3. **Logged with justification.** Each change to a `.jsonl` with the source
   that justifies it. If tomorrow someone disputes a correction, the deciding
   factor isn't "an agent said so" but the authoritative source text.

## PATH considerations

`agy` installs to `~/.local/bin`, which is not in PATH for a non-interactive
shell. Invoke by absolute path:

```bash
AGY="${AGY:-$HOME/.local/bin/agy}"
```

## Windows considerations (untested -- PRs welcome!)

On Windows (PowerShell), the orchestration pattern changes:

```powershell
# Headless opencode on Windows
Start-Process -NoNewWindow -FilePath "opencode" `
  -ArgumentList "run","--dir","$project","-m","$model","--auto","$prompt" `
  -RedirectStandardOutput "$logs\$slug.out" `
  -RedirectStandardError "$logs\$slug.err"
```

**Key differences on Windows:**

| macOS/Linux | Windows equivalent |
|---|---|
| `nohup ... & disown` | `Start-Process -NoNewWindow` or `Start-Job` |
| `mkdir` for atomic lock | `New-Item -ItemType Directory -ErrorAction Stop` |
| `vm_stat` for RAM | `Get-CimInstance Win32_OperatingSystem | Select FreePhysicalMemory` |
| `ps -eo command=` | `Get-Process \| Where-Object { $_.CommandLine -match "opencode" }` |
| `pkill -f "opencode run"` | `Get-Process \| Where-Object { $_.CommandLine -match "opencode run" } \| Stop-Process` |
| bash 3.2 quirks | PowerShell has none of these issues |
| `setsid` (doesn't exist on macOS) | Not needed (Start-Process detaches naturally) |

**Atomic lock on Windows:**

```powershell
try {
    New-Item -ItemType Directory -Path "$logs\$slug.lock" -ErrorAction Stop
    # ... do work ...
} catch {
    Write-Host "-> taken by another: $slug"
    continue
} finally {
    Remove-Item -Path "$logs\$slug.lock" -ErrorAction SilentlyContinue
}
```

**Stall monitor (PowerShell):**

```powershell
$prev = 0; $stalled = 0
while ($true) {
    Start-Sleep -Seconds 240
    $n = (Get-ChildItem "$logs\*.done" -ErrorAction SilentlyContinue).Count
    $agents = (Get-Process | Where-Object { $_.CommandLine -match "opencode run" }).Count
    Write-Host "[$(Get-Date -Format 'HH:mm')] $n/$total done - $agents agents"

    if ($n -ge $total) { Write-Host "COMPLETE"; break }
    if ($n -eq $prev) { $stalled++ } else { $stalled = 0 }
    if ($stalled -ge 6) {
        Write-Host "STALLED 24 min"
        Get-Process | Where-Object { $_.CommandLine -match "opencode run" } | Stop-Process
        break
    }
    $prev = $n
}
```

> **Status: UNTESTED.** These Windows equivalents follow the same logic but
> have not been battle-tested in production. If you run this on Windows, please
> open a PR with corrections! See CONTRIBUTING.md.
