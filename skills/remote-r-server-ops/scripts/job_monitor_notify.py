#!/usr/bin/env python3
"""Zero-dependency Linux lab-server job monitor and webhook notifier.

Supports two execution modes:
1. Local mode (run directly on the Linux server via cron or `--interval`):
   inspects local processes, log freshness/errors, verified non-empty output artifacts,
   and per-process CPU/RAM usage.
2. Remote SSH mode (`--host <ssh-alias>`):
   runs a read-only probe over non-interactive SSH (`BatchMode=yes`) from a laptop
   or cloud sandbox without installing anything on the server.

Never hardcode private IPs, usernames, passwords, or webhook URLs. Configure secrets
via environment variables (`MONITOR_WEBHOOK_URL`, `REMOTE_R_HOST`, etc.).
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


DEFAULT_ERROR_PATTERNS = (
    r"\bError\b",
    r"\bERROR\b",
    r"Traceback \(most recent call last\)",
    r"Execution halted",
    r"Segmentation fault",
    r"Cannot allocate memory",
    r"std::bad_alloc",
    r"\bKilled\b",
    r"Out of memory",
    r"OOM",
)


@dataclass
class ProbeSnapshot:
    checked_at: str
    target: str
    job_name: str
    processes: list[dict[str, Any]] = field(default_factory=list)
    log_path: str | None = None
    log_exists: bool = False
    log_size_bytes: int = 0
    log_age_seconds: float | None = None
    log_tail: list[str] = field(default_factory=list)
    error_lines: list[str] = field(default_factory=list)
    artifact_count: int = 0
    artifact_total_bytes: int = 0
    artifact_samples: list[str] = field(default_factory=list)
    done_marker_exists: bool = False
    max_proc_cpu_pct: float = 0.0
    total_proc_rss_gb: float = 0.0
    host_load_1m: float | None = None
    host_mem_avail_gb: float | None = None
    probe_error: str | None = None


@dataclass
class Evaluation:
    status: str  # COMPLETED | FAILED | RESOURCE_WARN | STALLED | RUNNING | IDLE | PROBE_ERROR
    summary: str
    reasons: list[str] = field(default_factory=list)


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def match_error_lines(lines: list[str], patterns: tuple[str, ...] = DEFAULT_ERROR_PATTERNS) -> list[str]:
    compiled = [re.compile(p) for p in patterns]
    hits: list[str] = []
    for ln in lines:
        if any(rx.search(ln) for rx in compiled):
            hits.append(ln.strip()[:240])
    return hits[-10:]


def probe_local(
    job_name: str,
    pid: int | None,
    proc_regex: str | None,
    log_path: str | None,
    tail_lines: int,
    artifact_dir: str | None,
    artifact_glob: str,
    min_artifact_bytes: int,
    done_marker: str | None,
    error_patterns: tuple[str, ...] = DEFAULT_ERROR_PATTERNS,
) -> ProbeSnapshot:
    snap = ProbeSnapshot(checked_at=utc_now_iso(), target="local", job_name=job_name, log_path=log_path)

    # 1. Process inspection (POSIX `ps`; gracefully degrades if unavailable)
    if pid is not None or proc_regex:
        try:
            res = subprocess.run(
                ["ps", "-eo", "pid=,stat=,pcpu=,rss=,args="],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if res.returncode == 0:
                rx = re.compile(proc_regex) if proc_regex else None
                my_pid = os.getpid()
                for line in res.stdout.splitlines():
                    parts = line.strip().split(None, 4)
                    if len(parts) < 5:
                        continue
                    try:
                        p_id = int(parts[0])
                        p_stat = parts[1]
                        p_cpu = float(parts[2])
                        p_rss_kb = int(parts[3])
                        p_cmd = parts[4]
                    except ValueError:
                        continue
                    if p_id == my_pid:
                        continue
                    if "job_monitor_notify.py" in p_cmd:
                        continue
                    matched = False
                    if pid is not None and p_id == pid:
                        matched = True
                    if rx is not None and rx.search(p_cmd):
                        matched = True
                    if matched:
                        snap.processes.append(
                            {
                                "pid": p_id,
                                "stat": p_stat,
                                "cpu_pct": round(p_cpu, 1),
                                "rss_gb": round(p_rss_kb / (1024 * 1024), 3),
                                "cmd": p_cmd[:180],
                            }
                        )
        except Exception:
            # Fallback for non-POSIX environments when checking a specific PID
            if pid is not None:
                try:
                    os.kill(pid, 0)
                    snap.processes.append({"pid": pid, "stat": "R", "cpu_pct": 0.0, "rss_gb": 0.0, "cmd": f"pid={pid}"})
                except OSError:
                    pass

    if snap.processes:
        snap.max_proc_cpu_pct = max(p["cpu_pct"] for p in snap.processes)
        snap.total_proc_rss_gb = round(sum(p["rss_gb"] for p in snap.processes), 3)

    # 2. Log inspection
    if log_path:
        lp = Path(log_path).expanduser()
        if lp.is_file():
            st = lp.stat()
            snap.log_exists = True
            snap.log_size_bytes = st.st_size
            snap.log_age_seconds = round(max(0.0, time.time() - st.st_mtime), 1)
            text = lp.read_text(encoding="utf-8", errors="replace")
            all_lines = text.splitlines()
            snap.log_tail = all_lines[-tail_lines:] if tail_lines > 0 else []
            snap.error_lines = match_error_lines(snap.log_tail, error_patterns)

    # 3. Verified non-empty artifact counting (never count empty folders or 0-byte stubs)
    if artifact_dir:
        ad = Path(artifact_dir).expanduser()
        if ad.is_dir():
            matched_files: list[tuple[int, str]] = []
            for p in ad.rglob("*"):
                if not p.is_file():
                    continue
                if fnmatch.fnmatch(p.name, artifact_glob):
                    sz = p.stat().st_size
                    if sz >= min_artifact_bytes:
                        matched_files.append((sz, str(p.relative_to(ad))))
            matched_files.sort(key=lambda x: x[1])
            snap.artifact_count = len(matched_files)
            snap.artifact_total_bytes = sum(sz for sz, _ in matched_files)
            snap.artifact_samples = [name for _, name in matched_files[-5:]]

    # 4. Done marker check
    if done_marker:
        snap.done_marker_exists = Path(done_marker).expanduser().exists()

    # 5. Host load / memory (best-effort POSIX)
    try:
        snap.host_load_1m = round(os.getloadavg()[0], 2)
    except (AttributeError, OSError):
        pass
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("MemAvailable:"):
                parts = line.split()
                if len(parts) >= 2 and parts[1].isdigit():
                    snap.host_mem_avail_gb = round(int(parts[1]) / (1024 * 1024), 2)
                break

    return snap


def build_remote_probe_script(
    pid: int | None,
    proc_regex: str | None,
    log_path: str | None,
    tail_lines: int,
    artifact_dir: str | None,
    artifact_glob: str,
    min_artifact_bytes: int,
    done_marker: str | None,
) -> str:
    payload = {
        "pid": pid,
        "proc_regex": proc_regex,
        "log_path": log_path,
        "tail_lines": tail_lines,
        "artifact_dir": artifact_dir,
        "artifact_glob": artifact_glob,
        "min_artifact_bytes": min_artifact_bytes,
        "done_marker": done_marker,
    }
    encoded = json.dumps(payload)
    # Minimal inline Python executed on remote Linux host (read-only)
    return f"""python3 - <<'PY'
import fnmatch, json, os, re, subprocess, time
from pathlib import Path
cfg = json.loads({encoded!r})
out = {{
  "processes": [], "log_exists": False, "log_size_bytes": 0, "log_age_seconds": None,
  "log_tail": [], "artifact_count": 0, "artifact_total_bytes": 0, "artifact_samples": [],
  "done_marker_exists": False, "host_load_1m": None, "host_mem_avail_gb": None
}}
if cfg["pid"] is not None or cfg["proc_regex"]:
    res = subprocess.run(["ps", "-eo", "pid=,stat=,pcpu=,rss=,args="], capture_output=True, text=True)
    rx = re.compile(cfg["proc_regex"]) if cfg["proc_regex"] else None
    for line in res.stdout.splitlines():
        parts = line.strip().split(None, 4)
        if len(parts) < 5: continue
        try:
            pid_i, st, cpu, rss, cmd = int(parts[0]), parts[1], float(parts[2]), int(parts[3]), parts[4]
        except ValueError: continue
        if pid_i == os.getpid() or "job_monitor_notify.py" in cmd: continue
        if (cfg["pid"] is not None and pid_i == cfg["pid"]) or (rx is not None and rx.search(cmd)):
            out["processes"].append({{"pid": pid_i, "stat": st, "cpu_pct": round(cpu, 1), "rss_gb": round(rss/(1024*1024), 3), "cmd": cmd[:180]}})
if cfg["log_path"]:
    lp = Path(cfg["log_path"]).expanduser()
    if lp.is_file():
        s = lp.stat()
        out["log_exists"] = True
        out["log_size_bytes"] = s.st_size
        out["log_age_seconds"] = round(max(0.0, time.time() - s.st_mtime), 1)
        lines = lp.read_text(encoding="utf-8", errors="replace").splitlines()
        out["log_tail"] = lines[-cfg["tail_lines"]:] if cfg["tail_lines"] > 0 else []
if cfg["artifact_dir"]:
    ad = Path(cfg["artifact_dir"]).expanduser()
    if ad.is_dir():
        hits = []
        for p in ad.rglob("*"):
            if p.is_file() and fnmatch.fnmatch(p.name, cfg["artifact_glob"]):
                sz = p.stat().st_size
                if sz >= cfg["min_artifact_bytes"]:
                    hits.append((sz, str(p.relative_to(ad))))
        hits.sort(key=lambda x: x[1])
        out["artifact_count"] = len(hits)
        out["artifact_total_bytes"] = sum(sz for sz, _ in hits)
        out["artifact_samples"] = [n for _, n in hits[-5:]]
if cfg["done_marker"]:
    out["done_marker_exists"] = Path(cfg["done_marker"]).expanduser().exists()
try:
    out["host_load_1m"] = round(os.getloadavg()[0], 2)
except OSError:
    pass
mi = Path("/proc/meminfo")
if mi.is_file():
    for ln in mi.read_text(errors="ignore").splitlines():
        if ln.startswith("MemAvailable:"):
            out["host_mem_avail_gb"] = round(int(ln.split()[1]) / (1024*1024), 2)
            break
print(json.dumps(out))
PY"""


def probe_remote_ssh(
    host: str,
    port: int,
    job_name: str,
    pid: int | None,
    proc_regex: str | None,
    log_path: str | None,
    tail_lines: int,
    artifact_dir: str | None,
    artifact_glob: str,
    min_artifact_bytes: int,
    done_marker: str | None,
    error_patterns: tuple[str, ...] = DEFAULT_ERROR_PATTERNS,
) -> ProbeSnapshot:
    snap = ProbeSnapshot(checked_at=utc_now_iso(), target=f"ssh:{host}", job_name=job_name, log_path=log_path)
    remote_script = build_remote_probe_script(
        pid=pid,
        proc_regex=proc_regex,
        log_path=log_path,
        tail_lines=tail_lines,
        artifact_dir=artifact_dir,
        artifact_glob=artifact_glob,
        min_artifact_bytes=min_artifact_bytes,
        done_marker=done_marker,
    )
    cmd = [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=15",
        "-p",
        str(port),
        host,
        "bash -lc " + shlex.quote(remote_script),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
    except Exception as exc:
        snap.probe_error = f"SSH execution error: {exc}"
        return snap

    if res.returncode != 0:
        snap.probe_error = f"SSH exit {res.returncode}: {(res.stderr or res.stdout).strip()[:240]}"
        return snap

    try:
        data = json.loads(res.stdout.strip())
    except Exception as exc:
        snap.probe_error = f"Malformed remote probe JSON: {exc}"
        return snap

    snap.processes = data.get("processes", [])
    if snap.processes:
        snap.max_proc_cpu_pct = max(p["cpu_pct"] for p in snap.processes)
        snap.total_proc_rss_gb = round(sum(p["rss_gb"] for p in snap.processes), 3)
    snap.log_exists = bool(data.get("log_exists"))
    snap.log_size_bytes = int(data.get("log_size_bytes", 0))
    snap.log_age_seconds = data.get("log_age_seconds")
    snap.log_tail = data.get("log_tail", [])
    snap.error_lines = match_error_lines(snap.log_tail, error_patterns)
    snap.artifact_count = int(data.get("artifact_count", 0))
    snap.artifact_total_bytes = int(data.get("artifact_total_bytes", 0))
    snap.artifact_samples = data.get("artifact_samples", [])
    snap.done_marker_exists = bool(data.get("done_marker_exists"))
    snap.host_load_1m = data.get("host_load_1m")
    snap.host_mem_avail_gb = data.get("host_mem_avail_gb")
    return snap


def evaluate_snapshot(
    snap: ProbeSnapshot,
    expected_artifacts: int | None = None,
    stall_minutes: float = 30.0,
    max_cpu_pct: float | None = None,
    max_ram_gb: float | None = None,
) -> Evaluation:
    if snap.probe_error:
        return Evaluation("PROBE_ERROR", f"[{snap.job_name}] Probe failed", [snap.probe_error])

    running = len(snap.processes) > 0
    paused_only = running and all("T" in str(p.get("stat", "")) for p in snap.processes)
    reasons: list[str] = []

    if snap.done_marker_exists:
        reasons.append("Completion marker file detected.")
        return Evaluation("COMPLETED", f"[{snap.job_name}] Job completed", reasons)

    if expected_artifacts is not None and snap.artifact_count >= expected_artifacts and not running:
        reasons.append(f"Verified artifacts reached target ({snap.artifact_count}/{expected_artifacts}).")
        return Evaluation("COMPLETED", f"[{snap.job_name}] All expected artifacts produced", reasons)

    if not running and snap.error_lines:
        reasons.append(f"No active process; {len(snap.error_lines)} error line(s) found in log tail.")
        return Evaluation("FAILED", f"[{snap.job_name}] Job stopped with errors", reasons)

    # Check shared-server resource guardrails while running
    over_cpu = max_cpu_pct is not None and snap.max_proc_cpu_pct > max_cpu_pct
    over_ram = max_ram_gb is not None and snap.total_proc_rss_gb > max_ram_gb
    if running and (over_cpu or over_ram):
        if over_cpu:
            reasons.append(f"CPU usage {snap.max_proc_cpu_pct:.1f}% exceeds cap {max_cpu_pct:.1f}%.")
        if over_ram:
            reasons.append(f"Total RSS {snap.total_proc_rss_gb:.2f} GB exceeds cap {max_ram_gb:.2f} GB.")
        return Evaluation("RESOURCE_WARN", f"[{snap.job_name}] Resource cap exceeded", reasons)

    if paused_only:
        reasons.append("All matched process(es) are stopped (SIGSTOP / state T).")
        return Evaluation("STALLED", f"[{snap.job_name}] Process paused (SIGSTOP)", reasons)

    if running and snap.log_exists and snap.log_age_seconds is not None and snap.log_age_seconds >= stall_minutes * 60:
        reasons.append(
            f"Process active ({len(snap.processes)} proc), but log unchanged for {snap.log_age_seconds/60:.1f} min (>= {stall_minutes} min)."
        )
        return Evaluation("STALLED", f"[{snap.job_name}] Log appears stalled", reasons)

    if running:
        reasons.append(
            f"{len(snap.processes)} process(es) active; max CPU={snap.max_proc_cpu_pct:.1f}%, total RSS={snap.total_proc_rss_gb:.2f} GB."
        )
        if expected_artifacts is not None:
            reasons.append(f"Verified artifacts: {snap.artifact_count}/{expected_artifacts}.")
        elif snap.artifact_count > 0:
            reasons.append(f"Verified artifacts: {snap.artifact_count}.")
        if snap.error_lines:
            reasons.append(f"Warning: {len(snap.error_lines)} error pattern(s) seen in recent log tail while still running.")
        return Evaluation("RUNNING", f"[{snap.job_name}] Running normally", reasons)

    # Not running, no done marker, no error lines
    if expected_artifacts is not None and snap.artifact_count < expected_artifacts:
        reasons.append(
            f"No active process and artifacts incomplete ({snap.artifact_count}/{expected_artifacts})."
        )
        return Evaluation("FAILED", f"[{snap.job_name}] Exited before reaching target artifacts", reasons)

    reasons.append("No active process matched; no completion marker or error lines detected.")
    return Evaluation("IDLE", f"[{snap.job_name}] Idle / no active process", reasons)


def format_report_text(snap: ProbeSnapshot, ev: Evaluation, expected_artifacts: int | None) -> str:
    lines = [
        f"[{ev.status}] {ev.summary}",
        f"Target: {snap.target} | Checked: {snap.checked_at}",
    ]
    for r in ev.reasons:
        lines.append(f"- {r}")
    if snap.processes:
        pids = ", ".join(f"{p['pid']}({p['stat']}, CPU {p['cpu_pct']}%, RSS {p['rss_gb']}GB)" for p in snap.processes[:6])
        lines.append(f"- Processes: {pids}")
    if snap.log_path:
        if snap.log_exists:
            age_min = f"{snap.log_age_seconds/60:.1f}m ago" if snap.log_age_seconds is not None else "unknown"
            lines.append(f"- Log: {snap.log_path} ({snap.log_size_bytes} bytes, updated {age_min})")
        else:
            lines.append(f"- Log: {snap.log_path} (not found)")
    if expected_artifacts is not None or snap.artifact_count > 0:
        target_s = f"/{expected_artifacts}" if expected_artifacts is not None else ""
        size_mb = snap.artifact_total_bytes / (1024 * 1024)
        lines.append(f"- Verified artifacts: {snap.artifact_count}{target_s} ({size_mb:.2f} MB)")
        if snap.artifact_samples:
            lines.append(f"- Latest files: {', '.join(snap.artifact_samples[-3:])}")
    if snap.host_load_1m is not None or snap.host_mem_avail_gb is not None:
        lines.append(f"- Host: load1m={snap.host_load_1m}, mem_avail={snap.host_mem_avail_gb} GB")
    if snap.error_lines:
        lines.append("- Recent error lines:")
        for el in snap.error_lines[-3:]:
            lines.append(f"  > {el}")
    return "\n".join(lines)


def build_webhook_payload(provider: str, title: str, text: str, status: str) -> tuple[bytes, dict[str, str]]:
    p = provider.lower()
    if p == "feishu":
        body = {"msg_type": "text", "content": {"text": text}}
    elif p == "dingtalk":
        body = {"msgtype": "text", "text": {"content": text}}
    elif p == "wecom":
        body = {"msgtype": "text", "text": {"content": text}}
    elif p == "slack":
        body = {"text": text}
    elif p == "discord":
        body = {"content": text[:1950]}
    elif p == "ntfy":
        return text.encode("utf-8"), {"Content-Type": "text/plain; charset=utf-8", "Title": title}
    else:  # generic JSON
        body = {"title": title, "status": status, "message": text}
    return json.dumps(body, ensure_ascii=False).encode("utf-8"), {"Content-Type": "application/json; charset=utf-8"}


def send_webhook(url: str, provider: str, title: str, text: str, status: str, timeout: float = 15.0) -> tuple[int, str]:
    data, headers = build_webhook_payload(provider, title, text, status)
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    # Bypass system HTTP proxies for loopback URLs (avoids Windows local-proxy 502/hang)
    host_l = (urllib.parse.urlparse(url).hostname or "").lower()
    if host_l in ("127.0.0.1", "localhost", "::1"):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        cm = opener.open(req, timeout=timeout)
    else:
        cm = urllib.request.urlopen(req, timeout=timeout)
    with cm as resp:
        resp_body = resp.read().decode("utf-8", errors="replace")[:300]
        return resp.status, resp_body


def should_notify(
    state_file: Path | None,
    ev: Evaluation,
    snap: ProbeSnapshot,
    always_notify: bool,
) -> tuple[bool, str]:
    if always_notify:
        return True, "always-notify enabled"
    critical = ev.status in ("COMPLETED", "FAILED", "RESOURCE_WARN", "STALLED", "PROBE_ERROR")
    prev: dict[str, Any] = {}
    if state_file and state_file.is_file():
        try:
            prev = json.loads(state_file.read_text(encoding="utf-8"))
        except Exception:
            prev = {}

    prev_status = prev.get("status")
    prev_artifacts = prev.get("artifact_count")
    if not prev:
        return True, "initial status snapshot"
    if ev.status != prev_status:
        return True, f"status changed ({prev_status} -> {ev.status})"
    if snap.artifact_count != prev_artifacts:
        return True, f"verified artifact count changed ({prev_artifacts} -> {snap.artifact_count})"
    if critical and prev.get("last_notified_status") != ev.status:
        return True, f"new alert status ({ev.status})"
    return False, "unchanged (suppressed to avoid spam)"


def save_state(state_file: Path | None, ev: Evaluation, snap: ProbeSnapshot, notified: bool) -> None:
    if not state_file:
        return
    state_file.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "updated_at": snap.checked_at,
        "status": ev.status,
        "artifact_count": snap.artifact_count,
        "log_size_bytes": snap.log_size_bytes,
        "process_count": len(snap.processes),
        "last_notified_status": ev.status if notified else None,
    }
    if not notified and state_file.is_file():
        try:
            old = json.loads(state_file.read_text(encoding="utf-8"))
            record["last_notified_status"] = old.get("last_notified_status")
        except Exception:
            pass
    state_file.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")


def run_once(args: argparse.Namespace) -> int:
    if args.host:
        snap = probe_remote_ssh(
            host=args.host,
            port=args.port,
            job_name=args.job_name,
            pid=args.pid,
            proc_regex=args.proc_regex,
            log_path=args.log,
            tail_lines=args.tail_lines,
            artifact_dir=args.artifact_dir,
            artifact_glob=args.artifact_glob,
            min_artifact_bytes=args.min_artifact_bytes,
            done_marker=args.done_marker,
        )
    else:
        snap = probe_local(
            job_name=args.job_name,
            pid=args.pid,
            proc_regex=args.proc_regex,
            log_path=args.log,
            tail_lines=args.tail_lines,
            artifact_dir=args.artifact_dir,
            artifact_glob=args.artifact_glob,
            min_artifact_bytes=args.min_artifact_bytes,
            done_marker=args.done_marker,
        )

    ev = evaluate_snapshot(
        snap,
        expected_artifacts=args.expected_artifacts,
        stall_minutes=args.stall_minutes,
        max_cpu_pct=args.max_cpu_pct,
        max_ram_gb=args.max_ram_gb,
    )
    report = format_report_text(snap, ev, args.expected_artifacts)
    print(report, flush=True)

    state_file = Path(args.state_file).expanduser() if args.state_file else None
    need_notify, reason = should_notify(state_file, ev, snap, args.always_notify)
    webhook_url = args.webhook_url or os.environ.get("MONITOR_WEBHOOK_URL", "").strip()
    notified = False

    if need_notify and (webhook_url or args.dry_run_notify):
        title = f"[{ev.status}] {args.job_name}"
        if args.dry_run_notify:
            payload_bytes, headers = build_webhook_payload(args.webhook_provider, title, report, ev.status)
            print(f"\n[DRY-RUN NOTIFY] reason={reason} provider={args.webhook_provider} headers={headers}")
            print(payload_bytes.decode("utf-8", errors="replace"), flush=True)
            notified = True
        else:
            try:
                code, body = send_webhook(webhook_url, args.webhook_provider, title, report, ev.status)
                print(f"[NOTIFY OK] reason={reason} http={code} resp={body}", flush=True)
                notified = True
            except urllib.error.URLError as exc:
                print(f"[NOTIFY ERR] {exc}", file=sys.stderr, flush=True)
    else:
        print(f"[NOTIFY SKIP] {reason}", flush=True)

    save_state(state_file, ev, snap, notified)
    return 0 if ev.status in ("RUNNING", "COMPLETED", "IDLE") else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Zero-dependency Linux lab-server job monitor & webhook notifier.")
    p.add_argument("--job-name", required=True, help="Human-readable job label")
    p.add_argument("--host", default=None, help="Optional SSH alias for remote probing (omit to inspect local host)")
    p.add_argument("--port", type=int, default=int(os.environ.get("REMOTE_R_PORT", "22")), help="SSH port")

    p.add_argument("--pid", type=int, default=None, help="Specific process PID to monitor")
    p.add_argument("--proc-regex", default=None, help="Regex matching process command line (e.g. 'Rscript.*02_run\\.R')")
    p.add_argument("--log", default=None, help="Job log file path to inspect for freshness and error lines")
    p.add_argument("--tail-lines", type=int, default=80, help="Trailing log lines scanned for errors")

    p.add_argument("--artifact-dir", default=None, help="Directory scanned for verified non-empty output artifacts")
    p.add_argument("--artifact-glob", default="*", help="Glob pattern for valid artifacts (e.g. '*.loom', '*.rds')")
    p.add_argument("--min-artifact-bytes", type=int, default=1, help="Minimum file size in bytes to count an artifact")
    p.add_argument("--expected-artifacts", type=int, default=None, help="Expected number of valid output artifacts")
    p.add_argument("--done-marker", default=None, help="Optional completion sentinel file path (e.g. logs/DONE)")

    p.add_argument("--stall-minutes", type=float, default=30.0, help="Minutes without log updates before flagging STALLED")
    p.add_argument("--max-cpu-pct", type=float, default=None, help="Alert threshold for single-process CPU%% (e.g. 600 for 6 cores)")
    p.add_argument("--max-ram-gb", type=float, default=None, help="Alert threshold for total matched RSS in GB (e.g. 150)")

    p.add_argument("--webhook-url", default=None, help="Webhook URL (prefer env MONITOR_WEBHOOK_URL)")
    p.add_argument(
        "--webhook-provider",
        choices=["generic", "feishu", "dingtalk", "wecom", "slack", "discord", "ntfy"],
        default=os.environ.get("MONITOR_WEBHOOK_PROVIDER", "generic"),
        help="Webhook payload format (default: generic or MONITOR_WEBHOOK_PROVIDER)",
    )
    p.add_argument("--state-file", default=None, help="JSON file storing previous state to suppress duplicate alerts")
    p.add_argument("--always-notify", action="store_true", help="Send webhook on every run even if unchanged")
    p.add_argument("--dry-run-notify", action="store_true", help="Print formatted webhook payload without sending HTTP")
    p.add_argument("--interval", type=int, default=0, help="Optional loop interval in seconds (0 = run once for cron)")
    return p


def main() -> int:
    args = build_parser().parse_args()
    if args.interval <= 0:
        return run_once(args)
    try:
        while True:
            run_once(args)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
