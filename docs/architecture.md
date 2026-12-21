# 定位：keeygeen-workbench 是核心，pi-turbo 是 agent 底层加速层

```
┌─────────────────────────────────────────────────────────────────────┐
│ keeygeen-workbench（核心）                                           │
│ 方法/规则 · 编排任务板(MCP) · 技能库(skills/) · 证据契约 · 报告         │
│   Pi 侧挂载：purge-system-prompt.js 扩展 + AGENTS.md + mcp.json + skills │
│   Codex 侧挂载：purge-instructions.md + AGENTS.md + mcp purge* 服务      │
└───────────────────────────────┬─────────────────────────────────────┘
                                │ 原生机制挂载，本层不改动其方法/能力
┌───────────────────────────────▼─────────────────────────────────────┐
│ pi-turbo / codex-turbo（agent 运行时底层，本仓库）                     │
│  · 提示词瘦身：只删重复/无关噪声，保留 purge_core 与 workbench 技能索引 │
│  · 执行协议注入：并行/批处理 · 验证纪律 · 停滞换策略                    │
│  · 运行时 nudges（Pi 扩展）：重复/失败/探针/搜索/膨胀/停滞提醒          │
└───────────────────────────────┬─────────────────────────────────────┘
                                ▼
                        Pi CLI / Codex CLI
```

一句话：**keeygeen-workbench 决定“做什么、按什么方法/证据标准做”，pi-turbo 让承载它的 Pi / Codex 底层“更少轮次、更少 token、更稳地执行”。**

## 兼容边界（不破坏 workbench）

| 组件 | Pi | Codex |
|---|---|---|
| 规则/系统提示核心 | `purge-system-prompt.js` 的 `<purge_core>` 36,655 字符 **原样保留** | `purge-instructions.md` 全文 **原样保留**（协议写入副本 `codex-turbo-instructions.md`） |
| 编排 MCP | `mcp.json` 的 `purge` / `purge-orchestration` 不动 | `[mcp_servers.purge*]` 默认保留 |
| 编排协议文本 | `AGENTS.md` 不动 | `AGENTS.md` 的 `purge-orchestration` 块默认保留（`--trim-agents` 才裁剪，不推荐） |
| 技能库 | 从 workbench 等根目录精选 33 个路由/核心技能（含 workbench 的 `verification-ledger`、`knowledge-retrieval`）；`--skills-mode keep` 可保留全量索引 | 不涉及（Codex 不用 Pi 技能索引） |
| 瘦身对象 | 只压缩重复的 392 个技能描述列表；协议段替换为紧凑版 | 只删与 workbench 无关的噪声：`node_repl`、OpenAI 插件/市场表；协议追加到说明副本 |

安装顺序：**先装 keeygeen-workbench（`purge orchestrate install --host pi,codex` 等），再装本仓库**。`--uninstall` 只回滚本层改动。

## 各层对结果的作用（实测）

- 竞赛 1（Pi vs Hermes，6 项）：Pi 9/9 项、230.3s；Hermes 8/9 项、534.6s。
- 竞赛 2（Pi vs Codex 原配置，4 项）：27/27 打平；Pi 35.7s，Codex 183.9s；提示词 134,836 vs 315,819 tokens。
- 高难度 CTF PK（Pi crypto vs Codex reverse，45 分钟）：都 3/3；Pi 78.9s / 676 分，Codex 1287.4s / 703 分。
- Codex 加 codex-turbo（workbench 保留配置）：4 项 27/27，耗时 183.9s → 151.4s（−17.7%），命令 13 → 11；首轮提示 18,126 tokens（比原配置略增约 0.5k，来自协议，同时删掉无关插件噪声）。见 `docs/codex-optimization.md` 与 `benchmark/codex-vs-pi-2026-12-21.md`。

## 为什么这样分工

workbench 的规则/编排/技能是“方法层”，Pi/Codex 是“执行层”。底层优化如果去删 workbench 的 MCP、AGENTS 或 purge 规则，就是拆核心换 token，不可取；
本仓库只做**不改变 workbench 语义的减法**（重复技能描述、无关插件和 MCP 噪声）和**可迁移的执行纪律**（并行/批处理、验证账本、停滞换策略），让 workbench 的方法在同样的模型/API 上更快落地。
