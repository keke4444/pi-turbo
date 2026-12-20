#!/usr/bin/env python3
"""pi-turbo installer / uninstaller for the Pi coding agent.

What it does (all reversible):
  1. Slims Pi's skills index: scans the currently configured skill roots
     (settings.json "skills"), keeps a curated core set (~30 skills), links
     them into <agent-dir>/skills-curated and points settings.json "skills"
     at it. Pi's system prompt shrinks by ~180 KB per request.
  2. Installs the pi-turbo extension to <agent-dir>/extensions/pi-turbo/index.js
     (system-prompt efficiency section + per-tool-result nudges).
  3. Writes default config <agent-dir>/pi-turbo.json (if absent).

Usage:
  python apply.py                     # apply (default: curated core skills)
  python apply.py --dry-run
  python apply.py --skills-mode none  # disable all skills
  python apply.py --skills-mode keep  # keep existing skills untouched
  python apply.py --uninstall         # restore settings + remove files
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXT_SRC = HERE / "extension" / "pi-turbo" / "index.js"
STAMP = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
STATE_FILE = "pi-turbo-state.json"

# Curated core skills kept by default (must exist in the configured roots).
CORE_SKILLS = [
    # ctf/
    "ctf-main", "ctf-web", "ctf-pentest", "ctf-crypto", "ctf-reverse", "ctf-pwn",
    "ctf-misc", "ctf-forensics", "ctf-osint", "ctf-writeup", "solve-challenge",
    "rapid-checklist", "stagnation-recovery",
    # reverse/
    "reverse-engineering", "ida-reverse", "pwn-chain",
    # hack-skills/
    "sqli-sql-injection", "xss-cross-site-scripting", "ssrf-server-side-request-forgery",
    "idor-broken-object-authorization", "file-access-vuln", "upload-insecure-files",
    "api-sec", "jwt-oauth-token-attacks", "linux-privilege-escalation",
    "binary-protection-bypass", "stack-overflow-and-rop", "rsa-attack-techniques",
    "steganography-techniques", "traffic-analysis-pcap", "symbolic-execution-tools",
    # shared/ (extracted from keeygeen-workbench)
    "verification-ledger", "knowledge-retrieval",
]

DEFAULT_EXT_CONFIG = {
    "systemSection": True,
    "budget": 20,
    "duplicateGuard": True,
    "errorGuard": True,
    "probeGuard": True,
    "commandShapeGuard": True,
    "searchGuard": True,
    "bloatGuard": True,
    "stallGuard": True,
    "strictDuplicateBlock": False,
}


def info(msg: str) -> None:
    print(f"[pi-turbo] {msg}")


def warn(msg: str) -> None:
    print(f"[pi-turbo] WARN: {msg}", file=sys.stderr)


def find_agent_dir(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("PI_CODING_AGENT_DIR")
    if env:
        return Path(env).expanduser().resolve()
    return (Path.home() / ".pi" / "agent").resolve()


def parse_frontmatter(text: str) -> dict:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    fm = text[3:end]
    out = {}
    for line in fm.splitlines():
        m = re.match(r"^\s*([A-Za-z0-9_-]+)\s*:\s*(.*?)\s*$", line)
        if m:
            v = m.group(2).strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            out[m.group(1)] = v
    return out


def scan_skills(roots: list[str], exclude_dir: str | None = None) -> dict[str, Path]:
    found: dict[str, Path] = {}
    excl = os.path.realpath(exclude_dir).lower() if exclude_dir else None
    for root in roots or []:
        if not root:
            continue
        p = Path(os.path.expanduser(str(root)))
        if not p.exists():
            continue
        if p.is_file() and p.name.lower() == "skill.md":
            candidates = [p]
        else:
            candidates = list(p.rglob("SKILL.md"))
        for md in candidates:
            try:
                real_dir = Path(os.path.realpath(str(md.parent)))
            except OSError:
                continue
            if excl and str(real_dir).lower().startswith(excl):
                # skip links that point back into our own curated dir
                continue
            try:
                head = md.read_text(encoding="utf-8", errors="replace")[:4000]
            except OSError:
                continue
            fm = parse_frontmatter(head)
            name = fm.get("name") or md.parent.name
            if name and name not in found:
                found[name] = real_dir
    return found


def remove_link_or_dir(p: Path) -> None:
    if not p.exists() and not p.is_symlink():
        return
    if os.name == "nt":
        # junctions must be removed without touching the target
        subprocess.run(["cmd", "/c", "rmdir", str(p)], capture_output=True)
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)
    else:
        if p.is_symlink():
            p.unlink()
        else:
            shutil.rmtree(p, ignore_errors=True)


def make_link(src: Path, dst: Path, dry_run: bool) -> bool:
    if dry_run:
        return True
    if os.name == "nt":
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(dst), str(src)], capture_output=True, text=True)
        return r.returncode == 0
    try:
        os.symlink(src, dst, target_is_directory=True)
        return True
    except OSError:
        shutil.copytree(src, dst)
        return True


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def apply(args) -> int:
    agent = find_agent_dir(args.agent_dir)
    info(f"agent dir: {agent}")
    if not agent.is_dir():
        warn(f"agent dir not found: {agent}")
        return 1
    if args.dry_run:
        info("DRY RUN: no files will be modified")
    state_path = agent / STATE_FILE
    state = load_json(state_path, {})

    # 1) extension
    ext_dir = agent / "extensions" / "pi-turbo"
    ext_dst = ext_dir / "index.js"
    if args.dry_run:
        info(f"would install extension -> {ext_dst}")
    else:
        if not EXT_SRC.is_file():
            warn(f"extension source missing: {EXT_SRC}")
            return 1
        ext_dir.mkdir(parents=True, exist_ok=True)
        if ext_dst.exists() and ext_dst.read_bytes() != EXT_SRC.read_bytes():
            shutil.copy2(ext_dst, ext_dst.with_name(f"index.js.bak.{STAMP}"))
        shutil.copy2(EXT_SRC, ext_dst)
        info(f"extension installed: {ext_dst}")

    # 2) config defaults
    cfg_path = agent / "pi-turbo.json"
    if not cfg_path.exists():
        if args.dry_run:
            info(f"would write config -> {cfg_path}")
        else:
            save_json(cfg_path, DEFAULT_EXT_CONFIG)
            info(f"config written: {cfg_path}")
    else:
        cfg = load_json(cfg_path, {})
        missing = {k: v for k, v in DEFAULT_EXT_CONFIG.items() if k not in cfg}
        if missing and not args.dry_run:
            cfg.update(missing)
            save_json(cfg_path, cfg)
            info(f"config updated with new defaults: {', '.join(missing)}")
        else:
            info(f"config exists: {cfg_path}")

    # 3) skills diet
    settings_path = agent / "settings.json"
    settings = load_json(settings_path, {})
    old_skills = settings.get("skills") if isinstance(settings.get("skills"), list) else []
    mode = args.skills_mode
    if mode == "keep":
        info("skills mode=keep: skills list untouched")
    elif mode == "none":
        if not args.dry_run:
            backup = settings_path.with_name(f"settings.json.bak.pi-turbo-{STAMP}")
            if settings_path.exists():
                shutil.copy2(settings_path, backup)
                info(f"settings backup: {backup}")
            settings["skills"] = []
            save_json(settings_path, settings)
            state["old_skills"] = old_skills
            state["curated_dir"] = None
            save_json(state_path, state)
        info("skills mode=none: settings.json skills -> []")
    else:  # core
        curated_dir = agent / "skills-curated"
        # Re-apply must scan the ORIGINAL roots (state), never the curated dir.
        base_roots = [r for r in (state.get("old_skills") or []) if r] or old_skills
        if not base_roots:
            base_roots = old_skills
        found = scan_skills(base_roots, exclude_dir=str(curated_dir))
        info(f"scanned {len(found)} skills from {len(base_roots)} configured roots")
        picked, missing = [], []
        for name in CORE_SKILLS:
            if name in found:
                picked.append((name, found[name]))
            else:
                missing.append(name)
        if missing:
            warn(f"skills not found in configured roots (skipped): {', '.join(missing)}")
        if not picked:
            warn("no curated skills found; leaving settings.json skills untouched")
        elif args.dry_run:
            info(f"would create curated dir {curated_dir} with {len(picked)} skill links")
            info(f"would set settings.json skills = [{curated_dir}]")
        else:
            if settings_path.exists():
                backup = settings_path.with_name(f"settings.json.bak.pi-turbo-{STAMP}")
                shutil.copy2(settings_path, backup)
                info(f"settings backup: {backup}")
            if not state.get("old_skills"):
                state["old_skills"] = old_skills
            remove_link_or_dir(curated_dir)
            curated_dir.mkdir(parents=True, exist_ok=True)
            made = 0
            for name, src in picked:
                dst = curated_dir / name
                if make_link(src, dst, False):
                    made += 1
                else:
                    warn(f"failed to link skill {name} ({src})")
            settings["skills"] = [str(curated_dir)]
            save_json(settings_path, settings)
            state["curated_dir"] = str(curated_dir)
            state["picked"] = [n for n, _ in picked]
            state["installed_at"] = _dt.datetime.now().isoformat(timespec="seconds")
            save_json(state_path, state)
            info(f"curated skills dir: {curated_dir} ({made} links)")
            info(f"settings.json skills -> [{curated_dir}]")

    print()
    info("done. New Pi sessions will use the trimmed prompt + pi-turbo extension.")
    info("verify:  python benchmark/measure_prompt.py   (or: pi -p 'Reply OK')")
    return 0


def uninstall(args) -> int:
    agent = find_agent_dir(args.agent_dir)
    info(f"agent dir: {agent}")
    state = load_json(agent / STATE_FILE, {})
    if args.dry_run:
        info("DRY RUN: no files will be modified")

    ext_dir = agent / "extensions" / "pi-turbo"
    if not args.dry_run:
        if ext_dir.exists():
            shutil.rmtree(ext_dir, ignore_errors=True)
            info(f"removed extension dir: {ext_dir}")
    else:
        info(f"would remove {ext_dir}")

    curated = state.get("curated_dir")
    if curated and Path(curated).exists():
        if args.dry_run:
            info(f"would remove curated dir {curated}")
        else:
            remove_link_or_dir(Path(curated))
            info(f"removed curated dir: {curated}")

    # restore skills from the newest pi-turbo settings backup if present
    backups = sorted(agent.glob("settings.json.bak.pi-turbo-*"), key=lambda p: p.stat().st_mtime)
    settings_path = agent / "settings.json"
    if backups and not args.dry_run:
        shutil.copy2(backups[-1], settings_path)
        info(f"settings.json restored from {backups[-1].name}")
    elif "old_skills" in state and not args.dry_run:
        settings = load_json(settings_path, {})
        settings["skills"] = state["old_skills"]
        save_json(settings_path, settings)
        info("settings.json skills restored from state file")
    else:
        info("no backup/state found; skills left as-is")

    if not args.dry_run:
        state_path = agent / STATE_FILE
        if state_path.exists():
            state_path.unlink()
        cfg_path = agent / "pi-turbo.json"
        if cfg_path.exists():
            cfg_path.unlink()
        info("uninstall complete.")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="pi-turbo installer for Pi coding agent")
    ap.add_argument("--agent-dir", help="Pi agent dir (default: %PI_CODING_AGENT_DIR% or ~/.pi/agent)")
    ap.add_argument("--skills-mode", choices=["core", "none", "keep"], default="core",
                    help="core: curated ~31 skills (default); none: disable skills; keep: leave settings.skills")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--uninstall", action="store_true")
    args = ap.parse_args(argv)
    return uninstall(args) if args.uninstall else apply(args)


if __name__ == "__main__":
    sys.exit(main())
