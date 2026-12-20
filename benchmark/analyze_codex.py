#!/usr/bin/env python3
"""Summarize a `codex exec --json` event stream (JSONL).

Usage: python benchmark/analyze_codex.py --jsonl <events.jsonl> [--stderr <stderr.log>]
"""
import argparse
import collections
import json


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jsonl", required=True)
    ap.add_argument("--stderr", default=None)
    args = ap.parse_args()

    events = collections.Counter()
    items = collections.Counter()
    usage_total = {"input_tokens": 0, "cached_input_tokens": 0, "cache_write_input_tokens": 0,
                   "output_tokens": 0, "reasoning_output_tokens": 0}
    turns = 0
    cmds = []
    messages = []
    thread = None
    for line in open(args.jsonl, encoding="utf-8", errors="replace"):
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
        except Exception:
            continue
        t = e.get("type")
        events[t] += 1
        if t == "thread.started":
            thread = e.get("thread_id")
        elif t == "turn.completed":
            turns += 1
            u = e.get("usage") or {}
            for k in usage_total:
                usage_total[k] += int(u.get(k) or 0)
        elif t in ("item.started", "item.completed"):
            it = e.get("item") or {}
            itype = it.get("type")
            items[(t, itype)] += 1
            if t == "item.completed" and itype == "agent_message":
                messages.append(it.get("text", ""))
            if t == "item.completed" and itype == "command_execution":
                cmds.append(it)

    tool_calls = sum(n for (t, it), n in items.items() if t == "item.completed" and it in ("command_execution", "mcp_tool_call", "file_change"))
    prompt_tokens = usage_total["input_tokens"]
    print(f"thread={thread} turns={turns} events={dict(events)}")
    print(f"items={dict(items)}")
    print(f"tool_calls={tool_calls} commands={len(cmds)} agent_messages={len(messages)}")
    print(f"usage={usage_total} prompt_tokens={prompt_tokens} cached_ratio="
          f"{(usage_total['cached_input_tokens'] / prompt_tokens if prompt_tokens else 0):.1%}")
    if cmds:
        for c in cmds[:10]:
            cmd = " ".join(str(c.get("command", "")).split())[:120]
            print(f"  cmd[{c.get('status', '?')}] {cmd}")
    if messages:
        last = " ".join(messages[-1].split())
        print(f"final_message({len(messages[-1])} chars): {last[:300]}")


if __name__ == "__main__":
    main()
