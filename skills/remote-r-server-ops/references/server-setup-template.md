# Remote Linux R Server Setup Template

## 1. Local SSH Config (`~/.ssh/config`)

Configure a short alias with dedicated key-based authentication so automation works cleanly with `BatchMode=yes`:

```sshconfig
Host my-lab-server
  HostName <SERVER_IP_OR_DOMAIN>
  User <YOUR_USERNAME>
  Port 22
  IdentityFile ~/.ssh/lab_server_ed25519
  IdentitiesOnly yes
  ServerAliveInterval 60
  ServerAliveCountMax 3
```

Set environment defaults in your local shell profile (optional, never commit to Git):

```bash
export REMOTE_R_HOST="my-lab-server"
export REMOTE_R_ROOT="/home/<YOUR_USERNAME>/projects"
export REMOTE_R_MAX_CPUS="6"
```

Verify key-based login:

```bash
ssh -o BatchMode=yes -o ConnectTimeout=10 my-lab-server "whoami && hostname && pwd"
```

## 2. Shared-Node Resource Checklist

Before submitting heavy Seurat / Harmony / `velocyto` / `SCENIC` runs:

1. Check node load and free RAM (`uptime`, `free -h`, `df -h`).
2. Respect lab caps for CPU threads (`OMP_NUM_THREADS`, `BiocParallel::MulticoreParam(workers = ...)`, `future::plan("multisession", workers = ...)`) and memory (`options(future.globals.maxSize = ...)`).
3. Cap `samtools sort` memory per thread (`-m`), since total RAM equals `threads × memory_per_thread` plus I/O buffer overhead.
4. Keep long jobs inside `logs/` with timestamped filenames so failed runs remain auditable.

## 3. Slow Relay / VPN / NAT Transfer Tips

When connecting over mesh VPNs (e.g., Tailscale DERP relays) or campus gateways, raw SFTP/SCP may drop or throttle on large files:
- Compress text/CSV/tar archives first (`zstd` / `pigz`).
- Prefer resumable `rsync -avz --partial --progress` when available on both ends.
- Pull only summary tables, figures, and logs to your laptop; leave multi-GB raw BAM/FASTQ/RDS artifacts on the server.

## 4. Automated Monitoring via `cron` (Zero-Token Polling)

Store your webhook URL in a private `chmod 600` file on the monitoring machine (e.g., `~/.config/job-monitor/webhook.env`):

```bash
export MONITOR_WEBHOOK_PROVIDER="feishu"   # or dingtalk / wecom / slack / discord / ntfy / generic
export MONITOR_WEBHOOK_URL="https://<YOUR_WEBHOOK_URL>"
```

Add a 30-minute `crontab -e` entry (never commit real webhook URLs):

```cron
*/30 * * * * . "$HOME/.config/job-monitor/webhook.env" && /usr/bin/python3 "$HOME/scripts/job_monitor_notify.py" --job-name "study1-pipeline" --proc-regex "Rscript|velocyto|samtools" --log "$HOME/projects/study1/logs/run.log" --artifact-dir "$HOME/projects/study1/results" --artifact-glob "*.rds" --expected-artifacts 4 --stall-minutes 45 --max-cpu-pct 600 --max-ram-gb 150 --state-file "$HOME/.cache/study1_monitor.json" >> "$HOME/.cache/study1_monitor.log" 2>&1
```

> Note: If the private Linux server has no outbound internet access to reach your webhook, run `job_monitor_notify.py --host my-lab-server ...` from a connected cloud sandbox or local machine instead (over read-only `ssh -o BatchMode=yes`), so the webhook request originates from the internet-connected side.
