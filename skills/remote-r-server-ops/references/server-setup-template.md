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
