"""The agents' prompts, read from the submitted files, so the prompt we hand in is the one that runs."""
import re
from pathlib import Path


def load_prompt(path: Path) -> str:
    """Return the system prompt from the ```text block in a Markdown file."""
    block = re.search(r"```text\n(.+?)\n```", path.read_text(encoding="utf-8"), re.DOTALL)
    if not block:
        raise SystemExit(f"No ```text block with the prompt in {path.name}")
    return block[1]
