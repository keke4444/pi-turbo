# codex-turbo（Codex CLI 优化：执行协议 + 精简 instructions/MCP）

Codex CLI 与 Pi CLI 用同一 `opencode-go` API（`https://opencode.ai/zen/go/v1`、`deepseek-v4.1-flash`、`high`、1M）。
原配置的 Codex 在全新 4 项任务上和 Pi 打平（27/27），但耗时 183.9s vs Pi 35.7s、提示词 315,819 tokens vs 134,836。
原因：Codex 每轮只发一条命令串行执行，且系统提示/工具定义偏大（极简 prompt 首轮 17,557 tokens）。

> 定位：keeygeen-workbench 是核心；codex-turbo 是 Codex 底层的加速层，**默认保留 workbench 的
> purge 规则全文、`mcp_servers.purge*` 与 `AGENTS.md` 编排块**（见 `docs/architecture.md`）。

`apply_codex.py` 做这些事（全部可 `--uninstall` 还原）：

1. **注入同一套执行协议**（`codex/protocol.md`）：并行工具调用、PowerShell 下合并命令（batch first）、
   计划/复用/紧凑输出、验证纪律（候选≠答案、逐字符校验、指针非证据）、停滞换策略（3 步无新证据即换策略）。
   做法：生成 `codex-turbo-instructions.md` = 原 `purge-instructions.md` + 协议，把 `config.toml` 的
   `model_instructions_file` 指向它（不改原文件）。
2. **精简与 workbench 无关的 MCP/插件噪声**：移除 `node_repl`、`cua_repl`、`[plugins.*]`、`[marketplaces.*]`
   等表；**保留名字以 `purge` 开头的 workbench MCP 服务（`purge`、`purge-orchestration`）**。
   `--keep-mcp` 可保留全部 MCP。
3. **AGENTS.md 默认不动**（workbench 的 `purge-orchestration` 块保留）。可选 `--trim-agents` 才会裁掉该块。

## 效果（同一台机器，2026-12-21）

**workbench 兼容配置（当前默认）**：

| 指标 | Codex 原配置 | Codex + codex-turbo（保留 workbench） |
|---|---|---|
| 极简 prompt（Reply OK）首轮输入 | 17,557–17,622 tokens | **18,126 tokens**（+协议约 1k；删掉的插件/node_repl 噪声抵掉一部分） |
| 4 项基准总耗时 | 183.9s | **151.4s（−17.7%）**（Pi 35.3s） |
| 4 项基准得分 | 27/27 | 27/27 |
| 4 项基准命令数 / 提示词 tokens | 13 / 315,819（cached 88.1%） | **11 / 396,932（cached 85.3%）**；输出 18,409 |
| 说明 | — | workbench 的 `purge*` MCP 工具 schema 与 8.6KB AGENTS 块本身占较多 tokens；保留它们是核心前提。省 token 不是唯一目标，协议让命令轮次与耗时下降。 |

**参考：不计 workbench 的激进瘦身（`--trim-agents` 且移除全部 MCP）**：首轮输入 17,557 → **12,636 tokens（−28%）**，4 项基准 183.9s → 140.6s（27/27）。该模式会去掉 workbench 编排 MCP/协议块，仅作对比，不推荐与 workbench 同用。

（完整 4 项基准结果见 `benchmark/codex-vs-pi-2026-12-21.md`。）

## 安装 / 卸载

```bash
python apply_codex.py --dry-run            # 查看会改什么
python apply_codex.py                      # 应用（保留 workbench；自动备份）
python apply_codex.py --trim-agents        # 可选：裁掉 AGENTS.md 的 purge-orchestration 块
python apply_codex.py --uninstall          # 还原
```

参数：`--codex-home PATH`（默认 `%CODEX_HOME%` 或 `~/.codex`）、`--keep-mcp`（保留全部 MCP）、`--trim-agents`（默认保留 workbench 编排块）。
备份文件：`config.toml.bak.codex-turbo-<时间戳>`、`AGENTS.md.bak.codex-turbo-<时间戳>`，状态在 `codex-turbo-state.json`。

## 验证

```bash
python tests/test_apply_codex.py     # 28 项检查
codex exec --skip-git-repo-check -C <dir> --dangerously-bypass-approvals-and-sandbox --json - <<< "Reply OK"
```
