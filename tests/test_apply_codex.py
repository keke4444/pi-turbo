#!/usr/bin/env python3
"""Unit tests for apply_codex.py (run: python tests/test_apply_codex.py)."""
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("apply_codex", HERE / "apply_codex.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

passed = 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print("  ok  " + name)
    else:
        print("FAIL  " + name + " " + str(detail))
        sys.exit(1)


def make_home(tmp: Path) -> Path:
    home = tmp / "codex-home"
    home.mkdir()
    orig_instr = "# purge core\nDo things directly.\n"
    (home / "purge-instructions.md").write_text(orig_instr, encoding="utf-8")
    cfg = (
        'model_provider = "custom"\n'
        'model = "deepseek-v4.1-flash"\n'
        f"model_instructions_file = '{home.as_posix()}/purge-instructions.md'\n"
        "\n[model_providers.custom]\n"
        'base_url = "https://opencode.ai/zen/go/v1"\n'
        "\n[mcp_servers.node_repl]\n"
        'command = "node.exe"\n'
        "\n[mcp_servers.purge]\n"
        'command = "node.exe"\n'
        "\n[mcp_servers.purge.env]\n"
        'PURGE_MCP_RULES = "unrestricted-native"\n'
        "\n[mcp_servers.purge-orchestration]\n"
        'command = "node.exe"\n'
        "\n[plugins.\"documents@openai-primary-runtime\"]\n"
        "enabled = true\n"
        "\n[marketplaces.openai-primary-runtime]\n"
        "source = 'x'\n"
        "\n[windows]\n"
        'sandbox = "elevated"\n'
    )
    (home / "config.toml").write_text(cfg, encoding="utf-8")
    agents = (
        "# AGENTS.md\n\nkeep this line\n\n"
        "<!-- purge-orchestration:begin -->\n## Multi-Agent Orchestration Protocol\nlong text\n"
        "<!-- purge-orchestration:end -->\n"
    )
    (home / "AGENTS.md").write_text(agents, encoding="utf-8")
    return home


with tempfile.TemporaryDirectory() as td:
    home = make_home(Path(td))
    orig_cfg = (home / "config.toml").read_text(encoding="utf-8")
    orig_agents = (home / "AGENTS.md").read_text(encoding="utf-8")

    # dry run writes nothing
    rc = mod.main(["--codex-home", str(home), "--dry-run"])
    check("dry-run exit 0", rc == 0)
    check("dry-run leaves config untouched", (home / "config.toml").read_text(encoding="utf-8") == orig_cfg)
    check("dry-run writes no state", not (home / mod.STATE_FILE).exists())

    # apply
    rc = mod.main(["--codex-home", str(home)])
    check("apply exit 0", rc == 0)
    instr = (home / mod.INSTR_FILE).read_text(encoding="utf-8")
    check("combined instructions keep base", "# purge core" in instr)
    check("combined instructions add protocol", "## Execution Protocol (codex-turbo)" in instr)
    cfg2 = (home / "config.toml").read_text(encoding="utf-8")
    check("model_instructions_file repointed", f"{home.as_posix()}/codex-turbo-instructions.md" in cfg2)
    check("non-workbench mcp_servers removed", "[mcp_servers.node_repl]" not in cfg2)
    check("workbench purge MCP kept", "[mcp_servers.purge]" in cfg2 and "[mcp_servers.purge.env]" in cfg2)
    check("workbench purge-orchestration MCP kept", "[mcp_servers.purge-orchestration]" in cfg2)
    check("plugins removed", "[plugins" not in cfg2)
    check("marketplaces removed", "[marketplaces" not in cfg2)
    check("provider table kept", "[model_providers.custom]" in cfg2)
    check("windows table kept", "[windows]" in cfg2)
    agents2 = (home / "AGENTS.md").read_text(encoding="utf-8")
    check("workbench AGENTS block kept by default", "purge-orchestration" in agents2 and "long text" in agents2)
    check("agents custom line kept", "keep this line" in agents2)
    check("protocol file written", (home / mod.PROTO_FILE).is_file())
    check("state file written", (home / mod.STATE_FILE).is_file())
    check("backup exists", any(home.glob("config.toml.bak.codex-turbo-*")))

    # idempotent re-apply: protocol appears once, original base not duplicated
    rc = mod.main(["--codex-home", str(home)])
    instr2 = (home / mod.INSTR_FILE).read_text(encoding="utf-8")
    check("re-apply keeps single protocol copy", instr2.count("## Execution Protocol (codex-turbo)") == 1)
    check("re-apply keeps single base copy", instr2.count("# purge core") == 1)
    cfg3 = (home / "config.toml").read_text(encoding="utf-8")
    check("re-apply keeps single key", cfg3.count("model_instructions_file") == 1)

    # uninstall restores originals
    rc = mod.main(["--codex-home", str(home), "--uninstall"])
    check("uninstall exit 0", rc == 0)
    check("config restored exactly", (home / "config.toml").read_text(encoding="utf-8") == orig_cfg)
    check("agents restored exactly", (home / "AGENTS.md").read_text(encoding="utf-8") == orig_agents)
    check("state removed", not (home / mod.STATE_FILE).exists())
    check("instructions removed", not (home / mod.INSTR_FILE).exists())

with tempfile.TemporaryDirectory() as td:
    home = make_home(Path(td))
    rc = mod.main(["--codex-home", str(home), "--keep-mcp", "--trim-agents"])
    cfg2 = (home / "config.toml").read_text(encoding="utf-8")
    check("--keep-mcp keeps all mcp_servers", "[mcp_servers.node_repl]" in cfg2 and "[mcp_servers.purge]" in cfg2)
    check("--keep-mcp keeps plugins", "[plugins." in cfg2)
    check("--trim-agents strips workbench block", "purge-orchestration" not in (home / "AGENTS.md").read_text(encoding="utf-8"))
    check("--trim-agents keeps custom line", "keep this line" in (home / "AGENTS.md").read_text(encoding="utf-8"))

print(f"\n{passed} checks passed")
