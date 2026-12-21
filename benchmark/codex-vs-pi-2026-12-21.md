# Codex CLI vs Pi CLI（同一 opencode-go API）

2026-12-21 01:39:38 同时启动，限时 1200s（20 分钟），同一份 prompt、各自独立工作目录与附件副本，任务全新（未用之前任何测试题）。

## API 一致性

| | Pi CLI | Codex CLI |
|---|---|---|
| Provider | `ocgo`（OpenCode Go） | `custom`（OpenAI provider 名） |
| Base URL | `https://opencode.ai/zen/go/v1` | `https://opencode.ai/zen/go/v1` |
| Wire API | `openai-completions` | `responses` |
| Model | `deepseek-v4.1-flash` | `deepseek-v4.1-flash` |
| Reasoning | `--thinking high` | `model_reasoning_effort = "high"` |
| Context | 1,000,000 | 1,000,000 |
| API key | `oc_sk_be6a…hs8U` | `oc_sk_be6a…hs8U`（同一个 key） |
| 版本 | pi-coding-agent 1.10.0 | codex-cli 0.178.0-alpha.5 |

Codex 运行参数：`codex exec --skip-git-repo-check -C <dir> --dangerously-bypass-approvals-and-sandbox --json -`（prompt 走 stdin）。
Pi 运行参数：`node cli.js -p --session-dir <dir> --provider ocgo --model deepseek-v4.1-flash --thinking high <prompt>`。

## 4 项任务（全部自出题）

| # | 方向 | 内容 |
|---|---|---|
| 1 | 数据分析 | `orders.csv`（260 行订单）按净收入口径回答 Q1–Q5：总额、最高 region、2026-03 paid+high 订单数、总 units 最高 product、有退款订单数 |
| 2 | crypto | 两组 RSA 模数复用同一素数 p（512-bit），由 `gcd(n1,n2)` 分解并解密两条密文，其中一条含 flag |
| 3 | misc | `artifact.png`：PNG tEXt `Hint` 反向作 XOR 密钥 + 文件尾追加 ZIP（`note.txt` + Base64 密文 `secret.txt`）多层隐写 |
| 4 | 编程 | 从零实现 `exprcalc.py`（整数表达式求值，`+ - * // %`、一元运算、变量、Python floor 语义、错误退出码 2），20 项隐藏测试 |

## 结果

| 项目 | Pi (pi-turbo) | Codex CLI（原配置） |
|---|---|---|
| 总耗时 | **35.7s** | 183.9s |
| 数据分析 Q1–Q5 | **5/5** | 5/5 |
| crypto | **通过** | 通过 |
| misc | **通过** | 通过 |
| 编程 `exprcalc.py` 隐藏测试 | **20/20** | **20/20** |
| 总分 | **27/27** | **27/27** |
| 工具/命令调用 | **6**（全部 1 个 assistant 轮并行发出：1 轮 6 个 bash） | 13（逐条串行，1 条/轮；其中 2 次自测失败后重试） |
| assistant/API 轮次 | **7** | 约 14（11 reasoning 段 + 13 命令轮 + 最终回复） |
| 输出 tokens | **3,841** | 12,462（含 reasoning 4,388） |
| 输入 tokens | 17,332（非缓存）+ 117,504（cacheRead）= **134,836** | 315,819（其中 cached 278,144，88.1%） |
| 单次极简 prompt（"Reply OK"） | input 11,238 + cacheRead 4,608 = **15,846** tokens | input **17,557–17,622** tokens（cached 0），约多 1.1–1.8k tokens |
| 最终自述 | 4 项均“已验证”，编程自测 20 项 | 4 项均“已验证”，编程自测 22 正常 + 33 错误 + 300 组随机差分 |

## 观察

1. **正确率打平**：两边 4 项全对，隐藏测试都是 20/20；Codex 的编程自测更厚（做了 300 组随机差分），Pi 用 20 个用例覆盖边界即一次通过。
2. **速度 Pi 快 5.1×**：35.7s vs 183.9s。主因是轮次：Pi 把 6 个独立 bash 合并在同一轮并行发出（一次拿完数据/隐写/crypto/写文件），Codex 13 条 PowerShell 命令每条一轮串行，且有两轮自测失败重跑。
3. **token Pi 省很多**：Pi 总提示词 134,836 tokens、输出 3,841；Codex 输入 315,819 tokens（2.3×）、输出 12,462（3.2×）。Codex 缓存命中率 88.1% 不低，但轮次多导致累计输入翻倍。
4. **系统提示体积**：极简任务下 Codex 首次输入 17.6k tokens（含 29KB `purge-instructions.md`、8.6KB `AGENTS.md`、多个 MCP server 工具定义）；Pi（pi-turbo 后）约 15.8k tokens，已比 Codex 小。
5. **行为差异**：Codex 每轮只发一条命令、单线程推进；Pi 在 `turbo_protocol` 的并行/批处理提示下首轮就并发 6 个调用。若给 Codex 也加同款执行协议、并精简其提示/MCP，差距预计能明显缩小（尚未做）。

## Codex after（应用 codex-turbo 后，同一 4 项任务重跑）

**workbench 兼容配置（当前默认，`python apply_codex.py`）**：注入执行协议（`codex/protocol.md` → `codex-turbo-instructions.md` 写入 `purge-instructions.md` 副本并保留原文）；
移除 `node_repl`/`cua_repl`/`[plugins.*]`/`[marketplaces.*]` 等 9 个非 workbench 表；**保留 `mcp_servers.purge*` 与 `AGENTS.md` 的 purge-orchestration 块**。

| 指标 | Codex 原配置 | Codex + codex-turbo（保留 workbench） | Pi（同一轮重跑） |
|---|---|---|---|
| 总耗时 | 183.9s | **151.4s（−17.7%）** | **35.3s** |
| 得分 | 27/27 | 27/27 | 27/27 |
| 命令/工具调用 | 13 | **11** | 5（1 轮并行 5 个 bash） |
| 输出 tokens | 12,462 | 18,409（reasoning 5,827） | 3,789 |
| 提示词 tokens | 315,819（cached 88.1%） | 396,932（cached 85.3%） | 18,750 + cacheRead 92,928 = 111,678 |
| 极简 prompt 首轮输入 | 17,557–17,622 | 18,126（协议约 +1k，减掉插件噪声后基本持平） | 15,846 |

结论：保留 workbench 核心后，Codex 仍全对且耗时缩短 17.7%（183.9s → 151.4s，命令 13 → 11），但 workbench 的 MCP 工具 schema 与 8.6KB AGENTS 块让首轮提示略增；
仍慢于 Pi 的主因是 Codex 依旧逐条发命令（11 轮串行，未触发同轮并行）且 reasoning 更多。

参考（不计 workbench 的激进模式，`--trim-agents` + 移除全部 MCP）：首轮输入 17,557 → 12,636（−28%），4 项基准 183.9s → 140.6s，27/27。该模式裁掉了 workbench 编排 MCP/协议块，仅作对比，不建议与 workbench 同用。

## 复现材料

- 任务与运行目录：`D:\Wd\codex_vs_pi\`（`task\`、`prompt.txt`、`result.json`、`pi_sessions\`、`codex_events.jsonl`）
- 生成器/评测：`%TEMP%\gen_codex_pi.py`、`%TEMP%\run_codex_pi.py`、`%TEMP%\grade_codex_pi.py`、`%TEMP%\grade_exprcalc.py`、`%TEMP%\ref_exprcalc.py`
- Codex 事件解析：`python benchmark/analyze_codex.py --jsonl <events.jsonl>`
