"""Offline unit tests for job_monitor_notify.py (no remote server or external network required)."""
from __future__ import annotations

import http.server
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path

import job_monitor_notify as mon


class JobMonitorNotifyTests(unittest.TestCase):
    def test_status_transitions_and_verified_artifacts(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            log_file = root / "run.log"
            log_file.write_text("Step 1 OK\nStep 2 running\n", encoding="utf-8")
            art_dir = root / "out"
            art_dir.mkdir()
            # Empty folder and 0-byte stub must NOT count as verified artifacts
            (art_dir / "subdir_only").mkdir()
            (art_dir / "broken.loom").write_bytes(b"")
            (art_dir / "sample1.loom").write_bytes(b"REAL_LOOM_CONTENT")

            snap = mon.probe_local(
                job_name="velocity-job",
                pid=None,
                proc_regex=None,
                log_path=str(log_file),
                tail_lines=50,
                artifact_dir=str(art_dir),
                artifact_glob="*.loom",
                min_artifact_bytes=10,
                done_marker=str(root / "DONE"),
            )
            self.assertEqual(snap.artifact_count, 1)
            self.assertEqual(snap.artifact_samples, ["sample1.loom"])

            # Simulate active running process -> RUNNING
            snap.processes = [{"pid": 1234, "stat": "R", "cpu_pct": 250.0, "rss_gb": 12.5, "cmd": "Rscript run.R"}]
            snap.max_proc_cpu_pct = 250.0
            snap.total_proc_rss_gb = 12.5
            ev = mon.evaluate_snapshot(snap, expected_artifacts=2, stall_minutes=30, max_cpu_pct=600, max_ram_gb=150)
            self.assertEqual(ev.status, "RUNNING")

            # Exceed RAM cap -> RESOURCE_WARN
            snap.total_proc_rss_gb = 165.0
            ev_warn = mon.evaluate_snapshot(snap, expected_artifacts=2, max_cpu_pct=600, max_ram_gb=150)
            self.assertEqual(ev_warn.status, "RESOURCE_WARN")

            # Reset RAM, age log past stall threshold -> STALLED
            snap.total_proc_rss_gb = 12.5
            snap.log_age_seconds = 3600.0
            ev_stall = mon.evaluate_snapshot(snap, expected_artifacts=2, stall_minutes=30)
            self.assertEqual(ev_stall.status, "STALLED")

            # Process stopped with SIGSTOP (state T) -> STALLED
            snap.log_age_seconds = 10.0
            snap.processes[0]["stat"] = "Tl"
            ev_sigstop = mon.evaluate_snapshot(snap, expected_artifacts=2, stall_minutes=30)
            self.assertEqual(ev_sigstop.status, "STALLED")

            # Process gone with error in log -> FAILED
            log_file.write_text("Step 2\nError in solve(): Cannot allocate memory\nExecution halted\n", encoding="utf-8")
            snap_fail = mon.probe_local(
                job_name="velocity-job",
                pid=None,
                proc_regex=None,
                log_path=str(log_file),
                tail_lines=50,
                artifact_dir=str(art_dir),
                artifact_glob="*.loom",
                min_artifact_bytes=10,
                done_marker=str(root / "DONE"),
            )
            ev_fail = mon.evaluate_snapshot(snap_fail, expected_artifacts=2)
            self.assertEqual(ev_fail.status, "FAILED")
            self.assertGreaterEqual(len(snap_fail.error_lines), 2)

            # Done marker exists -> COMPLETED
            (root / "DONE").write_text("ok", encoding="utf-8")
            snap_done = mon.probe_local(
                job_name="velocity-job",
                pid=None,
                proc_regex=None,
                log_path=str(log_file),
                tail_lines=50,
                artifact_dir=str(art_dir),
                artifact_glob="*.loom",
                min_artifact_bytes=10,
                done_marker=str(root / "DONE"),
            )
            ev_done = mon.evaluate_snapshot(snap_done, expected_artifacts=2)
            self.assertEqual(ev_done.status, "COMPLETED")

    def test_state_dedup_and_webhook_delivery(self):
        received: list[tuple[str, bytes]] = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                received.append((self.headers.get("Content-Type", ""), body))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"ok":true}')

            def log_message(self, format, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                state_path = Path(td) / "state.json"
                snap = mon.ProbeSnapshot(checked_at="2026-01-01T00:00:00Z", target="local", job_name="demo", artifact_count=1)
                ev = mon.Evaluation("RUNNING", "[demo] Running normally", ["1 proc active"])

                # First snapshot notifies
                need1, _ = mon.should_notify(state_path, ev, snap, always_notify=False)
                self.assertTrue(need1)
                mon.save_state(state_path, ev, snap, notified=True)

                # Identical second snapshot is suppressed
                need2, _ = mon.should_notify(state_path, ev, snap, always_notify=False)
                self.assertFalse(need2)

                # Artifact progress triggers notification
                snap.artifact_count = 2
                need3, _ = mon.should_notify(state_path, ev, snap, always_notify=False)
                self.assertTrue(need3)

                # Send real Feishu + Slack + generic webhook payloads to loopback server
                for prov in ("feishu", "slack", "generic"):
                    code, resp = mon.send_webhook(
                        f"http://127.0.0.1:{port}/hook",
                        prov,
                        "[RUNNING] demo",
                        "Job progressed to 2 artifacts",
                        "RUNNING",
                    )
                    self.assertEqual(code, 200)
                    self.assertIn("ok", resp)

                self.assertEqual(len(received), 3)
                feishu_json = json.loads(received[0][1].decode("utf-8"))
                self.assertEqual(feishu_json["msg_type"], "text")
                self.assertIn("2 artifacts", feishu_json["content"]["text"])
        finally:
            server.shutdown()
            server.server_close()
            t.join(timeout=2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
