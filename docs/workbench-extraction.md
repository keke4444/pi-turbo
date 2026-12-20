# keeygeen-workbench → pi-turbo (what was extracted)

Source: local copy of `keke4444/keeygeen-workbench` (`C:\Users\q\keeygeen-workbench`).
Workbench is a methodology/orchestration repo; what transfers cheaply to Pi is its
**verification and knowledge discipline** plus two shared skills.

| Workbench source | Idea | Extracted into pi-turbo |
|---|---|---|
| `KNOWLEDGE_METHODS.md` §5, `skills/shared/verification-ledger/SKILL.md` | Separate execution / knowledge / conclusion states; candidate only becomes `verified` after an accepted receipt or reproduced check; validate format/prefix/placeholders/low-confidence OCR | `turbo_protocol` → **Evidence and final answers** bullet 2–3 (candidate ≠ answer; literal validation against raw tool output, exact chars/case/prefix; one missing/extra char = wrong answer) + skill `verification-ledger` in curated list |
| `KNOWLEDGE_METHODS.md` §2–4, `skills/shared/knowledge-retrieval/SKILL.md` | Pointer-first retrieval: search returns pointers, read the source, hits are hints not evidence, strip historical answers | `turbo_protocol` bullet 4 + skill `knowledge-retrieval` in curated list |
| `KNOWLEDGE_METHODS.md` §7 | Hallucination review checks candidates against tool output, not model confidence | Covered by bullet 3 (literal validation against raw tool output) |
| `KNOWLEDGE_METHODS.md` §8 | Stalls: short window (3 steps with no new evidence) triggers a different strategy instead of retrying | `turbo_protocol` **Stall rule** + new `stallGuard` runtime nudge: 3 consecutive no-progress tool results (error / empty / repeated long output) → strategy-change reminder |
| `NATIVE_FIRST.md` | Augmentation must not replace host identity/tools; keep additions small | Extension stays a prompt section + tool-result nudges only; no tool/provider/loop changes |
| `skills/shared/independent-review/SKILL.md` | Independent reviewer prompt with raw evidence only, confirm/challenge | Not extracted as a skill (file is GBK-encoded, garbled in Pi's UTF-8 skill index); its core idea is folded into bullet 3: verify against raw output, never against model confidence |

Deliberately not extracted:
- Orchestration runtime / task board / MCP servers — Pi has no in-session subagent tool; the board is heavier than Pi's prompt budget needs.
- The full `rules/*.md` refusal contracts — Pi's prompt budget matters more than duplicating an existing rule layer.
- `skills/dsh-redteam` (150 skills) — would re-bloat the skills index that pi-turbo just cut by 76%.
