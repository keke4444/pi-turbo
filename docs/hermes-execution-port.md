# Hermes execution discipline → Pi (what was ported)

Source: `hermes-agent/agent/prompt_builder.py` (constants `PARALLEL_TOOL_CALL_GUIDANCE`,
`TASK_COMPLETION_GUIDANCE`, `OPENAI_MODEL_EXECUTION_GUIDANCE`) and `agent/system_prompt.py`
(where those blocks are appended to the cached system prompt).

Pi has no such sections out of the box; pi-turbo registers an extension that adds one
`turbo_protocol` section (`before_agent_start`, cache-friendly section diffing described in
Pi's `docs/extensions.md`).

| Hermes block | Hermes idea | Adapted in `turbo_protocol` |
|---|---|---|
| `PARALLEL_TOOL_CALL_GUIDANCE` | Independent calls go in one assistant turn; runtime executes them concurrently; serialise only when a later call depends on an earlier result | "Parallel tool calls" section, plus a runtime nudge when most turns are single-call |
| `TASK_COMPLETION_GUIDANCE` | Deliverable is a working artifact backed by real tool output, not a stub/plan; failures stated honestly; never fabricate | "Execution discipline" bullets 3, 5, 6 |
| `OPENAI_MODEL_EXECUTION_GUIDANCE` — `<tool_persistence>` | Keep calling tools until complete AND verified; retry empty/narrow results with a broader strategy | bullets 2, 3 |
| — `<mandatory_tool_use>` | Arithmetic, hashes, encodings, system state: always use a tool, never from memory | bullet 1 |
| — `<prerequisite_checks>` | Resolve dependencies before acting | "Plan, reuse" + "Only serialize when dependent" |
| — `<verification>` | Check correctness/grounding/format/completion before finalising; "done" means every criterion verified | bullet 4 ("Verify before finalizing") |
| — `<external_state_verification>` | Verify state-changing effects by reading back; declared totals are assertions | bullet 4 (confirm via program's own check / remote service) |
| — `<literal_preservation>` | Preserve identifiers, commands and values exactly | kept implicitly ("never claim a result is valid unless you tested it", no normalising of tokens) |
| — `<missing_context>` | Missing context: use tools instead of guessing; state blockers honestly | bullets 2, 5 |
| Hermes `parallel_tool_call_guidance` + Hermes-turbo efficiency plugin | Batch-first, anti-probe, error streaks, command-shape repetition, output-bloat guard, tool budget checkpoints | `tool_result` nudges in `extension/pi-turbo/index.js` |

Not ported on purpose:

- Hermes' skill memory/curator prompts — Pi has no equivalent memory tool and they cost tokens.
- Hermes' platform-specific hints (Telegram/Discord etc.).
- Any change to Pi's tool surface, providers or loop.
