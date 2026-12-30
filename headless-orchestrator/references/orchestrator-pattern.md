# Pattern: Resumable Orchestrator Script

Traverses a list of work units and asks the agent for **one deliverable per
call**. Resumable: if interrupted, relaunch and it continues where it was.

## The script (macOS/Linux)

```bash
#!/usr/bin/env bash
# orchestrate.sh -- one agent call per work unit.
#
#   bash orchestrate.sh <group>
#
# Why chunked: in headless mode the agent exhausts its turn at ~15-25 steps.
# Asking for ten deliverables returns one or two. Chunked, each call fits.
set -uo pipefail

GROUP="${1:?usage: bash orchestrate.sh <group>}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LIST="$ROOT/plan/$GROUP.md"           # where units come from
DEST="$ROOT/output/$GROUP"
LOGS="$ROOT/.logs/$GROUP"
MODEL="${MODEL:-opencode-go/deepseek-v4-flash}"
VARIANT="${VARIANT:-max}"
HARNESS="${HARNESS:-opencode}"        # opencode | codex | commandcode | agy

[ -f "$LIST" ] || { echo "List not found: $LIST"; exit 1; }
mkdir -p "$DEST" "$LOGS"

# Billing protection: reject models that bill personal APIs
case "$MODEL" in
  deepseek/*|openai/*|anthropic/*)
    echo "ERROR: '$MODEL' may bill a personal API. Use subscription path."; exit 1 ;;
esac

# kebab-case without accents. Don't use `iconv //TRANSLIT`: on macOS it
# converts accented chars to apostrophe-letter and dirties the filename.
slug() {
  echo "$1" \
    | sed -E 's/\([^)]*\)//g' \
    | tr 'ÁÉÍÓÚÜÑáéíóúüñ' 'AEIOUUNaeiouun' \
    | tr '[:upper:]' '[:lower:]' \
    | sed -E 's/[^a-z0-9]+/-/g; s/^-+|-+$//g' \
    | cut -c1-55 | sed -E 's/-+$//'
}

# macOS ships bash 3.2: `mapfile` doesn't exist. Use while-read instead.
UNITS=()
while IFS= read -r line; do
  UNITS+=("$line")
done < <(grep '^## ' "$LIST" | sed 's/^## //')

echo "[$GROUP] ${#UNITS[@]} units"

# Invoke the right harness
invoke_agent() {
  local prompt="$1" label="$2" out_file="$3" err_file="$4"
  case "$HARNESS" in
    opencode)
      opencode run --dir "$ROOT" -m "$MODEL" --variant "$VARIANT" --auto \
        --title "$label" "$prompt" \
        > "$out_file" 2> "$err_file" < /dev/null
      ;;
    codex)
      codex --quiet --auto-edit --model "${MODEL##*/}" --dir "$ROOT" \
        "$prompt" \
        > "$out_file" 2> "$err_file"
      ;;
    commandcode)
      commandcode -m "$MODEL" --yolo --trust -p "$prompt" \
        > "$out_file" 2> "$err_file" < /dev/null
      ;;
    agy)
      local AGY="${AGY:-$HOME/.local/bin/agy}"
      "$AGY" --model "${MODEL##*/}" --dangerously-skip-permissions -p "$prompt" \
        > "$out_file" 2> "$err_file" < /dev/null
      ;;
    *)
      echo "Unknown harness: $HARNESS"; exit 1 ;;
  esac
}

for u in "${UNITS[@]}"; do
  s=$(slug "$u")
  out="$DEST/$s.md"
  mark="$LOGS/$s.done"

  # Own marker plus exact filename: the agent sometimes renames things.
  if [ -f "$mark" ] || [ -s "$out" ]; then
    echo "[$GROUP] done: $u"; continue
  fi

  # Atomic reservation. The .done is written AFTER finishing, so two
  # orchestrators starting simultaneously both see "pending" and both begin.
  # mkdir fails if it exists, and that check IS atomic.
  if ! mkdir "$LOGS/$s.lock" 2>/dev/null; then
    echo "[$GROUP] -> taken by another: $u"; continue
  fi

  echo "[$GROUP] -> generating: $s.md"

  prompt=$(cat <<EOF
Read AGENTS.md. Write ONE file: output/$GROUP/$s.md
Cover exclusively: "$u"

<exact structure the file must have>

RULES
- <hard project rules>
- Write the file AS SOON AS you have the first section, keep adding.
- Do not write to shared files: other sessions run in parallel.

When the file is complete, stop. Do nothing else.
EOF
)

  invoke_agent "$prompt" "$GROUP/$s" "$LOGS/$s.out" "$LOGS/$s.err"

  if [ -s "$out" ]; then
    echo "[$GROUP] done: $s.md ($(wc -l < "$out") lines)"; touch "$mark"
  elif [ -n "$(find "$DEST" -name '*.md' -newer "$LOGS/$s.out" 2>/dev/null)" ]; then
    echo "[$GROUP] done (renamed): $(basename "$(ls -t "$DEST"/*.md | head -1)")"
    touch "$mark"
  else
    echo "[$GROUP] FAILED: $s.md (see $LOGS/$s.err)"
  fi
  # Release ALWAYS, even on failure: otherwise the unit is locked forever.
  rmdir "$LOGS/$s.lock" 2>/dev/null
  sleep 4   # stagger between calls
done

echo "[$GROUP] end: $(ls -1 "$DEST"/*.md 2>/dev/null | wc -l) of ${#UNITS[@]}"
```

## Launch in parallel

```bash
mkdir -p .logs
for g in group-a group-b group-c group-d; do
  nohup bash tools/orchestrate.sh "$g" > .logs/orq_$g.log 2>&1 < /dev/null &
  sleep 2                    # stagger startup
done
```

Each group writes to its own folder: no conflicts.

## Multi-harness parallel launch

```bash
# Mix harnesses for maximum throughput
HARNESS=opencode MODEL=opencode-go/deepseek-v4-flash \
  nohup bash tools/orchestrate.sh group-a > .logs/orq_a.log 2>&1 < /dev/null &

HARNESS=codex MODEL=codex/gpt-4.1 \
  nohup bash tools/orchestrate.sh group-b > .logs/orq_b.log 2>&1 < /dev/null &

HARNESS=commandcode MODEL=deepseek/deepseek-v4-flash \
  nohup bash tools/orchestrate.sh group-c > .logs/orq_c.log 2>&1 < /dev/null &

sleep 2
```

## Second pass

On completion, relaunch the same script. It skips what's done and retries
failures -- transient provider failures usually pass on second attempt.

```bash
for g in group-a group-b group-c group-d; do bash tools/orchestrate.sh "$g"; done
```

## Windows version (PowerShell -- untested, PRs welcome!)

```powershell
# orchestrate.ps1 -- one agent call per work unit (Windows)
#
#   .\orchestrate.ps1 -Group "group-a"

param(
    [Parameter(Mandatory)][string]$Group,
    [string]$Model = "opencode-go/deepseek-v4-flash",
    [string]$Harness = "opencode",
    [string]$Variant = "max"
)

$Root = Split-Path -Parent $PSScriptRoot
$List = Join-Path $Root "plan\$Group.md"
$Dest = Join-Path $Root "output\$Group"
$Logs = Join-Path $Root ".logs\$Group"

if (-not (Test-Path $List)) { Write-Error "List not found: $List"; exit 1 }
New-Item -ItemType Directory -Path $Dest, $Logs -Force | Out-Null

# Billing protection
if ($Model -match "^(deepseek|openai|anthropic)/") {
    Write-Error "ERROR: '$Model' may bill a personal API."
    exit 1
}

# Extract units from markdown
$Units = Get-Content $List | Where-Object { $_ -match "^## " } |
    ForEach-Object { $_ -replace "^## ", "" }

Write-Host "[$Group] $($Units.Count) units"

function Invoke-Agent($Prompt, $Label, $OutFile, $ErrFile) {
    switch ($Harness) {
        "opencode" {
            & opencode run --dir $Root -m $Model --variant $Variant --auto `
                --title $Label $Prompt > $OutFile 2> $ErrFile
        }
        "codex" {
            $m = ($Model -split "/")[-1]
            & codex --quiet --auto-edit --model $m --dir $Root $Prompt `
                > $OutFile 2> $ErrFile
        }
        "commandcode" {
            & commandcode -m $Model --yolo --trust -p $Prompt `
                > $OutFile 2> $ErrFile
        }
    }
}

function Get-Slug($Name) {
    $Name.ToLower() -replace "[^a-z0-9]+", "-" -replace "^-|-$", "" |
        ForEach-Object { $_.Substring(0, [Math]::Min($_.Length, 55)) }
}

foreach ($u in $Units) {
    $s = Get-Slug $u
    $out = Join-Path $Dest "$s.md"
    $mark = Join-Path $Logs "$s.done"
    $lock = Join-Path $Logs "$s.lock"

    # Skip if already done
    if ((Test-Path $mark) -or ((Test-Path $out) -and (Get-Item $out).Length -gt 0)) {
        Write-Host "[$Group] done: $u"
        continue
    }

    # Atomic lock
    try {
        New-Item -ItemType Directory -Path $lock -ErrorAction Stop | Out-Null
    } catch {
        Write-Host "[$Group] -> taken by another: $u"
        continue
    }

    Write-Host "[$Group] -> generating: $s.md"

    $prompt = @"
Read AGENTS.md. Write ONE file: output/$Group/$s.md
Cover exclusively: "$u"
Write the file AS SOON AS you have the first section.
Do not write to shared files. When complete, stop.
"@

    try {
        Invoke-Agent $prompt "$Group/$s" (Join-Path $Logs "$s.out") (Join-Path $Logs "$s.err")

        if ((Test-Path $out) -and (Get-Item $out).Length -gt 0) {
            Write-Host "[$Group] done: $s.md"
            New-Item -ItemType File -Path $mark -Force | Out-Null
        } else {
            Write-Host "[$Group] FAILED: $s.md"
        }
    } finally {
        # Always release lock
        Remove-Item -Path $lock -ErrorAction SilentlyContinue
    }

    Start-Sleep -Seconds 4
}

$done = (Get-ChildItem "$Dest\*.md" -ErrorAction SilentlyContinue).Count
Write-Host "[$Group] end: $done of $($Units.Count)"
```

**Launch parallel on Windows:**

```powershell
# Each runs as a background job
"group-a","group-b","group-c" | ForEach-Object {
    Start-Job -ScriptBlock {
        param($g) & "$using:Root\tools\orchestrate.ps1" -Group $g
    } -ArgumentList $_
    Start-Sleep -Seconds 2
}

# Monitor
Get-Job | Wait-Job
Get-Job | Receive-Job
```

## Common errors that cost a night

| Symptom | Cause | Fix |
|---|---|---|
| `mapfile: command not found` | macOS bash 3.2 | `while IFS= read -r` |
| `UNITS: unbound variable` | consequence of above with `set -u` | same |
| Names with stray hyphens (`configurati-on`) | `iconv //TRANSLIT` | `tr` with vowels |
| Already-done work re-generated | only checking exact filename | `.done` marker |
| Two agents produce same deliverable | two orchestrators, same queue, same order | atomic `mkdir` + partition |
| A unit never generates, no error | orphan `.lock` from a failed attempt | always release lock |
| Script doesn't start, no visible error | `>` points to nonexistent folder | `mkdir -p` first |
| Everything finishes in seconds, 0 output | script died at first error | check script log, not agent log |
