# Minimal Agent Harness

A from-scratch, level-0 agent harness in Python using the Groq API. It runs a loop: the model asks for a shell command, you approve it, the harness runs it, and the result goes back to the model until it finishes.

Built for learning how harnesses work. For design details, see [ARCHITECTURE.md](ARCHITECTURE.md).

## Quickstart

```
pip install groq python-dotenv
```

Create a `.env` file:

```
GROQ_API=your_groq_key_here
MODEL=your_model_name_here
```

The model must support tool calling on Groq. Smaller models produce malformed tool calls more often, so try a larger one if you hit errors.

Run it:

```
python main.py
task> create hi.txt containing hello, then show it
```

## Project layout

```
agent/
├── .env
├── main.py       # entry point
├── config.py     # client + model settings
├── tools.py      # schemas + implementations + dispatch
├── context.py    # message history
└── loop.py       # agent loop + permission gate + logging
```

## Code

### config.py
```python
import os

from dotenv import load_dotenv
from groq import Groq

load_dotenv()
client = Groq(api_key=os.environ["GROQ_API"])
MODEL = os.environ["MODEL"]
```

### tools.py
```python
import subprocess

# What the model SEES: a description only, it does nothing by itself.
SCHEMAS = [{
    "type": "function",
    "function": {
        "name": "bash",
        "description": "Run a shell command and return its output.",
        "parameters": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
        },
    },
}]

# What actually RUNS: a plain Python function.
def run_bash(command):
    try:
        r = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=30)
        return (r.stdout + r.stderr)[:10000] or "(no output)"
    except subprocess.TimeoutExpired:
        return "Command timed out after 30s."

TOOLS = {"bash": run_bash}

def execute(name, args):
    if name not in TOOLS:
        return f"Unknown tool: {name}. Available tools: {', '.join(TOOLS)}"
    try:
        result = TOOLS[name](**args)
    except Exception as e:
        return f"Error: {type(e).__name__}: {e}"
    if result is None:
        return "OK (no output)"
    return str(result)
```

### context.py
```python
messages = []

MAX_TOOL_CHARS = 4000

def add_user(text):
    messages.append({"role": "user", "content": text})

def add_assistant(msg):
    entry = {"role": "assistant", "content": msg.content or ""}
    if msg.tool_calls:
        entry["tool_calls"] = [
            {
                "id": tc.id,
                "type": "function",
                "function": {"name": tc.function.name, "arguments": tc.function.arguments},
            }
            for tc in msg.tool_calls
        ]
    messages.append(entry)

def add_tool_result(tool_call_id, content):
    content = str(content)
    if len(content) > MAX_TOOL_CHARS:
        content = content[:MAX_TOOL_CHARS] + f"\n...[truncated {len(content) - MAX_TOOL_CHARS} chars]"
    messages.append({"role": "tool", "tool_call_id": tool_call_id, "content": content})
```

### loop.py
```python
import json
import os
import time

import groq

import context
from config import client, MODEL
from tools import SCHEMAS, execute

LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent_log.jsonl")
MAX_STEPS = 20
MAX_RETRIES = 3

def log(event):
    with open(LOG_FILE, "a") as f:
        f.write(json.dumps(event) + "\n")

def run(task):
    print("Logging to:", LOG_FILE)
    context.add_user(task)
    total_prompt = total_completion = 0
    retries = 0

    for step in range(1, MAX_STEPS + 1):
        t0 = time.time()
        try:
            resp = client.chat.completions.create(
                model=MODEL, messages=context.messages, tools=SCHEMAS
            )
        except groq.BadRequestError as e:
            # Server rejected a malformed tool call; tell the model and retry.
            retries += 1
            print(f"API rejected the request ({retries}/{MAX_RETRIES}): {e}")
            if retries > MAX_RETRIES:
                print("Giving up.")
                return
            context.add_user("Your last tool call was malformed. Try again with valid arguments.")
            continue
        latency = time.time() - t0

        msg = resp.choices[0].message
        u = resp.usage
        p = u.prompt_tokens if u else 0
        c = u.completion_tokens if u else 0
        total_prompt += p
        total_completion += c
        n_calls = len(msg.tool_calls) if msg.tool_calls else 0

        print(f"[step {step}] msgs_sent={len(context.messages)} prompt_tokens={p} "
              f"completion_tokens={c} latency={latency:.2f}s tool_calls={n_calls}")
        log({
            "step": step,
            "msgs_sent": len(context.messages),
            "prompt_tokens": p,
            "completion_tokens": c,
            "latency_s": round(latency, 3),
            "tool_calls": [{"name": tc.function.name, "args": tc.function.arguments}
                           for tc in (msg.tool_calls or [])],
            "text": msg.content,
        })

        context.add_assistant(msg)

        if not msg.tool_calls:  # model is done
            print(msg.content)
            print(f"[total] steps={step} prompt={total_prompt} completion={total_completion}")
            return

        for tc in msg.tool_calls:
            name = tc.function.name
            try:
                args = json.loads(tc.function.arguments)
            except json.JSONDecodeError as e:
                context.add_tool_result(tc.id, f"Error: arguments were not valid JSON: {e}")
                continue

            print(f"{name}: {args}")
            if input("run? [y/N] ").lower() == "y":
                out = execute(name, args)
            else:
                out = "User denied this command."
            log({"step": step, "tool_result_chars": len(str(out)), "output": str(out)[:500]})
            context.add_tool_result(tc.id, out)

    print(f"Stopped: reached MAX_STEPS ({MAX_STEPS}).")
```

### main.py
```python
from loop import run

if __name__ == "__main__":
    run(input("task> "))
```

## Reading the logs

Each run prints a line per step and appends JSON lines to `agent_log.jsonl` (next to `loop.py`):

```
[step 1] msgs_sent=1 prompt_tokens=180 completion_tokens=25 latency=0.4s tool_calls=1
[step 2] msgs_sent=3 prompt_tokens=230 completion_tokens=20 latency=0.5s tool_calls=1
[step 3] msgs_sent=5 prompt_tokens=290 completion_tokens=15 latency=0.5s tool_calls=0
```

(Numbers are illustrative.) Watch `prompt_tokens` climb: the full history is resent every step. A sudden jump means a tool dumped a lot of output.

## Known limitations

- `run_bash` ignores exit codes, so a silent failure looks like success.
- No system prompt.
- Only one tool (raw bash).
- No sandboxing. `shell=True` gives the model everything your user account can do, so run this in a scratch directory or container.
- History only grows. Large tool outputs are truncated, but old messages are never trimmed or summarized.

## Roadmap

1. Add a system prompt.
2. Replace raw bash with `read_file` / `write_file` / `edit_file` tools.
3. Include the exit code in `run_bash` output.
4. Add an evaluation script that runs a set of tasks and scores success.
5. Add sandboxing (e.g. Docker) and a permission policy.
6. Document design tradeoffs and what failed, with before/after token numbers from the logs.