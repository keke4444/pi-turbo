// Unit tests for the pi-turbo extension (run: node tests/extension.test.mjs)
import assert from "node:assert/strict";
import piTurbo, { PROTOCOL_TEXT, SECTION_ID, fingerprint } from "../extension/pi-turbo/index.js";

function makeHarness() {
  const handlers = {};
  const pi = {
    on(name, fn) { (handlers[name] ||= []).push(fn); },
    registerTool() {}, registerCommand() {},
  };
  piTurbo(pi);
  const call = async (name, event, ctx) => {
    for (const fn of handlers[name] || []) {
      const r = await fn(event, ctx);
      if (r !== undefined) return r;
    }
  };
  return { handlers, call };
}

const result = (text = "ok") => ({ content: [{ type: "text", text }] });

let passed = 0;
function test(name, fn) { return fn().then(() => { passed++; console.log("  ok  " + name); }, (e) => { console.error("FAIL  " + name + "\n", e); process.exitCode = 1; }); }

const H = makeHarness();

await test("before_agent_start injects the protocol section", async () => {
  const event = { messageType: "user", prompt: "hi", systemPrompt: "base", systemPromptOptions: { sections: {} } };
  await H.call("before_agent_start", event);
  assert.equal(event.systemPromptOptions.sections[SECTION_ID], PROTOCOL_TEXT);
  assert.ok(PROTOCOL_TEXT.includes("Parallel tool calls"));
  assert.ok(PROTOCOL_TEXT.includes("Evidence and final answers"));
  assert.ok(PROTOCOL_TEXT.includes("Stall rule"));
});

await test("no nudge for the first calls", async () => {
  for (let i = 0; i < 5; i++) {
    const r = await H.call("tool_result", { toolName: "bash", input: { command: `echo ${i}` }, content: [{ type: "text", text: "ok" }], isError: false });
    assert.equal(r, undefined);
  }
});

await test("checkpoint nudge at call 6", async () => {
  const r = await H.call("tool_result", { toolName: "bash", input: { command: "echo 6" }, content: [{ type: "text", text: "ok" }], isError: false });
  assert.ok(r && Array.isArray(r.content));
  const text = r.content.map((c) => c.text || "").join("\n");
  assert.match(text, /\[pi-turbo\] efficiency checkpoint: 6\/20/);
});

await test("duplicate call nudge", async () => {
  await H.call("before_agent_start", { messageType: "user", systemPrompt: "b", systemPromptOptions: { sections: {} } });
  const inp = { command: "ls -la" };
  const r1 = await H.call("tool_result", { toolName: "bash", input: inp, content: result(), isError: false });
  assert.equal(r1, undefined);
  const r2 = await H.call("tool_result", { toolName: "bash", input: inp, content: result(), isError: false });
  const text = r2.content.map((c) => c.text || "").join("\n");
  assert.match(text, /duplicate tool call detected/);
});

await test("consecutive failure nudge", async () => {
  await H.call("before_agent_start", { messageType: "user", systemPrompt: "b", systemPromptOptions: { sections: {} } });
  await H.call("tool_result", { toolName: "bash", input: { command: "false 1" }, content: result("err"), isError: true });
  const r = await H.call("tool_result", { toolName: "bash", input: { command: "false 2" }, content: result("err"), isError: true });
  const text = r.content.map((c) => c.text || "").join("\n");
  assert.match(text, /2 consecutive tool failures/);
});

await test("probe streak nudge after 3 small python probes", async () => {
  await H.call("before_agent_start", { messageType: "user", systemPrompt: "b", systemPromptOptions: { sections: {} } });
  const cmd = "python - <<'PY'\nprint(1)\nPY";
  assert.equal(await H.call("tool_result", { toolName: "bash", input: { command: cmd }, content: result("1"), isError: false }), undefined);
  assert.equal(await H.call("tool_result", { toolName: "bash", input: { command: cmd.replace("1", "2") }, content: result("2"), isError: false }), undefined);
  const r = await H.call("tool_result", { toolName: "bash", input: { command: cmd.replace("1", "3") }, content: result("3"), isError: false });
  const text = r.content.map((c) => c.text || "").join("\n");
  assert.match(text, /3 small probe scripts in a row/);
});

await test("command shape repeated 4 times nudge", async () => {
  await H.call("before_agent_start", { messageType: "user", systemPrompt: "b", systemPromptOptions: { sections: {} } });
  let last;
  for (let i = 0; i < 4; i++) {
    last = await H.call("tool_result", {
      toolName: "bash",
      input: { command: `python -c "print('0123456789012345678901234567890123456789', ${i})"` },
      content: result("xxxx"),
      isError: false,
    });
  }
  const text = last.content.map((c) => c.text || "").join("\n");
  assert.match(text, /same command shape was repeated 4 times/);
});

await test("search guard nudges after 4 web searches", async () => {
  await H.call("before_agent_start", { messageType: "user", systemPrompt: "b", systemPromptOptions: { sections: {} } });
  let last;
  for (let i = 0; i < 4; i++) {
    last = await H.call("tool_result", {
      toolName: "bash",
      input: { command: `python -c "import requests; requests.get('https://www.baidu.com/s?wd=veryez${i}')"` },
      content: result("x".repeat(2000)),
      isError: false,
    });
  }
  const text = last.content.map((c) => c.text || "").join("\n");
  assert.match(text, /4 web-search\/fetch attempts/);
});

await test("bloat guard nudges after a large assistant reply", async () => {
  await H.call("before_agent_start", { messageType: "user", systemPrompt: "b", systemPromptOptions: { sections: {} } });
  await H.call("message_end", { message: { role: "assistant", usage: { output: 4200 } } });
  const r = await H.call("tool_result", { toolName: "bash", input: { command: "echo hi" }, content: result(), isError: false });
  const text = r.content.map((c) => c.text || "").join("\n");
  assert.match(text, /previous reply emitted 4200 output tokens/);
});

await test("strict duplicate block (opt-in)", async () => {
  process.env.PI_TURBO_STRICT = "1";
  const H2 = makeHarness();
  delete process.env.PI_TURBO_STRICT;
  const ev = { toolName: "bash", input: { command: "ls" } };
  assert.equal(await H2.call("tool_call", ev), undefined);
  const blocked = await H2.call("tool_call", { toolName: "bash", input: { command: "ls" } });
  assert.equal(blocked.block, true);
});

await test("parallel-batching nudge after many single-call turns", async () => {
  await H.call("before_agent_start", { messageType: "user", systemPrompt: "b", systemPromptOptions: { sections: {} } });
  for (let i = 0; i < 5; i++) {
    await H.call("message_end", { message: { role: "assistant", usage: { output: 10 }, content: [{ type: "toolCall", name: "bash" }] } });
  }
  let last;
  for (let i = 0; i < 8; i++) {
    last = await H.call("tool_result", { toolName: "bash", input: { command: `echo turn-${i}` }, content: result("ok"), isError: false });
  }
  const text = (last?.content || []).map((c) => c.text || "").join("\n");
  assert.match(text, /issued only ONE tool call/);
});

await test("stall guard nudges after 3 no-progress steps", async () => {
  await H.call("before_agent_start", { messageType: "user", systemPrompt: "b", systemPromptOptions: { sections: {} } });
  const same = "x".repeat(60);
  let last;
  for (let i = 0; i < 4; i++) {
    last = await H.call("tool_result", { toolName: "bash", input: { command: `echo stall-${i}` }, content: [{ type: "text", text: same }], isError: false });
  }
  const text = (last?.content || []).map((c) => c.text || "").join("\n");
  assert.match(text, /no new evidence/);
});

await test("fingerprint is key-order independent", async () => {
  assert.equal(fingerprint("bash", { a: 1, b: 2 }), fingerprint("bash", { b: 2, a: 1 }));
});

console.log(`\n${passed} tests passed`);
