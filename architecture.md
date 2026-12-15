# Architecture Notes

How the harness works and why it's built this way. For setup and code, see [README.md](README.md).

## 1. What is an agent harness?

The software scaffolding around a language model that turns it from a text-in/text-out system into something that can act. The model supplies reasoning; the harness supplies everything else.

**agent = model + harness**

The core is a loop: send context to the model, let it request an action, execute the action, feed the result back, repeat until the model stops requesting actions. Typical harness parts: tools, context management, permissions, state/memory, orchestration.

## 2. Components

```
CONFIG         client, MODEL
   │
TOOL REGISTRY  schemas (what the model sees) + functions (what runs)
   │
STATE          context.messages (the only memory)
   │
THE LOOP
 a. call model  ──► Groq
 b. save reply to state
 c. no tool calls? print, exit
 d. permission gate (y/N)
 e. execute tool
 f. save result to state ──► back to (a)
```

Dependencies flow one way:

```
main.py ──► loop.py ──► tools.py
               ├──► context.py
               └──► config.py
```

`tools.py` and `context.py` never import from `loop.py`. `loop.py` is the only file that knows about everything else.

| File | Responsibility |
|---|---|
| `config.py` | Connection and model choice |
| `tools.py` | Tool schemas, tool functions, dispatch |
| `context.py` | Message history: the single gate for writes |
| `loop.py` | Orchestration, permission gate, logging |
| `main.py` | Entry point |

## 3. Flow of one run

Example task: "create hi.txt containing hello, then show it."

| Pass | Model returns | Harness does | History after |
|---|---|---|---|
| 1 | tool call: `bash {"command": "echo hello > hi.txt"}` | asks permission, runs it, stores `(no output)` | user, assistant, tool |
| 2 | tool call: `bash {"command": "cat hi.txt"}` | asks permission, runs it, stores `hello` | + assistant, tool |
| 3 | plain text answer | no tool calls, so print and return | + assistant |

If a task needs no tool, the model answers in prose on pass 1 and the loop exits. It behaves like a plain chatbot; the loop only matters when the model requests a tool.

## 4. Tools

A tool is a plain Python function that does something and returns a string.

- The **schema** is only a description the model reads.
- The **function** is what executes.
- `subprocess.run` is not the tool. It's a call used *inside* the `bash` tool. Other tools might use `open()`, `requests`, or nothing special at all.
- The model never runs anything. It writes text requesting a call, and the harness decides whether to run it.

Chain of events:

```
model asks for "bash"
  └─ execute("bash", args)          # lookup
       └─ run_bash(command)         # the tool
            └─ subprocess.run(...)  # library call inside it
                 └─ OS shell
```

To add a tool: write the function, add a schema entry, add it to the `TOOLS` dict.

## 5. How results reach the model

1. `execute()` runs the function and gets a return value.
2. `context.add_tool_result()` appends it to `messages` as a `role: "tool"` message, tagged with the call's `tool_call_id`. Nothing is sent to the model yet.
3. The loop returns to the top. The next `client.chat.completions.create(...)` sends the **whole** history, now ending with that result.
4. The model is stateless, so this resend is the only way it "remembers."

Only the new tool result is appended; the user's task and the model's tool call are already in the list. The history is sent as structured messages, and only each tool result's content is a plain string.

Every Python function returns something (`None` if there's no `return`). Tools should return a status string like `"Wrote 12 chars to hi.txt"`, and `execute()` normalizes `None` and non-strings as a safety net.

## 6. Errors are just text

The model has no separate error channel. Failures must be converted to text and put in the history, because the model can only recover from what it can read. Anything that crashes the script is a failure the model never sees.

| Failure | Where it's caught |
|---|---|
| Unknown tool name | `execute()` returns `Unknown tool: ...` plus the valid names |
| Wrong argument names | `try/except` in `execute()` |
| Malformed JSON arguments | `json.JSONDecodeError` catch in `loop.py` |
| Provider rejects a malformed tool call | `groq.BadRequestError` catch, then a corrective user message |
| Command fails or times out | stderr or timeout string from `run_bash` |
| User presses `n` | `"User denied this command."` |

Retries and total steps are capped so a confused model can't loop forever.

## 7. The history is the core component

The history is the only thing the model sees, so its quality strongly drives correctness (alongside model strength, tool design, and the system prompt).

Build priorities, in order:

1. **One gate for writes.** All changes go through `context.add_*`. Every later feature (truncation, counting, saving) hooks in here.
2. **Valid structure.** Valid roles, every tool message matches an earlier tool call, every call gets a result, content is strings. Any trimming must preserve these. A common bug is deleting an assistant message but leaving its tool result orphaned.
3. **Normalized inputs.** Stringify, handle `None`, cap length, and tell the model when output was truncated.
4. **Measurement.** Use the token logs to see growth.
5. **Overflow policy** (only when measurement shows a need): truncate big outputs, then drop old messages (keep the first task and the latest N), then summarize.
6. **Persistence.** Save and replay sessions.

Failure modes:
- **Too little:** the model repeats work or contradicts itself.
- **Too much:** signal gets buried and cost rises.
- **Noisy:** failed attempts pull the model off track.
- **Wrong:** mistaken results get built upon.

## 8. Observability

Each step logs messages sent, prompt and completion tokens, latency, tool calls, and tool output.

- `msgs_sent` grows by 2+ per step.
- `prompt_tokens` grows with it, because the full history is resent each pass. Total cost grows roughly quadratically with steps.
- `completion_tokens` stays small and flat.
- A jump in `prompt_tokens` marks a step where a tool returned a lot of output.

## 9. From barebones to production

- **Level 0 (this project):** loop, one tool, message list, y/N prompt.
- **Level 1, usable:** system prompt, dedicated file tools, iteration cap, error handling and retries, streaming.
- **Level 2, reliable:** context compaction, planning/todo state, project instruction files (e.g. `AGENTS.md`), session persistence, tracing.
- **Level 3, safe:** permission rules, sandboxing, secret handling, prompt-injection defenses, undo via git snapshots.
- **Level 4, capable:** subagents, MCP tool servers, web tools, skills/plugins, hooks, long-term memory, model routing.
- **Level 5, operable:** evaluation suite, cost budgets, dashboards, multiple interfaces, auth and audit logs, versioned rollouts.

## 10. Further reading

These are mostly recent preprints, so treat their taxonomies as one group's proposal, not a settled standard.

- "Agent Harness for Large Language Model Agents: A Survey": defines a harness as six parts (execution loop, tool registry, context manager, state store, lifecycle hooks, evaluation interface)
- "From Question Answering to Task Completion: A Survey on Agent System and Harness Design" (arXiv 2606.20683)
- "Harness Engineering for LLM Agents"
- "Code as Agent Harness" (arXiv 2605.18747)
- Foundations: ReAct (2023), Toolformer (2023), SWE-agent (2024), OpenHands (2025), AIOS (2025)

Open-source harnesses worth reading: Codex CLI, OpenCode, Gemini CLI, Hermes, Cline, LangChain Deep Agents, OpenClaw, Omnigent. Check each repo's license before building on it.