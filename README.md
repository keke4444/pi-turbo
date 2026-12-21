# pi-turbo（含 codex-turbo）

**keeygeen-workbench 的 agent 底层加速层：让核心的方法/编排/技能在 Pi 与 Codex CLI 上跑得更快、更省 token、更稳，不换模型、不换 API。**

> 核心项目是 [keeygeen-workbench](https://github.com/keke4444/keeygeen-workbench)（方法、规则、编排任务板、技能库、证据契约）。
> 本仓库只做 **agent 运行时底层** 的提升，**不替换、不裁剪 workbench 的核心组件**：Pi 的 `<purge_core>` 规则段、workbench 技能与 `purge`/`purge-orchestration` MCP、Codex 的 `purge-instructions.md` 全文与 `AGENTS.md` 编排块均保留。
> 分层关系与兼容边界见 [docs/architecture.md](docs/architecture.md)。

底层做的两件事：

1. **Pi（`apply.py` + `extension/pi-turbo`）**：把 392 个重复技能描述（197KB）精选为 33 个核心/路由技能（保留 workbench 的 `verification-ledger`、`knowledge-retrieval` 等），系统提示 236,810 → **57,683 字符（−75.6%）**；用原生扩展注入紧凑执行协议（并行/批处理、验证纪律、停滞换策略）与工具结果 nudges。
2. **Codex（`apply_codex.py` + `codex/protocol.md`）**：注入同一套执行协议（写入 `purge-instructions.md` 的副本并保留原文），只移除与 workbench 无关的噪声（`node_repl`、OpenAI 插件/市场表），**默认保留 workbench 的 `purge*` MCP 与 `AGENTS.md` 编排块**；`--trim-agents` / `--keep-mcp` 可调。详见 [docs/codex-optimization.md](docs/codex-optimization.md)。

---

## 为什么要优化 Pi（诊断）

在同一 API（`opencode-go / deepseek-v4.1-flash`）、同一 prompt、同时启动的一系列对比测试里：

| 测试 | Pi（优化前） | Hermes（hermes-turbo） |
|---|---|---|
| 5 道专家 CTF 题（30 分钟限时） | 843s，**72 次 API 调用**，77 次工具，输出 83k tokens，cacheRead **9.97M**| 706s，25 次 API 调用，并行批处理 13/24 轮 |
| 普通写代码 / 任务处理 / 渗透（Natas 0→5） | 32.5s / 32.9s / 60.1s | 126.6s / 68.1s / 123.0s |

问题定位：

1. **系统提示词 236,810 字符（约 59k tokens）**，其中 `skills` 段占 **197,298 字符**——来自 2 个技能根目录的 **392 个 skill** 的完整描述列表；`purge_core` 36,655；其余不到 4k。Pi 每次 API 调用都要携带它（专家题 72 次调用 → 9.97M cacheRead tokens，而 Hermes 只要 1.8M）。
2. **碎步调用**：Pi 几乎每条 assistant 消息只发 1 个工具调用（72 轮中只有 3 轮并行），没有把独立步骤合并成一轮/一条命令；而 Hermes 13/24 轮一次发 2–3 个工具调用并发执行。
3. **无防跑偏提示**：遇到难关时连环搜索搜索引擎（test3 里 Pi 搜 writeup 绕了 20 多分钟并给出未经验证的“等价 flag”）；重复命令形状、连续失败、小探针脚本连发时没有任何提醒。
4. **缺“核实后再交付”的执行纪律**：Hermes 的系统提示里有成文的 `PARALLEL_TOOL_CALL_GUIDANCE` / `TASK_COMPLETION_GUIDANCE` / `OPENAI_MODEL_EXECUTION_GUIDANCE`（tool_persistence、mandatory_tool_use、verification、external_state_verification 等），Pi 没有。

---

## pi-turbo 做了什么

### 1. 技能索引瘦身（`apply.py`）

- 扫描 `settings.json` 里 `skills` 配置的根目录（扫描 426 个 SKILL.md），按 frontmatter 的 `name` 选出 **33 个核心 skill**（ctf 核心 + reverse 核心 + hack-skills 常用题类 + 从 keeygeen-workbench 提取的 `verification-ledger`、`knowledge-retrieval`）；
- 在 `<agent-dir>/skills-curated/` 里用目录 junction / symlink 链接它们（不复制、不占空间），把 `settings.json` 的 `skills` 指向这个目录（备份原 `settings.json`）；
- 系统提示词 `skills` 段：**197,298 → 15,106 字符**；加上协议段后总系统提示词 **236,810 → 57,683 字符（约 59.2k → 14.4k tokens，−75.6%）**，cacheRead 实测下降 ~74%。

可用 `--skills-mode none`（彻底关闭技能）、`--skills-mode keep`（不动技能列表）、`--uninstall` 恢复。

### 2. pi-turbo 扩展（`extension/pi-turbo/index.js`）

Pi 原生 TypeScript/JavaScript 扩展（放 `~/.pi/agent/extensions/pi-turbo/index.js`，自动加载，print/JSON/RPC/TUI 都生效）：

**`before_agent_start`**：向系统提示词注入 `turbo_protocol` 段（约 3.1KB / 770 tokens），包含：

- **Parallel tool calls**（移植自 Hermes `PARALLEL_TOOL_CALL_GUIDANCE`）：独立调用放进同一条 assistant 消息，Pi 并发执行，避免每轮重发整个会话；
- **Batch first (bash)**：合并独立命令成一条 heredoc/脚本；
- **Plan, reuse, stay compact**：脚本写一次复用、输出 ≤40 行、失败两次换思路；
- **Evidence and final answers**（Hermes `TASK_COMPLETION_GUIDANCE` / `OPENAI_MODEL_EXECUTION_GUIDANCE` + keeygeen-workbench `KNOWLEDGE_METHODS.md` / `verification-ledger`）：
  - 计算/哈希/编码/文件内容/系统状态必须用工具，不靠记忆；
  - 候选答案 ≠ 答案：必须有程序自检（打印 Correct）、评测器/目标接受或 HTTP 登录成功等外部回执才算 verified；区分执行（完成/失败/超时）、知识、结论三层，超时只是未知不是失败；
  - **逐字符校验**：报告任何答案（flag、key、hash、文件名、值）前对照原始工具输出核对字符、大小写、必需前缀/格式，禁止凭记忆重打或“顺手修正”，少/多一个字符即错误；分项标注 verified / unverified；
  - 文档、skill、搜索摘要、旧记录只是指针/提示而非证据：打开原文件、按当前目标适配、用当前任务的输出验证；
  - 交付物必须是真实工具输出支撑的产物，不是计划或 stub；写完代码要真实运行并检查 prompt 里的要求；
  - **Stall rule**：连续 3 步没有新证据或重复同一失败 → 停手换策略（新假设/工具/数据），不是继续重试；
  - 被阻塞时如实说明并尝试替代方案，不编造结果；最多 2–3 次定向 web 查询，不搜 writeup 循环；
  - 最终回复简洁：分项结果 + 已验证/未验证说明。

**`tool_result`**（附加在工具结果末尾的小提示，每条约 30–60 tokens）：

| 触发 | 提示 |
|---|---|
| 调用数达到 6 / 10 / 14 / budget(20)，之后每超 5 次 | 效率检查点 / 硬停交付 |
| 完全相同的 tool+args 重复 | 不要重复调用 |
| 连续 2 次工具失败 | 停止重试，诊断根因写一个合并脚本 |
| 连续 ≥3 次“小 python heredoc/`-c` 探针 + 短输出” | 停止逐地址探测，写可复用脚本或一次扫描 |
| 同一命令形状出现 4 / 8 / 12 次 | 把循环合成一个脚本跑完 |
| 含百度/bing/ddg/google/grep.app 等的搜索命令达到 4 次、之后每 4 次 | 停止搜 writeup，直接用提供的文件解题 |
| 上一轮 assistant 输出 ≥1500 tokens | 输出膨胀警告（约 xx 秒生成），保持精简 |
| ≥5 个含工具调用的轮次里 ≥70% 只有 1 个工具调用（且累计 ≥8 次调用，此后每 8 次提醒） | 并行批处理提醒：独立步骤放进同一条消息 |
| 连续 3 步无新证据（报错 / 空输出 / 重复的长输出） | 停手换策略：提出新假设并换工具/方法/数据源（移植自 workbench §8） |
| `strictDuplicateBlock: true`（可选，`tool_call` 事件） | 直接拦截完全重复的工具调用 |

**`message_end`**：记录 assistant 每轮 `usage.output` 与 `content` 中 toolCall 数量（供上面两个守卫使用）。

配置：`<agent-dir>/pi-turbo.json`（`systemSection`、`budget`、`duplicateGuard`、`errorGuard`、`probeGuard`、`commandShapeGuard`、`searchGuard`、`bloatGuard`、`stallGuard`、`strictDuplicateBlock`；重复运行 `apply.py` 会自动补上新增的默认键），环境变量 `PI_TURBO_BUDGET`、`PI_TURBO_STRICT=1`、`PI_TURBO_DISABLE_SECTION=1`、`PI_TURBO_CONFIG` 可覆盖。

### 3. 可选的 built-in 搜索工具（未默认开启）

Pi 还可以通过 `defaultTools: ["+grep", "+find", "+ls"]` 启用内置的 grep/find/ls 工具，但本包未默认改它，避免影响现有使用习惯。

---

## 实测效果（2026-12-21，本机 Windows 11 + Pi 1.10.0）

**系统提示词**（`python benchmark/measure_prompt.py`）：

| 段落 | 优化前 | 优化后（v0.3 协议） |
|---|---|---|
| skills | 197,298 | **15,106** |
| purge_core | 36,655 | 36,655 |
| turbo_protocol | — | 3,077 |
| 其他 | 2,857 | 2,845 |
| **合计** | **236,810（~59.2k tokens）** | **57,683（~14.4k tokens）** |

**同一套 3 项基准（Pi 单跑，与优化前同 prompt）**：

| 测试 | 优化前 | 优化后 | 结果 |
|---|---|---|---|
| 普通写代码 `logstat.py`（8 项隐藏测试） | 32.5s，4 调用，输出 3,447 tokens | 77.7s，5 调用，输出 11,788 tokens | 8/8 通过 |
| 任务处理（日志管道 + 报告，6 项检查） | 32.9s，7 调用，cacheRead 446,464 | 30.5s，7 调用，cacheRead **116,224** | 6/6 通过 |
| 渗透 Natas 0→5（6 关） | 60.1s，10 调用，cacheRead 642,816 | 52.5s，10 调用，cacheRead **166,400** | 6/6 通过 |

说明：cacheRead 降约 74%（提示词瘦身直接效果）；任务/渗透略快。“写代码”那题变慢，是因为新协议里“先自测/核实再交付”的纪律让 Pi 主动写并跑了一组自测（其中一次断言失败后修正），最终仍是 8/8——这是有意的质量取舍，可用 `"systemSection": false` 关闭协议段，或改小 `budget`。

**6 项全能竞赛（Pi vs Hermes，2026-12-21，详见 [`benchmark/contest-2026-12-21.md`](benchmark/contest-2026-12-21.md)）**：同一 prompt 同时开跑，覆盖 web 渗透 / crypto / misc / reverse / pwn / 编程 6 个方向，限时 25 分钟：

| | Pi (pi-turbo) | Hermes (hermes-turbo) |
|---|---|---|
| 总耗时 | **230.3s** | 534.6s |
| 完成项 | **9/9 项**（Natas 4/4、CTF 4/4、jsonpatch 16/16） | 8/9 项（Natas 4/4、CTF 3/4、jsonpatch 16/16） |
| API 调用 / 工具调用 | **15 / 22** | 28 / 47 |
| 输出 tokens | 30,132 | 34,584 |
| 提示词总输入（input+cacheRead） | **491,791** | 1,429,106 |

**Codex CLI vs Pi CLI（同一 `opencode-go` API，2026-12-21，详见 [`benchmark/codex-vs-pi-2026-12-21.md`](benchmark/codex-vs-pi-2026-12-21.md)）**：全新 4 项任务（数据分析 / RSA 共享素数 / PNG+ZIP+XOR 隐写 / `exprcalc.py` 20 项隐藏测试），双开同时跑：

| | Pi (pi-turbo) | Codex CLI（原配置） |
|---|---|---|
| 总耗时 | **35.7s** | 183.9s |
| 得分 | **27/27**（含编程 20/20） | **27/27**（含编程 20/20） |
| 工具调用 / 轮次 | **6 次（1 轮并行发出 6 个 bash） / 7 轮** | 13 次（逐条串行）/ 约 14 轮 |
| 输出 tokens | **3,841** | 12,462（含 reasoning 4,388） |
| 提示词 tokens | **134,836**（非缓存 17,332 + cacheRead 117,504） | 315,819（cached 278,144） |
| 极简 prompt 首轮输入 | **15,846** | 17,557–17,622 |

结论：两边正确率打平，Pi 用时约为 Codex 的 1/5.1，提示词/输出 tokens 约为 Codex 的 1/2.3、1/3.2；差异主要来自 Pi 的并行批处理（Codex 每轮一条命令串行）和更小的系统提示。

**Codex after（`python apply_codex.py`，workbench 兼容配置：保留 purge 规则、`purge*` MCP 与 AGENTS 编排块，只删无关插件/node_repl 噪声）**：27/27 仍全对；总耗时 183.9s → **151.4s（−17.7%）**；命令 13 → 11 次；提示词 396,932 tokens（cached 85.3%）、输出 18,409；首轮输入 18,126（协议 +1k，与删掉的插件噪声基本抵消）。仍慢于 Pi（35.3s）的主因是 Codex 逐条发命令（未触发同轮并行）。参考：若用 `--trim-agents` 并移除全部 MCP（会裁掉 workbench 编排块），首轮输入可降到 12,636（−28%）、基准 140.6s，不推荐与 workbench 同用。

**高难度 CTF PK（45 分钟，方向不同，详见 [`benchmark/ctf-pk-2026-12-21.md`](benchmark/ctf-pk-2026-12-21.md)）**：Pi 做 crypto 方向（Weil 配对 d5 / RSA_revenge d4 / 四元数共轭 d3），Codex 做 reverse 方向（CrackMe d4 / Dancing Keys d4 / Not Symmetric d5），平台提交验旗：

| | Pi (pi-turbo) | Codex CLI (codex-turbo) |
|---|---|---|
| 解出 | **3/3** | **3/3** |
| 平台实得分 | 676 | **703**（+4.0%） |
| 总耗时 | **78.9s**（三题均在 ~61s 内解出） | 1287.4s（21.5 分钟） |
| 工具/命令 | **10 次 bash（2 轮，其中一轮 10 个并行）** | 58 条 PowerShell（逐条串行） |
| 输出 tokens / 提示词 tokens | **8,642 / 273,162** | 85,430 / 6,386,007（cached 98.5%） |

结论：解出数量打平；**速度 Pi 16.3× 领先**；**分数 Codex 因题目池分值略高领先 27 分（4%）**，两边难度对齐。

---

## 安装

要求：Pi coding agent 已安装（`pi` 命令可用），Python 3.8+。

```bash
git clone https://github.com/keke4444/pi-turbo.git
cd pi-turbo
python apply.py --dry-run     # 先看会改什么
python apply.py               # 应用（默认 skills-mode=core）
```

常用参数：

| 参数 | 作用 |
|---|---|
| `--dry-run` | 只打印计划 |
| `--skills-mode core\|none\|keep` | core=33 个精选技能（默认）；none=禁用技能；keep=不改技能配置 |
| `--agent-dir PATH` | 指定 Pi agent 目录（默认 `%PI_CODING_AGENT_DIR%` 或 `~/.pi/agent`） |
| `--uninstall` | 移除扩展、恢复 `settings.json` 备份、删除 curated 目录和配置 |

也可以在 `--uninstall` 之后仅删除 `skill-curated` 与扩展目录手动回退；备份文件为 `settings.json.bak.pi-turbo-<时间戳>`。

### 验证

```bash
node tests/extension.test.mjs                 # 13 个扩展单测
python benchmark/measure_prompt.py             # 跑一个极短 prompt 并统计系统提示词各段大小
python benchmark/analyze_pi.py --jsonl <session.jsonl>   # 统计一次 Pi 会话
```

---

## 仓库结构

```
pi-turbo/
├── apply.py                          # Pi 安装/卸载（stdlib only）
├── extension/pi-turbo/index.js       # Pi 扩展：执行协议 + 工具结果 nudges
├── apply_codex.py                    # Codex CLI 安装/卸载（协议注入 + 只删非 workbench 噪声，保留 purge* MCP）
├── codex/protocol.md                 # codex-turbo 执行协议正文
├── tests/extension.test.mjs          # Pi 扩展 node 单测（13 个）
├── tests/test_apply_codex.py         # codex-turbo 安装脚本测试（31 项检查）
├── benchmark/measure_prompt.py       # 系统提示词分段测量
├── benchmark/analyze_pi.py           # Pi 会话统计
├── benchmark/contest-2026-12-21.md   # 6 项全能竞赛：Pi vs Hermes
├── benchmark/codex-vs-pi-2026-12-21.md # 4 项全能对比：Pi vs Codex CLI
├── benchmark/ctf-pk-2026-12-21.md    # 高难度 CTF PK（45 分钟，方向不同）
├── benchmark/analyze_codex.py        # codex exec --json 事件流统计
├── docs/hermes-execution-port.md     # 从 Hermes 移植的执行纪律对照
├── docs/architecture.md              # 定位与分层：workbench 核心 vs pi-turbo 底层，兼容边界
├── docs/workbench-extraction.md      # 从 keeygeen-workbench 提取的验证/知识纪律对照
├── docs/codex-optimization.md        # codex-turbo：Codex CLI 优化说明与实测
├── LICENSE
└── README.md
```

## 设计原则与限制

- **不破坏 workbench**：Pi 侧不动 `purge-system-prompt.js`、`AGENTS.md`、`mcp.json`；Codex 侧不动 `purge-instructions.md` 原文、保留 `purge*` MCP 与 `AGENTS.md` 编排块。
- 不改模型、不改 API、不代理流量；只用 Pi 官方支持的扩展事件、settings、skill 目录机制与 Codex 配置字段。
- 所有改动可逆：`apply.py --uninstall` / `apply_codex.py --uninstall` 恢复。
- 提示是“软预算”：`tool_result` 只在结果尾部追加几十 token 的提醒；要硬拦截重复调用可设 `strictDuplicateBlock: true`。
- 扩展只对后续新会话生效（`/reload` 可热加载扩展，但 system prompt section 改动需要新会话）。
- 单次运行方差较大（同一任务前后差几秒到几十秒），上述数字为单次测量，建议多次取平均。

## 致谢

执行纪律与并行调用提示的思路来自 Hermes Agent 的系统提示设计（`PARALLEL_TOOL_CALL_GUIDANCE`、`TASK_COMPLETION_GUIDANCE`、`OPENAI_MODEL_EXECUTION_GUIDANCE`），以及 cline/cline#11514。

## License

MIT
