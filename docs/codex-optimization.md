# codex-turbo（Codex CLI 优化：执行协议 + 精简 instructions/MCP）

Codex CLI 与 Pi CLI 用同一 `opencode-go` API（`https://opencode.ai/zen/go/v1`、`deepseek-v4.1-flash`、`high`、1M）。
原配置的 Codex 在全新 4 项任务上和 Pi 打平（27/27），但耗时 183.9s vs Pi 35.7s、提示词 315,819 tokens vs 134,836。
原因：Codex 每轮只发一条命令串行执行，且系统提示/工具定义偏大（极简 prompt 首轮 17,557 tokens）。

`apply_codex.py` 做三件事（全部可 `--uninstall` 还原）：

1. **注入同一套执行协议**（`codex/protocol.md`）：并行工具调用、PowerShell 下合并命令（batch first）、
   计划/复用/紧凑输出、验证纪律（候选≠答案、逐字符校验、指针非证据）、停滞换策略（3 步无新证据即换策略）。
   做法：生成 `codex-turbo-instructions.md` = 原 `purge-instructions.md` + 协议，把 `config.toml` 的
   `model_instructions_file` 指向它（不改原文件）。
2. **精简 instructions**：把 `~/.codex/AGENTS.md` 中 8.6KB 的 `purge-orchestration` 托管块去掉（保留其它自定义内容）。
3. **精简 MCP/插件工具定义**：从 `config.toml` 移除 `[mcp_servers.*]`、`[plugins.*]`、`[marketplaces.*]` 表
   （`--keep-mcp` 可保留）。

## 效果（同一台机器，2026-12-21）

| 指标 | Codex 原配置 | Codex + codex-turbo | 变化 |
|---|---|---|---|
| 极简 prompt（Reply OK）首轮输入 | 17,557–17,622 tokens | **12,636 tokens** | **−4,921（−28%）**，比 Pi 的 15,846 还小 |
| 4 项基准总耗时 | 183.9s | **140.6s** | −23.5%（Pi 35.7s） |
| 4 项基准得分 | 27/27 | 27/27 | 持平 |
| 4 项基准命令数 / 输入 tokens | 13 / 315,819 | 11 / 300,104（cached 91.0%） | 串行轮次减少 |

（完整 4 项基准结果见 `benchmark/codex-vs-pi-2026-12-21.md` 的 "Codex after" 一节。）

## 安装 / 卸载

```bash
python apply_codex.py --dry-run      # 查看会改什么
python apply_codex.py                # 应用（自动备份 config.toml / AGENTS.md）
python apply_codex.py --uninstall    # 还原
```

参数：`--codex-home PATH`（默认 `%CODEX_HOME%` 或 `~/.codex`）、`--keep-mcp`、`--keep-agents`。
备份文件：`config.toml.bak.codex-turbo-<时间戳>`、`AGENTS.md.bak.codex-turbo-<时间戳>`，状态在 `codex-turbo-state.json`。

## 验证

```bash
python tests/test_apply_codex.py     # 28 项检查
codex exec --skip-git-repo-check -C <dir> --dangerously-bypass-approvals-and-sandbox --json - <<< "Reply OK"
```
