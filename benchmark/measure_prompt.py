#!/usr/bin/env python3
"""Measure the system-prompt size of a Pi session.

Without arguments it runs a tiny Pi prompt in a temporary session directory and
inspects the saved session's system message sections. With --jsonl it analyzes
an existing Pi session file (no API call).

Example:
  python benchmark/measure_prompt.py
  python benchmark/measure_prompt.py --jsonl C:/Users/q/.pi/agent/sessions/...jsonl
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def find_pi() -> list[str] | None:
    cands = []
    for name in ("pi.cmd", "pi.exe", "pi"):
        w = shutil.which(name)
        if w:
            cands.append([w])
    here = Path(__file__).resolve().parent
    # pi-turbo repo may sit next to the pi install; also look at common global dirs
    for p in [
        Path(os.environ.get("APPDATA", "")) / "npm" / "pi.cmd",
        Path(r"D:\tools\nodejs\pi.cmd"),
        Path.home() / ".local" / "bin" / "pi",
    ]:
        if p.is_file():
            cands.append([str(p)])
    return cands[0] if cands else None


def analyze(jsonl: Path) -> dict:
    rows = []
    with open(jsonl, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
    sysm = None
    for r in rows:
        if r.get("type") == "message" and (r.get("message") or {}).get("role") == "system":
            sysm = r["message"]
            break
    out = {"jsonl": str(jsonl), "sections": {}, "total_chars": 0}
    if not sysm:
        return out
    sec = sysm.get("sections") or {}
    if isinstance(sec, dict) and sec:
        for k, v in sec.items():
            n = len(v) if isinstance(v, str) else len(json.dumps(v, ensure_ascii=False))
            out["sections"][k] = n
        out["total_chars"] = sum(out["sections"].values())
    else:
        c = sysm.get("content") or ""
        out["sections"]["content"] = len(c)
        out["total_chars"] = len(c)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jsonl")
    ap.add_argument("--pi", help="path to pi.cmd/pi executable or node CLI command prefix")
    args = ap.parse_args()
    if not args.jsonl:
        cmd = [args.pi] if args.pi else find_pi()
        if not cmd:
            print("pi executable not found; pass --pi or --jsonl", file=sys.stderr)
            return 1
        tmp = tempfile.mkdtemp(prefix="pi_turbo_measure_")
        try:
            full = list(cmd) + ["-p", "--session-dir", tmp, "Reply with exactly OK"]
            r = subprocess.run(full, capture_output=True, timeout=300, text=True, encoding="utf-8", errors="replace")
            files = glob.glob(os.path.join(tmp, "**", "*.jsonl"), recursive=True)
            if not files:
                print("no session file produced. stdout/stderr:", (r.stdout or "")[-300:], (r.stderr or "")[-300:], file=sys.stderr)
                return 1
            files.sort(key=os.path.getmtime)
            args.jsonl = files[-1]
        finally:
            pass
    res = analyze(Path(args.jsonl))
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if res["sections"]:
        print("\nsection sizes (chars) sorted:")
        for k, v in sorted(res["sections"].items(), key=lambda kv: -kv[1]):
            print(f"  {k:<16} {v:>8}")
        print(f"  {'TOTAL':<16} {res['total_chars']:>8}  (~{res['total_chars'] // 4} tokens)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
