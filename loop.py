# loop.py
import json
import time

import context
from config import client, MODEL
from tools import SCHEMAS, execute

LOG_FILE = "agent_log.jsonl"

def log(event):
    with open(LOG_FILE, "a") as f:
        f.write(json.dumps(event) + "\n")

def run(task):
    context.add_user(task)
    total_prompt = total_completion = 0
    step = 0

    while True:
        step += 1
        t0 = time.time()
        resp = client.chat.completions.create(
            model=MODEL, messages=context.messages, tools=SCHEMAS
        )
        latency = time.time() - t0

        msg = resp.choices[0].message
        u = resp.usage
        total_prompt += u.prompt_tokens
        total_completion += u.completion_tokens
        n_calls = len(msg.tool_calls) if msg.tool_calls else 0

        print(
            f"[step {step}] msgs_sent={len(context.messages)} "
            f"prompt_tokens={u.prompt_tokens} completion_tokens={u.completion_tokens} "
            f"latency={latency:.2f}s tool_calls={n_calls}"
        )
        log({
            "step": step,
            "msgs_sent": len(context.messages),
            "prompt_tokens": u.prompt_tokens,
            "completion_tokens": u.completion_tokens,
            "latency_s": round(latency, 3),
            "tool_calls": [
                {"name": tc.function.name, "args": tc.function.arguments}
                for tc in (msg.tool_calls or [])
            ],
            "text": msg.content,
        })

        context.add_assistant(msg)

        if not msg.tool_calls:
            print(msg.content)
            print(f"[total] steps={step} prompt={total_prompt} completion={total_completion}")
            return

        for tc in msg.tool_calls:
            name = tc.function.name
            args = json.loads(tc.function.arguments)
            print(f"{name}: {args}")
            if input("run? [y/N] ").lower() == "y":
                out = execute(name, args)
            else:
                out = "User denied this command."
            log({"step": step, "tool_result_chars": len(out), "output": out[:500]})
            context.add_tool_result(tc.id, out)