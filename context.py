# context.py
messages = []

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
    messages.append({"role": "tool", "tool_call_id": tool_call_id, "content": content})