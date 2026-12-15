# agent.py
import json
import os
import subprocess

from dotenv import load_dotenv
from groq import Groq

load_dotenv()
client = Groq(api_key=os.environ["GROQ_API"])
MODEL = os.environ["MODEL"]

tools = [{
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

def run_bash(command):
    try:
        r = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=30)
        return (r.stdout + r.stderr)[:10000] or "(no output)"
    except subprocess.TimeoutExpired:
        return "Command timed out after 30s."

messages = [{"role": "user", "content": input("task> ")}]

while True:
    resp = client.chat.completions.create(model=MODEL, messages=messages, tools=tools)
    msg = resp.choices[0].message

    assistant_msg = {"role": "assistant", "content": msg.content or ""}
    if msg.tool_calls:
        assistant_msg["tool_calls"] = [
            {
                "id": tc.id,
                "type": "function",
                "function": {"name": tc.function.name, "arguments": tc.function.arguments},
            }
            for tc in msg.tool_calls
        ]
    messages.append(assistant_msg)

    if not msg.tool_calls:  # model is done
        print(msg.content)
        break

    for tc in msg.tool_calls:
        cmd = json.loads(tc.function.arguments)["command"]
        print(f"$ {cmd}")
        if input("run? [y/N] ").lower() == "y":
            out = run_bash(cmd)
        else:
            out = "User denied this command."
        messages.append({"role": "tool", "tool_call_id": tc.id, "content": out})