#!/usr/bin/env python3
"""codex-turbo installer for Codex CLI (stdlib only).

What it does (all reversible with --uninstall):
  1. Builds codex-turbo-instructions.md = original purge/model instructions + codex protocol,
     and points config.toml `model_instructions_file` at it.
  2. Trims prompt bloat from config.toml without touching keeygeen-workbench:
     removes [plugins.*], [marketplaces.*] and NON-workbench [mcp_servers.*] tables
     (workbench servers whose name starts with "purge" are kept; --keep-mcp keeps all).
     The workbench orchestration block in ~/.codex/AGENTS.md is kept by default;
     --trim-agents opts into stripping it.
  3. Writes backups + codex-turbo-state.json; --uninstall restores everything.

Usage:
  python apply_codex.py [--dry-run] [--codex-home PATH] [--keep-mcp] [--trim-agents]
  python apply_codex.py --uninstall [--codex-home PATH]
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTOCOL_FILE = HERE / "codex" / "protocol.md"
STATE_FILE = "codex-turbo-state.json"
INSTR_FILE = "codex-turbo-instructions.md"
PROTO_FILE = "codex-turbo-protocol.md"
STAMP = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")

AGENTS_BLOCK_RE = re.compile(
    r"\n?<!--\s*purge-orchestration:begin\s*-->.*?<!--\s*purge-orchestration:end\s*-->\n?",
    re.S,
)
PLUGIN_TABLE_RE = re.compile(r"^\[\s*(plugins|marketplaces)(\..*)?\s*\]\s*$")
MCP_TABLE_RE = re.compile(r"^\[\s*mcp_servers\.([^\].]+?)(?:\..*)?\s*\]\s*$")
ANY_TABLE_RE = re.compile(r"^\s*\[")
# keeygeen-workbench MCP servers: keep them by default (the workbench is the core project).
WORKBENCH_MCP_PREFIX = "purge"


def info(msg: str) -> None:
    print(f"[codex-turbo] {msg}")


def warn(msg: str) -> None:
    print(f"[codex-turbo] WARN: {msg}", file=sys.stderr)


def find_codex_home(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("CODEX_HOME")
    if env:
        return Path(env).expanduser().resolve()
    return (Path.home() / ".codex").resolve()


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def _is_workbench_mcp(header: str) -> bool:
    m = MCP_TABLE_RE.match(header)
    if not m:
        return False
    name = m.group(1).strip().strip('"').strip("'")
    return name.lower().startswith(WORKBENCH_MCP_PREFIX)


def strip_mcp_plugins(cfg_text: str) -> str:
    """Drop plugins/marketplaces tables and non-workbench mcp_servers tables.

    Workbench MCP servers (names starting with "purge", e.g. purge, purge-orchestration)
    are preserved so keeygeen-workbench keeps working.
    """
    out, skipping = [], False
    for line in cfg_text.splitlines(keepends=True):
        if ANY_TABLE_RE.match(line):
            hdr = line.strip()
            if MCP_TABLE_RE.match(hdr):
                skipping = not _is_workbench_mcp(hdr)
            else:
                skipping = bool(PLUGIN_TABLE_RE.match(hdr))
        if not skipping:
            out.append(line)
    text = "".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text


def count_removed_tables(cfg_text: str) -> int:
    n = 0
    for line in cfg_text.splitlines():
        hdr = line.strip()
        if not ANY_TABLE_RE.match(line):
            continue
        if MCP_TABLE_RE.match(hdr):
            if not _is_workbench_mcp(hdr):
                n += 1
        elif PLUGIN_TABLE_RE.match(hdr):
            n += 1
    return n


def set_model_instructions(cfg_text: str, path_str: str) -> str:
    """Point model_instructions_file at path_str (replace existing line or insert a top-level key)."""
    val = repr(path_str.replace("\\", "/"))
    line = f"model_instructions_file = {val}\n"
    if re.search(r"(?m)^\s*model_instructions_file\s*=.*$", cfg_text):
        return re.sub(r"(?m)^\s*model_instructions_file\s*=.*$", lambda _m: line.rstrip("\n"), cfg_text, count=1)
    # insert before first table header, or append
    lines = cfg_text.splitlines(keepends=True)
    for i, l in enumerate(lines):
        if ANY_TABLE_RE.match(l):
            lines.insert(i, line)
            return "".join(lines)
    if cfg_text and not cfg_text.endswith("\n"):
        cfg_text += "\n"
    return cfg_text + line


def strip_agents_block(text: str) -> str:
    cleaned = AGENTS_BLOCK_RE.sub("\n", text).strip()
    return cleaned + "\n" if cleaned else ""


def apply(codex_home: Path, dry_run: bool, keep_mcp: bool, trim_agents: bool) -> int:
    config_path = codex_home / "config.toml"
    agents_path = codex_home / "AGENTS.md"
    state_path = codex_home / STATE_FILE
    if not config_path.is_file():
        warn(f"config.toml not found: {config_path}")
        return 1
    protocol = read_text(PROTOCOL_FILE).strip() + "\n"
    if not protocol.strip():
        warn(f"protocol file missing: {PROTOCOL_FILE}")
        return 1

    old_state = load_json(state_path, {}) if state_path.is_file() else {}
    # Re-apply: start from the original inputs saved on first install, not from the already-patched ones.
    if old_state:
        cfg = old_state.get("orig_config", read_text(config_path))
        agents = old_state.get("orig_agents") or ""
        base_instr_path = old_state.get("base_instructions_file")
    else:
        cfg = read_text(config_path)
        agents = read_text(agents_path) if agents_path.is_file() else ""
        m = re.search(r"(?m)^\s*model_instructions_file\s*=\s*['\"]([^'\"]+)['\"]", cfg)
        base_instr_path = m.group(1) if m else None

    base_text = ""
    if base_instr_path and Path(base_instr_path).is_file():
        base_text = read_text(Path(base_instr_path))
    combined = (base_text.rstrip() + "\n\n" + protocol) if base_text.strip() else protocol

    new_cfg = cfg
    if not keep_mcp:
        new_cfg = strip_mcp_plugins(new_cfg)
    new_cfg = set_model_instructions(new_cfg, str(codex_home / INSTR_FILE))
    new_agents = strip_agents_block(agents) if trim_agents else agents

    if dry_run:
        removed_tables = count_removed_tables(cfg)
        info(f"codex home: {codex_home}")
        info(f"would write {codex_home / PROTO_FILE} ({len(protocol)} chars)")
        info(f"would write {codex_home / INSTR_FILE} ({len(combined)} chars; base={base_instr_path or 'none'})")
        info(f"would point model_instructions_file -> {codex_home / INSTR_FILE}")
        if not keep_mcp:
            info(f"would remove {removed_tables} non-workbench mcp_servers/plugins/marketplaces tables (workbench purge* MCP kept)")
        if trim_agents and agents:
            info(f"would strip purge-orchestration block from AGENTS.md ({len(agents)} -> {len(new_agents)} chars)")
        return 0

    backup_suffix = f".bak.codex-turbo-{STAMP}"
    (codex_home / "config.toml").with_name("config.toml" + backup_suffix).write_text(cfg, encoding="utf-8")
    if agents_path.is_file():
        (codex_home / "AGENTS.md").with_name("AGENTS.md" + backup_suffix).write_text(agents, encoding="utf-8")

    (codex_home / PROTO_FILE).write_text(protocol, encoding="utf-8")
    (codex_home / INSTR_FILE).write_text(combined, encoding="utf-8")
    config_path.write_text(new_cfg, encoding="utf-8")
    if agents_path.is_file() or agents:
        agents_path.write_text(new_agents, encoding="utf-8")

    state = {
        "applied_at": STAMP,
        "orig_config": cfg,
        "orig_agents": agents if agents_path.is_file() else None,
        "base_instructions_file": base_instr_path,
        "keep_mcp": keep_mcp,
        "trim_agents": trim_agents,
        "backup_suffix": backup_suffix,
    }
    save_json(state_path, state)
    info(f"backup: config.toml{backup_suffix}")
    info(f"instructions: {codex_home / INSTR_FILE} ({len(combined)} chars; base={base_instr_path or 'none'})")
    info("config.toml: model_instructions_file -> " + str(codex_home / INSTR_FILE))
    if not keep_mcp:
        info("config.toml: removed non-workbench mcp_servers/plugins/marketplaces tables (workbench purge* MCP kept)")
    if trim_agents and agents:
        info(f"AGENTS.md: {len(agents)} -> {len(new_agents)} chars")
    info("done. New codex sessions use the trimmed prompt + codex-turbo protocol.")
    info("verify:  codex exec --json ... 'Reply OK'  (compare input_tokens)")
    return 0


def uninstall(codex_home: Path, dry_run: bool) -> int:
    state_path = codex_home / STATE_FILE
    if not state_path.is_file():
        warn(f"no state file found: {state_path}")
        return 1
    state = load_json(state_path, {})
    config_path = codex_home / "config.toml"
    agents_path = codex_home / "AGENTS.md"
    if dry_run:
        info("would restore config.toml, AGENTS.md and remove codex-turbo files")
        return 0
    if "orig_config" in state:
        config_path.write_text(state["orig_config"], encoding="utf-8")
        info("restored config.toml")
    if state.get("orig_agents") is not None:
        agents_path.write_text(state["orig_agents"], encoding="utf-8")
        info("restored AGENTS.md")
    for name in (STATE_FILE, INSTR_FILE, PROTO_FILE):
        p = codex_home / name
        if p.exists():
            p.unlink()
    info("uninstall complete.")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="codex-turbo installer for Codex CLI")
    ap.add_argument("--codex-home", help="Codex home dir (default: %CODEX_HOME% or ~/.codex)")
    ap.add_argument("--dry-run", action="store_true", help="print plan without writing")
    ap.add_argument("--keep-mcp", action="store_true", help="keep ALL mcp_servers/plugins/marketplaces tables in config.toml")
    ap.add_argument("--trim-agents", action="store_true", help="opt-in: strip the workbench purge-orchestration block from AGENTS.md")
    ap.add_argument("--uninstall", action="store_true", help="restore backups and remove codex-turbo files")
    args = ap.parse_args(argv)
    home = find_codex_home(args.codex_home)
    if args.uninstall:
        return uninstall(home, args.dry_run)
    return apply(home, args.dry_run, args.keep_mcp, args.trim_agents)


if __name__ == "__main__":
    sys.exit(main())
