"""
Writer Module - Turns a briefing into notes with Claude

Runs Claude Code headless (`claude -p`), so drafting uses the user's Claude
subscription. The call is isolated: no tools, and none of the user's own
settings, memory or project files.
"""

import json
import os
import subprocess
import tempfile
from pathlib import Path

GUIDE_PATH = Path(__file__).with_name("notes_guide.md")

TIMEOUT_SECONDS = 600

# Any of these would send the call to a different account from the subscription
_BILLING_VARIABLES = (
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
    "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
)


class WriterError(Exception):
    """Claude couldn't be run, or didn't return a draft."""


def write_notes(briefing_text: str, model: str) -> str:
    """
    Ask Claude for notes on a briefing.

    Args:
        briefing_text: Output of briefing.build_briefing()
        model: Model name or alias understood by Claude Code

    Returns:
        str: The notes

    Raises:
        WriterError: If there are no notes, with the reason
    """
    command = [
        "claude", "--print",
        "--system-prompt", GUIDE_PATH.read_text(encoding="utf-8"),
        "--model", model,
        "--tools", "",
        "--safe-mode",
        "--strict-mcp-config",
        "--setting-sources", "",
        "--no-session-persistence",
        "--output-format", "json",
    ]
    # CLAUDECODE marks a shell inside Claude Code, which a nested call must not inherit
    env = {k: v for k, v in os.environ.items() if k not in (*_BILLING_VARIABLES, "CLAUDECODE")}

    # An empty directory, so there are no project files to pick up
    with tempfile.TemporaryDirectory() as empty_dir:
        try:
            result = subprocess.run(
                command, input=briefing_text, cwd=empty_dir, env=env,
                capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT_SECONDS,
            )
        except FileNotFoundError:
            raise WriterError("The 'claude' command wasn't found. Install Claude Code and log in first.")
        except subprocess.TimeoutExpired:
            raise WriterError(f"Claude didn't reply within {TIMEOUT_SECONDS} seconds.")

    try:
        reply = json.loads(result.stdout)
        text = (reply.get("result") or "").strip()
        failed = reply.get("is_error") or result.returncode != 0
    except (json.JSONDecodeError, AttributeError):
        text = (result.stderr or result.stdout).strip()
        failed = True

    if failed or not text:
        raise WriterError(f"Claude couldn't write the notes: {text or f'exit code {result.returncode}'}")
    return text
