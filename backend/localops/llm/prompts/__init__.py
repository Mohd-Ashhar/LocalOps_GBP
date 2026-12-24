"""Versioned prompt files. The version includes a content hash, so an edit can never go unnoticed."""

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

FOLDER = Path(__file__).parent


@dataclass(frozen=True)
class Prompt:
    name: str
    text: str

    @property
    def version(self) -> str:
        return f"{self.name}+{hashlib.sha256(self.text.encode()).hexdigest()[:8]}"


@lru_cache
def load_prompt(name: str) -> Prompt:
    return Prompt(name, (FOLDER / f"{name}.md").read_text(encoding="utf-8").strip())


def data_block(tag: str, value: object) -> str:
    """Wraps untrusted content as JSON inside a tag. '<' is escaped, so text cannot close the tag early."""
    encoded = json.dumps(value, ensure_ascii=False, indent=1).replace("<", "\\u003c")
    return f"<{tag}>\n{encoded}\n</{tag}>"
