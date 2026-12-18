"""Build the system prompt from the original SecondLook prompt files plus the agent's fix-mode instructions."""
from __future__ import annotations

from .config import PROMPTS

TASK = (
    "Make the SecondLook gate pass for demo/target-app/server.js by fixing the security problems "
    "in the code. Start by running the pipeline."
)


def _strip_frontmatter(text: str) -> str:
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            return text[end + 4:].lstrip()
    return text


def system_prompt() -> str:
    parts = [
        (PROMPTS / "PROFILE.md").read_text(encoding="utf-8"),
        _strip_frontmatter((PROMPTS / "orchestrator.md").read_text(encoding="utf-8")),
        (PROMPTS / "fix-mode.md").read_text(encoding="utf-8"),
    ]
    return "\n\n---\n\n".join(p.strip() for p in parts)
