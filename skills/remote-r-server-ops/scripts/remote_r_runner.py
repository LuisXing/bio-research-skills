#!/usr/bin/env python3
"""Safe, parameterized SSH/SCP helper for running R jobs on remote Linux servers."""

from __future__ import annotations

import argparse
import datetime as _dt
import os
import shlex
import subprocess
import sys
from pathlib import Path


def q(value: str) -> str:
    return shlex.quote(value)


def resolve_host(args: argparse.Namespace) -> str:
    host = args.host or os.environ.get("REMOTE_R_HOST", "").strip()
    if not host:
        print(
            "Error: target SSH host not specified. Pass --host <alias-or-user@host> "
            "or set REMOTE_R_HOST.",
            file=sys.stderr,
        )
        raise SystemExit(2)
    return host


def resolve_root(args: argparse.Namespace) -> str:
    return args.path or args.workdir or os.environ.get("REMOTE_R_ROOT", "~").strip() or "~"


def ssh_command(args: argparse.Namespace, remote_script: str) -> list[str]:
    host = resolve_host(args)
    wrapped = "bash -lc " + q(remote_script)
    return [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=15",
        "-o",
        "StrictHostKeyChecking=accept-new",
        "-p",
        str(args.port),
        host,
        wrapped,
    ]


def run_local(cmd: list[str], dry_run: bool = False) -> int:
    print("+ " + " ".join(shlex.quote(part) for part in cmd), flush=True)
    if dry_run:
        return 0
    completed = subprocess.run(cmd)
    return completed.returncode


def run_remote(args: argparse.Namespace, remote_script: str) -> int:
    return run_local(ssh_command(args, remote_script), args.dry_run)


def action_probe(args: argparse.Namespace) -> int:
    root = os.environ.get("REMOTE_R_ROOT", "$HOME").strip() or "$HOME"
    root_expr = "$HOME" if root in ("~", "$HOME") else q(root)
    script = f"""
set -e
show_cmd() {{
  found="$(command -v "$1" || true)"
  printf '%s=%s\\n' "$1" "$found"
}}
printf 'host='; hostname
printf 'user='; whoami
printf 'pwd='; pwd
printf 'home='; printf '%s\\n' "$HOME"
printf 'cpus='; nproc 2>/dev/null || true
printf 'load='; uptime 2>/dev/null || true
printf 'mem_free_gb='; free -g 2>/dev/null | awk '/Mem:/ {{print $7}}' || true
show_cmd Rscript
Rscript --version 2>&1 || true
show_cmd R
R --version 2>&1 | head -n 1 || true
show_cmd module
show_cmd conda
show_cmd mamba
printf 'renv_locks:\\n'
find {root_expr} -maxdepth 3 -name renv.lock -print 2>/dev/null | head -n 20 || true
"""
    return run_remote(args, script)


def action_list(args: argparse.Namespace) -> int:
    path = args.path or os.environ.get("REMOTE_R_ROOT", "~").strip() or "~"
    max_depth = max(1, args.max_depth)
    limit = max(1, args.limit)
    base_expr = '"$HOME"' if path == "~" else q(path)
    script = f"""
set -e
base={base_expr}
if [ ! -e "$base" ]; then
  echo "Path not found: $base" >&2
  exit 2
fi
find "$base" -maxdepth {max_depth} -mindepth 1 \\
  -printf '%M %u %g %s %TY-%Tm-%Td %TH:%TM %p\\n' 2>/dev/null \\
  | sort | head -n {limit}
"""
    return run_remote(args, script)


def action_run(args: argparse.Namespace) -> int:
    if not args.script:
        print("run requires --script", file=sys.stderr)
        return 2

    workdir = args.workdir or os.environ.get("REMOTE_R_ROOT", "~").strip() or "~"
    workdir_expr = '"$HOME"' if workdir == "~" else q(workdir)

    r_args = " ".join(q(item) for item in args.r_args)
    r_cmd = "Rscript " + q(args.script)
    if r_args:
        r_cmd += " " + r_args

    lines = ["set -e", f"cd {workdir_expr}"]

    max_cpus = args.max_cpus
    if max_cpus is None:
        env_cpus = os.environ.get("REMOTE_R_MAX_CPUS", "").strip()
        if env_cpus.isdigit() and int(env_cpus) > 0:
            max_cpus = int(env_cpus)
    if max_cpus is not None and max_cpus > 0:
        for var in (
            "OMP_NUM_THREADS",
            "OPENBLAS_NUM_THREADS",
            "MKL_NUM_THREADS",
            "VECLIB_MAXIMUM_THREADS",
            "NUMEXPR_NUM_THREADS",
            "R_DATATABLE_NUM_THREADS",
        ):
            lines.append(f"export {var}={max_cpus}")

    if args.env_cmd:
        lines.append(args.env_cmd)

    if args.background:
        log = args.log
        if not log:
            stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
            stem = Path(args.script).stem or "r-job"
            log = f"logs/{stem}-{stamp}.log"
        log_dir = os.path.dirname(log)
        if log_dir:
            lines.append(f"mkdir -p {q(log_dir)}")
        lines.append(f"nohup {r_cmd} > {q(log)} 2>&1 &")
        lines.append("pid=$!")
        lines.append('printf "PID=%s\\n" "$pid"')
        lines.append(f'printf "LOG=%s\\n" {q(log)}')
    else:
        lines.append(r_cmd)

    return run_remote(args, "\n".join(lines))


def action_tail(args: argparse.Namespace) -> int:
    if not args.path:
        print("tail requires --path", file=sys.stderr)
        return 2
    lines = max(1, args.lines)
    script = f"tail -n {lines} {q(args.path)}"
    return run_remote(args, script)


def action_push(args: argparse.Namespace) -> int:
    if not args.local or not args.remote:
        print("push requires --local and --remote", file=sys.stderr)
        return 2
    host = resolve_host(args)
    cmd = [
        "scp",
        "-o",
        "BatchMode=yes",
        "-P",
        str(args.port),
        "-r",
        args.local,
        f"{host}:{args.remote}",
    ]
    return run_local(cmd, args.dry_run)


def action_pull(args: argparse.Namespace) -> int:
    if not args.remote or not args.local:
        print("pull requires --remote and --local", file=sys.stderr)
        return 2
    host = resolve_host(args)
    cmd = [
        "scp",
        "-o",
        "BatchMode=yes",
        "-P",
        str(args.port),
        "-r",
        f"{host}:{args.remote}",
        args.local,
    ]
    return run_local(cmd, args.dry_run)


def build_parser() -> argparse.ArgumentParser:
    default_port = int(os.environ.get("REMOTE_R_PORT", "22"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["probe", "list", "run", "tail", "push", "pull"])
    parser.add_argument("--host", default=None, help="SSH alias or user@host (or env REMOTE_R_HOST)")
    parser.add_argument("--port", type=int, default=default_port, help="SSH port (default 22 or REMOTE_R_PORT)")
    parser.add_argument("--dry-run", action="store_true", help="Print commands without executing")

    parser.add_argument("--path", help="Remote path for list or tail")
    parser.add_argument("--max-depth", type=int, default=2, help="Remote find depth for list")
    parser.add_argument("--limit", type=int, default=120, help="Maximum rows for list")

    parser.add_argument("--workdir", help="Remote working directory for run (or env REMOTE_R_ROOT)")
    parser.add_argument("--script", help="R script path, relative to workdir or absolute")
    parser.add_argument("--env-cmd", help="Optional remote setup command before Rscript (e.g., module load R)")
    parser.add_argument("--max-cpus", type=int, default=None, help="Export thread cap env vars (or env REMOTE_R_MAX_CPUS)")
    parser.add_argument("--background", action="store_true", help="Run via nohup and print PID/LOG")
    parser.add_argument("--log", help="Remote log path for background runs")
    parser.add_argument("--r-args", nargs=argparse.REMAINDER, default=[], help="Extra arguments forwarded to Rscript")

    parser.add_argument("--local", help="Local path for push/pull")
    parser.add_argument("--remote", help="Remote path for push/pull")
    parser.add_argument("--lines", type=int, default=80, help="Number of trailing lines for tail")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    actions = {
        "probe": action_probe,
        "list": action_list,
        "run": action_run,
        "tail": action_tail,
        "push": action_push,
        "pull": action_pull,
    }
    return actions[args.action](args)


if __name__ == "__main__":
    raise SystemExit(main())
