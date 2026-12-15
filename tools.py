import subprocess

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

def run_bash(command):
    try:
        r = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=30)
        return (r.stdout + r.stderr)[:10000] or "(no output)"
    except subprocess.TimeoutExpired:
        return "Command timed out after 30s."

TOOLS = {"bash": run_bash}

def execute(name, args):
    if name not in TOOLS:
        return f"Unknown tool: {name}"
    return TOOLS[name](**args)