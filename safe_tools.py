"""Shared rule for what the agents' tools may do.

- Agent L asks it inside its own tools (`agent_l.py`).
- Agent C asks it from a hook that runs before Claude Code's built-in shell (`agent_c.py`).

This is a simple guardrail for a learning project, not full security.
"""

from pathlib import Path

# `sleep` is here so you can watch a command hit Agent L's time limit.
ALLOWED_COMMANDS = ["date", "ls", "pwd", "sleep", "wc"]

# Characters a shell uses to chain commands, redirect files or run a command inside another.
SHELL_OPERATORS = ";|&<>$`\n"


def why_blocked(command: str) -> str | None:
    """Return the reason a shell command is blocked, or None if it may run."""
    for char in SHELL_OPERATORS:
        if char in command:
            return "Blocked: run one simple command at a time, without ; | & < > $ or backticks."
    if ".env" in command.lower():
        return "Blocked: .env files hold API keys."
    words = command.split()
    if not words or words[0] not in ALLOWED_COMMANDS:
        return f"Blocked: the only allowed commands are {', '.join(ALLOWED_COMMANDS)}."
    return None


def is_secret_file(path: str) -> bool:
    """True for .env files, whose API keys would reach the model and the traces."""
    # resolve() follows links, so a link to .env is caught too.
    return Path(path).resolve().name.lower().startswith(".env")
