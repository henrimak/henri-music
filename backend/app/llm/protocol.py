from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator, Optional, Protocol


@dataclass
class Chunk:
    text: str
    done: bool = False
    tokens_in: int = 0
    tokens_out: int = 0
    error: Optional[str] = None


@dataclass
class CompleteResult:
    text: str
    tokens_in: int = 0
    tokens_out: int = 0
    raw: Optional[dict] = None


class LLMProvider(Protocol):
    def complete(
        self,
        system: str,
        messages: list[dict],
        *,
        model: str,
        temperature: float,
        max_tokens: int,
        timeout_s: float,
        stream: bool = False,
    ) -> Iterator[Chunk]:
        """Yield text chunks; final chunk has done=True and token counts when known."""
        ...

    def list_models(self, *, timeout_s: float = 10.0) -> list[str]:
        ...

    def health(self, *, timeout_s: float = 10.0) -> bool:
        ...
