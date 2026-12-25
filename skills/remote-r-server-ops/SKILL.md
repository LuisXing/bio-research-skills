---
name: remote-r-server-ops
description: >-
  Safely operate remote Linux bioinformatics/R compute servers over non-interactive SSH:
  read-only environment probing, directory discovery, bounded-resource Rscript execution
  (CPU/RAM guardrails), background nohup logging, log tailing, gentle SIGSTOP job pausing,
  and file transfers via scp. Use when deploying R/scRNA/bulk/velocity scripts to a shared
  lab Linux server or troubleshooting SSH/Rserve/RStudio compute jobs.
---

# Remote Linux Bioinformatics & R Server Operations

A safe, non-destructive workflow for running R and bioinformatics pipelines on shared Linux servers over SSH, keeping automation clean and respecting shared compute limits.

## Configuration (Zero Hardcoded Credentials or Hosts)

Never hardcode private IP addresses, usernames, passwords, VPN credentials, or SSH private keys inside skills or committed scripts. Configure the target server via SSH config aliases (`~/.ssh/config`) and environment variables or CLI flags:

- `REMOTE_R_HOST`: SSH alias or `user@host` (required if `--host` is omitted)
- `REMOTE_R_PORT`: SSH port (default `22`)
- `REMOTE_R_ROOT`: Base workspace directory on the remote host (default `~`)
- `REMOTE_R_MAX_CPUS`: Default thread cap exported to BLAS/OpenMP/data.table (e.g., `6`)

See [references/server-setup-template.md](./references/server-setup-template.md) for SSH key setup, `~/.ssh/config` template, and Tailscale/VPN slow-transfer notes.

---

## Shared-Server Safety & Resource Guardrails

1. **Read-Only Probe First**: Begin every new session by probing authentication, disk space, load average, R version, and directory structure before launching jobs.
2. **Non-Interactive SSH (`BatchMode=yes`)**: Always pass `-o BatchMode=yes` so missing keys fail cleanly instead of hanging on password prompts. Never ask users to paste passwords into chat.
3. **Workspace Containment**: Operate strictly inside the user's confirmed home or project directory (`REMOTE_R_ROOT`).
4. **Compute Courtesy (CPU / RAM / Disk I/O)**:
   - Always confirm and respect the lab's per-user CPU thread and RAM caps (e.g., `<= 6` threads, `<= 150 GB` RAM, or whatever the user specifies).
   - Export thread caps (`OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`, `R_DATATABLE_NUM_THREADS`) before running R or multi-threaded tools.
   - Watch hidden I/O & RAM hogs such as `samtools sort` inside `velocyto` (`-m` is **per thread**!).
5. **No Silent System Mutation**: Never globally install R/system packages, run `renv::restore()`, edit `~/.bashrc`, change permissions recursively, delete files, or restart system services without explicit user approval.
6. **SSH + `Rscript` Over RStudio Web UI**: Treat RStudio Server web UI as a human interface; automate exclusively via SSH + `Rscript`. If Rserve is needed, bind locally over an SSH tunnel (`ssh -N -L 6311:127.0.0.1:6311 <alias>`) and never expose Rserve publicly.

---

## Helper Script (`scripts/remote_r_runner.py`)

Use [scripts/remote_r_runner.py](./scripts/remote_r_runner.py) for repeatable, dry-runnable remote operations (add `--dry-run` to preview any command first):

### 1. Probe Host, R Version, Load & Resources

```bash
python scripts/remote_r_runner.py probe --host my-lab-server
```

### 2. List Remote Project Directories

```bash
python scripts/remote_r_runner.py list --host my-lab-server --path ~/projects --max-depth 2
```

### 3. Run an R Script (Foreground or Background with Thread Caps)

```bash
# Foreground
python scripts/remote_r_runner.py run \
  --host my-lab-server \
  --workdir ~/projects/study1 \
  --script scripts/01_qc.R \
  --max-cpus 6

# Background with automatic timestamped log
python scripts/remote_r_runner.py run \
  --host my-lab-server \
  --workdir ~/projects/study1 \
  --script scripts/02_integrate.R \
  --max-cpus 6 \
  --background \
  --log logs/02_integrate.log
```

### 4. Inspect Logs Without Blocking

```bash
python scripts/remote_r_runner.py tail --host my-lab-server --path ~/projects/study1/logs/02_integrate.log --lines 80
```

### 5. Transfer Scripts or Compact Outputs

```bash
python scripts/remote_r_runner.py push --host my-lab-server --local ./analysis.R --remote ~/projects/study1/analysis.R
python scripts/remote_r_runner.py pull --host my-lab-server --remote ~/projects/study1/results/summary.csv --local ./summary.csv
```

---

## Managing Long Jobs Gently

- **Report PID + Log Path Immediately**: After starting a `--background` job, report the remote `PID`, `LOG` path, and a single non-blocking check command instead of polling aggressively in a tight loop.
- **Gentle Pause (`SIGSTOP` / `SIGCONT`)**: If a shared server becomes overloaded during a long multi-hour sorting or velocity step, prefer `kill -STOP <pid>` to pause CPU/disk-I/O without destroying partial work (note that `SIGSTOP` keeps resident RAM allocated until `kill -CONT <pid>` or termination). Record every paused PID in a timestamped log file.
- **Large File Transfer Hygiene**: Pull only final tables, figures, and diagnostic logs rather than multi-gigabyte raw FASTQ/BAM files unless specifically requested; if SSH/SFTP passes through a slow relay (e.g., symmetric NAT), warn the user and suggest compression (`tar -I zstd` / `pigz`) or resumable `rsync --partial` before transferring.

---

## Automated Job Monitoring & Webhook Notification (`scripts/job_monitor_notify.py`)

Use [scripts/job_monitor_notify.py](./scripts/job_monitor_notify.py) (zero third-party dependencies, Python 3 stdlib only) to monitor long-running `Rscript` / `velocyto` / `SCENIC` / download pipelines without burning interactive chat tokens:

- **Four-Signal Classification**: Combines active PID/regex check, log freshness & error patterns (`Error`, `Execution halted`, `Traceback`, `Killed`, `OOM`), **verified non-empty output artifacts** (ignoring empty folders and 0-byte stubs), and shared-server CPU/RAM caps (`--max-cpu-pct`, `--max-ram-gb`) into `RUNNING`, `STALLED`, `RESOURCE_WARN`, `FAILED`, `COMPLETED`, or `IDLE`.
- **State Deduplication**: Pass `--state-file` so notifications fire only when status changes, verified artifact count advances, or a new alert occurs (avoiding spam).
- **Secrets via Environment Variables Only**: Export `MONITOR_WEBHOOK_URL` and `MONITOR_WEBHOOK_PROVIDER` (`feishu`, `dingtalk`, `wecom`, `slack`, `discord`, `ntfy`, or `generic`) in your shell or user-private cron env file (`chmod 600`); never hardcode webhook URLs in scripts.

### Mode A: Remote Read-Only Check Over SSH (From Laptop or Cloud Sandbox)

```bash
export MONITOR_WEBHOOK_PROVIDER="feishu"
export MONITOR_WEBHOOK_URL="https://open.feishu.cn/open-apis/bot/v2/hook/<YOUR_TOKEN>"

python3 scripts/job_monitor_notify.py \
  --job-name "scrna-velocity" \
  --host my-lab-server \
  --proc-regex "velocyto|samtools|Rscript" \
  --log "~/projects/study1/logs/master.log" \
  --artifact-dir "~/projects/study1/loom_out" \
  --artifact-glob "*.loom" \
  --min-artifact-bytes 1024 \
  --expected-artifacts 12 \
  --stall-minutes 45 \
  --max-cpu-pct 600 \
  --max-ram-gb 150 \
  --state-file "~/.cache/job_monitor_velocity.json"
```

### Mode B: Direct On-Server Cron Check (Every 30 Minutes)

Omit `--host` when running directly on the Linux server (see `crontab` example in [references/server-setup-template.md](./references/server-setup-template.md)). Preview payloads safely without sending HTTP via `--dry-run-notify`, and verify offline logic with:

```bash
python3 scripts/test_job_monitor_notify.py
```

## Related Skill

- Need to drive this private Linux server 24/7 from a cloud desktop / mobile-controlled agent sandbox and lend outbound internet ephemerally via `ssh -R`? See [`cloud-sandbox-server-bridge`](https://github.com/LuisXing/workflow-agent-skills/tree/main/skills/cloud-sandbox-server-bridge).
