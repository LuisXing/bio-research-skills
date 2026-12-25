#!/usr/bin/env python3
"""Static self-audit for bioinformatics R scripts before delivery."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


CHECKS = [
    (
        "NAMESPACE_MASKING",
        "WARN",
        re.compile(r"(?<![A-Za-z0-9_:.])(select|filter|rename|slice|lag)\s*\("),
        "Unqualified verb prone to Bioconductor/stats masking; prefer dplyr::<verb>() or stats::filter().",
    ),
    (
        "DEPRECATED_SEURAT_SLOT",
        "WARN",
        re.compile(r"\b(GetAssayData|SetAssayData|LayerData)\s*\([^)]*\bslot\s*="),
        "Deprecated `slot =` argument detected; in Seurat v5 prefer `layer =`.",
    ),
    (
        "SINGLE_BRACKET_DYNAMIC_COL",
        "WARN",
        re.compile(r"\b[A-Za-z_][A-Za-z0-9_.]*\[\s*[A-Za-z_][A-Za-z0-9_.]*\s*\]\s*<-"),
        "Possible single-bracket dynamic column assignment; verify if double brackets `obj[[col]] <- val` are required.",
    ),
    (
        "HARDCODED_USER_PATH",
        "INFO",
        re.compile(r"""(['"])([A-Za-z]:[/\\]Users[/\\]|/Users/|/home/[A-Za-z0-9_.-]+/)"""),
        "Hardcoded user home path detected; parameterize via CLI args or config before sharing.",
    ),
    (
        "READ_EXCEL_ON_XLS",
        "INFO",
        re.compile(r"\bread_excel\s*\([^)]*\.xls['\"]"),
        "Reading `.xls` via read_excel: confirm file is binary Excel and not a vendor TSV with `.xls` suffix.",
    ),
]

STOCHASTIC_RE = re.compile(
    r"\b(RunUMAP|RunTSNE|FindClusters|scDblFinder|DoubletFinder|sample|kmeans|rnorm|runif)\s*\("
)
SEED_RE = re.compile(r"\bset\.seed\s*\(")
SESSION_RE = re.compile(r"\bsessionInfo\s*\(")


def strip_comment(line: str) -> str:
    """Strip trailing R comments outside quotes (simple heuristic)."""
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            return line[:idx]
    return line


def audit_file(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    findings: list[dict] = []

    code_only_lines = [strip_comment(ln) for ln in lines]
    code_blob = "\n".join(code_only_lines)

    for lineno, code in enumerate(code_only_lines, start=1):
        if not code.strip():
            continue
        for rule_id, severity, pattern, msg in CHECKS:
            if pattern.search(code):
                findings.append(
                    {
                        "file": str(path),
                        "line": lineno,
                        "severity": severity,
                        "rule": rule_id,
                        "message": msg,
                        "snippet": lines[lineno - 1].strip()[:120],
                    }
                )

    if STOCHASTIC_RE.search(code_blob) and not SEED_RE.search(code_blob):
        findings.append(
            {
                "file": str(path),
                "line": 1,
                "severity": "WARN",
                "rule": "MISSING_SET_SEED",
                "message": "Stochastic function detected without `set.seed(...)` for reproducibility.",
                "snippet": "",
            }
        )

    if not SESSION_RE.search(code_blob):
        findings.append(
            {
                "file": str(path),
                "line": len(lines),
                "severity": "INFO",
                "rule": "MISSING_SESSION_INFO",
                "message": "No `sessionInfo()` call found; add it to execution logs for provenance.",
                "snippet": "",
            }
        )

    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", help="R scripts or directories to audit")
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any WARN is found")
    args = parser.parse_args()

    targets: list[Path] = []
    for raw in args.paths:
        p = Path(raw)
        if p.is_dir():
            targets.extend(sorted(p.rglob("*.R")))
        elif p.is_file():
            targets.append(p)
        else:
            print(f"Path not found: {p}", file=sys.stderr)
            return 2

    all_findings: list[dict] = []
    for t in targets:
        all_findings.extend(audit_file(t))

    if not all_findings:
        print(f"PASS: audited {len(targets)} R script(s) with 0 findings.")
        return 0

    warn_count = sum(1 for f in all_findings if f["severity"] == "WARN")
    for f in all_findings:
        loc = f"{f['file']}:{f['line']}"
        print(f"[{f['severity']}] {f['rule']} @ {loc} — {f['message']}")
        if f["snippet"]:
            print(f"    {f['snippet']}")
    print(f"\nSummary: {len(targets)} file(s), {len(all_findings)} finding(s) ({warn_count} WARN).")
    return 1 if (args.strict and warn_count > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
