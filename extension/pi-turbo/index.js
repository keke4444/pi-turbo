// pi-turbo: execution-efficiency extension for the Pi coding agent.
//
// Behaviour only touches prompts and tool results; it does not replace tools,
// providers or the agent loop.
//
// Config: <agent-dir>/pi-turbo.json (all keys optional):
//   systemSection, budget, duplicateGuard, errorGuard, probeGuard,
//   commandShapeGuard, searchGuard, bloatGuard, strictDuplicateBlock
//
// Environment overrides: PI_TURBO_BUDGET, PI_TURBO_STRICT=1,
//   PI_TURBO_DISABLE_SECTION=1, PI_TURBO_CONFIG=/path/to/pi-turbo.json

import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const SECTION_ID = "turbo_protocol";

export const PROTOCOL_TEXT = `## Execution Protocol (pi-turbo)

Wall-clock time is dominated by the number of model round-trips and per-call tool overhead; answer quality is dominated by whether you actually exercised and verified the result. Optimize for FEWEST round-trips AND verified completeness.

### Parallel tool calls
When you need several pieces of information that don't depend on each other, request them together in ONE assistant message (multiple tool calls in the same turn) instead of one tool call per turn. Pi runs independent bash/read/write calls concurrently and batching avoids resending the whole conversation on every extra round-trip. Only serialize calls when a later call genuinely depends on an earlier call's result (e.g. you must read a file before you can edit it). When in doubt and the calls are independent, batch them.

### Batch first (bash)
Combine independent reads, searches and commands into ONE bash call (e.g. a single \`python - <<'PY' ... PY\` or bash script that extracts, inspects, analyzes and verifies). Never spend a whole round-trip on one trivial command (\`ls\`, \`which\`, \`cat\`, \`file\`, \`readelf\`, \`strings\`).

### Plan, reuse, stay compact
Plan the full pipeline in one reasoning pass, then run it with as few calls as possible. Write a reusable script to a file ONCE and call it with different arguments; never paste long scripts or raw disassembly into the reply. Print only compact summaries (<= 40 lines). If a tool fails, diagnose the root cause inside the next consolidated script; never retry the same approach more than twice.

### Execution discipline
- Use tools for anything factual or computational: arithmetic, hashes, encodings, file contents, system state, dates. Never answer these from memory or mental math.
- Keep calling tools until (1) the task is complete AND (2) the result is verified. Do not stop early when another tool call would materially improve the result. If a tool returns empty, partial, or suspiciously narrow output, retry with a broader or different strategy before concluding.
- Complete the deliverable: when asked to build, fix, solve or verify something, the deliverable is a working artifact backed by real tool output - not a plan, description or stub. Exercise the code/exploit you wrote on real inputs and check the requirements stated in the prompt.
- Verify before finalizing: check every requirement in the request against tool output. For answers derived from an exploit or script (flags, keys, hashes), confirm through the program's own check (e.g. it prints Correct / accepts the input) or the remote service; never claim a result is valid unless you tested it, and never present an unverified guess as an equivalent solution.
- If blocked (network, missing dependency, broken tool), say so plainly and try an alternative; report what remains unverified rather than inventing a result.
- Do not hunt for writeups: solve the task from the provided files. At most 2-3 targeted web lookups total; never loop over multiple search engines.
- Finish with a concise report: per-item results, then what was verified and what remains unverified/blocked.`;

export const DEFAULT_CONFIG = {
  systemSection: true,
  budget: 20,
  duplicateGuard: true,
  errorGuard: true,
  probeGuard: true,
  commandShapeGuard: true,
  searchGuard: true,
  bloatGuard: true,
  strictDuplicateBlock: false,
};

const SEARCH_RE =
  /(baidu\.com|bing\.com|duckduckgo\.com|google\.com\/search|grep\.app|search\.brave|sogou\.com|yandex\.|so\.com\/s|startpage\.com)/i;

function truthy(v, dflt) {
  if (typeof v === "boolean") return v;
  if (typeof v === "string") return ["1", "true", "yes", "on"].includes(v.trim().toLowerCase());
  return v == null ? dflt : Boolean(v);
}

export function agentDir() {
  return process.env.PI_CODING_AGENT_DIR
    ? path.resolve(process.env.PI_CODING_AGENT_DIR)
    : path.join(os.homedir(), ".pi", "agent");
}

export function loadConfig() {
  const cfg = { ...DEFAULT_CONFIG };
  try {
    const file = process.env.PI_TURBO_CONFIG || path.join(agentDir(), "pi-turbo.json");
    if (fs.existsSync(file)) {
      const raw = JSON.parse(fs.readFileSync(file, "utf8"));
      for (const k of Object.keys(DEFAULT_CONFIG)) {
        if (k in raw) cfg[k] = raw[k];
      }
    }
  } catch {
    /* keep defaults */
  }
  if (process.env.PI_TURBO_BUDGET && /^\d+$/.test(process.env.PI_TURBO_BUDGET.trim())) {
    cfg.budget = Math.max(1, parseInt(process.env.PI_TURBO_BUDGET.trim(), 10));
  }
  if (truthy(process.env.PI_TURBO_STRICT, false)) cfg.strictDuplicateBlock = true;
  if (truthy(process.env.PI_TURBO_DISABLE_SECTION, false)) cfg.systemSection = false;
  cfg.systemSection = truthy(cfg.systemSection, true);
  cfg.strictDuplicateBlock = truthy(cfg.strictDuplicateBlock, false);
  for (const k of ["duplicateGuard", "errorGuard", "probeGuard", "commandShapeGuard", "searchGuard", "bloatGuard"]) {
    cfg[k] = truthy(cfg[k], true);
  }
  const b = Number(cfg.budget);
  cfg.budget = Number.isFinite(b) && b > 0 ? Math.floor(b) : 20;
  return cfg;
}

function freshState() {
  return {
    calls: 0,
    perTool: new Map(),
    seen: new Set(),
    preSeen: new Set(),
    errorStreak: 0,
    probeStreak: 0,
    lastProbeNudge: 0,
    shapeCounts: new Map(),
    shapeNudged: new Set(),
    searchCount: 0,
    lastSearchNudge: 0,
    lastBloatNudge: 0,
    lastOutTokens: 0,
    lastCmd: "",
    assistantToolCounts: [],
    lastParallelNudge: 0,
  };
}

function stableStringify(v) {
  if (v === null || typeof v !== "object") return JSON.stringify(v);
  if (Array.isArray(v)) return "[" + v.map(stableStringify).join(",") + "]";
  return "{" + Object.keys(v).sort().map((k) => JSON.stringify(k) + ":" + stableStringify(v[k])).join(",") + "}";
}

export function fingerprint(toolName, input) {
  let blob;
  try {
    blob = stableStringify(input ?? {});
  } catch {
    blob = String(input);
  }
  return toolName + "\u0000" + blob;
}

function contentText(content) {
  if (typeof content === "string") return content;
  if (!Array.isArray(content)) return "";
  return content
    .map((c) => (c && typeof c === "object" && typeof c.text === "string" ? c.text : ""))
    .filter(Boolean)
    .join("\n");
}

function appendNudge(content, text) {
  const block = { type: "text", text: `\n[pi-turbo] ${text}` };
  if (Array.isArray(content)) return [...content, block];
  if (typeof content === "string" && content) return [{ type: "text", text: content }, block];
  return [block];
}

export default function piTurbo(pi) {
  const cfg = loadConfig();
  let state = freshState();

  function nudgesFor(toolName, input, resultText, isError) {
    const nudges = [];
    const calls = state.calls;

    // duplicate exact call
    if (cfg.duplicateGuard) {
      const fp = fingerprint(toolName, input);
      if (state.seen.has(fp)) {
        nudges.push(
          "duplicate tool call detected (same tool + same arguments). Do not repeat it; change the approach or answer with what you have."
        );
      }
    }

    // error streak
    if (cfg.errorGuard) {
      if (isError) state.errorStreak += 1;
      else state.errorStreak = 0;
      if (state.errorStreak >= 2) {
        nudges.push(
          `${state.errorStreak} consecutive tool failures. Stop retrying; diagnose the root cause and write ONE corrected consolidated script instead.`
        );
      }
    }

    const isBash = toolName === "bash";
    const cmd = isBash && input && typeof input.command === "string" ? input.command : "";

    if (isBash && cmd) {
      // probe-script streak: small python heredoc / -c one-liners with small output
      if (cfg.probeGuard) {
        const isProbe =
          /python/i.test(cmd) && (cmd.includes("<<") || /\s-c\s/.test(cmd)) && cmd.length < 700 && resultText.length < 1800;
        if (isProbe) state.probeStreak += 1;
        else if (cmd.length >= 300 || resultText.length >= 1800) state.probeStreak = 0;
        if (state.probeStreak >= 3 && state.probeStreak - state.lastProbeNudge >= 3) {
          state.lastProbeNudge = state.probeStreak;
          nudges.push(
            `you have run ${state.probeStreak} small probe scripts in a row (each is a full API round-trip). Stop probing one offset/address at a time: write ONE reusable script file and call it with different arguments, or do a single compact scan; print at most 40 lines of results.`
          );
        }
      }
      // repeated command shape
      if (cfg.commandShapeGuard && cmd.length > 20) {
        const shape = cmd.replace(/\s+/g, " ").trim().slice(0, 48);
        const n = (state.shapeCounts.get(shape) || 0) + 1;
        state.shapeCounts.set(shape, n);
        if ([4, 8, 12].includes(n) && !state.shapeNudged.has(shape)) {
          state.shapeNudged.add(shape);
          nudges.push(
            `the same command shape was repeated ${n} times in this session. Consolidate the loop into ONE script that computes the complete result in a single run.`
          );
        }
      }
      // search-engine spiral guard
      if (cfg.searchGuard && SEARCH_RE.test(cmd)) {
        state.searchCount += 1;
        if (state.searchCount >= 4 && state.searchCount - state.lastSearchNudge >= 4) {
          state.lastSearchNudge = state.searchCount;
          nudges.push(
            `you have issued ${state.searchCount} web-search/fetch attempts. Stop looking for writeups or hints and solve the task directly from the provided files; use at most one more targeted lookup if truly needed.`
          );
        }
      }
    }

    // output-bloat guard (from the previous assistant message's usage)
    if (cfg.bloatGuard && state.lastOutTokens >= 1500 && (state.lastBloatNudge === 0 || calls - state.lastBloatNudge >= 2)) {
      state.lastBloatNudge = calls;
      const est = Math.floor(state.lastOutTokens / 90) + 1;
      nudges.push(
        `your previous reply emitted ${state.lastOutTokens} output tokens (~${est}s of generation). Keep replies compact: never paste long scripts or disassembly into the reply; write a script file once with a short command, reuse it with arguments, and print <= 40 lines.`
      );
    }

    // parallel-batching nudge (Hermes-style): persistent single-call turns
    const turns = state.assistantToolCounts;
    if (turns.length >= 5 && calls >= 8 && calls - state.lastParallelNudge >= 8) {
      const single = turns.filter((n) => n === 1).length;
      if (single / turns.length >= 0.7) {
        state.lastParallelNudge = calls;
        nudges.push(
          `${single} of your last ${turns.length} tool-using turns issued only ONE tool call. If the next steps are independent, put them together in the SAME assistant message as multiple tool calls - Pi runs independent calls concurrently and each single-call turn resends the whole conversation.`
        );
      }
    }

    // budget checkpoints
    const budget = cfg.budget;
    const checkpoints = new Set([6, 10, 14, budget]);
    const over = calls - budget;
    if (over > 0 && over % 5 === 0) checkpoints.add(calls);
    if (checkpoints.has(calls)) {
      if (calls < budget) {
        nudges.push(
          `efficiency checkpoint: ${calls}/${budget} tool calls in this session. Batch the remaining independent steps into ONE consolidated command, or issue independent tool calls together in parallel.`
        );
      } else if (calls === budget) {
        nudges.push(
          `tool budget reached (${budget}). Hard stop on exploration: run at most ONE consolidated verification and deliver the final answer now.`
        );
      } else {
        nudges.push(`over tool budget (${calls}/${budget}). Deliver the final answer now with the best available evidence.`);
      }
    }
    return nudges;
  }

  pi.on("session_start", async () => {
    state = freshState();
  });

  pi.on("before_agent_start", async (event) => {
    if (event && event.messageType === "user") state = freshState();
    const options = event && event.systemPromptOptions;
    if (!cfg.systemSection) return;
    if (options && options.sections && typeof options.sections === "object") {
      options.sections[SECTION_ID] = PROTOCOL_TEXT;
      return;
    }
    return {
      systemPrompt: (event && event.systemPrompt ? event.systemPrompt + "\n\n" : "") + `<${SECTION_ID}>\n${PROTOCOL_TEXT}\n</${SECTION_ID}>`,
    };
  });

  pi.on("message_end", async (event) => {
    try {
      const msg = event && event.message;
      if (!msg || msg.role !== "assistant") return;
      const u = msg.usage || {};
      const out = Number(u.output ?? u.output_tokens ?? u.completion_tokens ?? u.outputTokens ?? 0);
      if (Number.isFinite(out) && out > 0) state.lastOutTokens = out;
      const content = Array.isArray(msg.content) ? msg.content : [];
      const nTools = content.filter((c) => c && c.type === "toolCall").length;
      if (nTools > 0) {
        state.assistantToolCounts.push(nTools);
        if (state.assistantToolCounts.length > 50) state.assistantToolCounts.shift();
      }
    } catch {
      /* ignore */
    }
  });

  pi.on("tool_call", async (event) => {
    try {
      if (!cfg.strictDuplicateBlock) return;
      const fp = fingerprint(event.toolName, event.input);
      if (state.preSeen.has(fp)) {
        return {
          block: true,
          reason: "pi-turbo strict mode: identical tool call already executed this session. Change the approach instead of repeating it.",
        };
      }
      state.preSeen.add(fp);
    } catch {
      return;
    }
  });

  pi.on("tool_result", async (event) => {
    try {
      const toolName = String(event.toolName || "?");
      const input = event.input ?? {};
      const fp = fingerprint(toolName, input);
      state.calls += 1;
      state.perTool.set(toolName, (state.perTool.get(toolName) || 0) + 1);
      const resultText = contentText(event.content);
      const nudges = nudgesFor(toolName, input, resultText, Boolean(event.isError));
      state.seen.add(fp);
      if (!nudges.length) return;
      return { content: appendNudge(event.content, nudges.join(" ")) };
    } catch {
      return;
    }
  });
}
