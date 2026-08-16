from __future__ import annotations

from typing import Iterator, Optional

import httpx

from app.llm.protocol import Chunk


class AnthropicProvider:
    def __init__(self, api_key: str, base_url: str = "https://api.anthropic.com"):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")

    def _headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
        }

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
        # Anthropic expects user/assistant only in messages; system separate
        clean = []
        for m in messages:
            role = m.get("role")
            if role in ("user", "assistant"):
                clean.append({"role": role, "content": m.get("content", "")})
        body = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": clean or [{"role": "user", "content": "…"}],
            "stream": stream,
        }
        if system:
            body["system"] = system
        url = f"{self.base_url}/v1/messages"
        if not stream:
            with httpx.Client(timeout=timeout_s) as client:
                resp = client.post(url, headers=self._headers(), json=body)
                if resp.status_code >= 400:
                    yield Chunk(text="", done=True, error=f"{resp.status_code}: {resp.text[:500]}")
                    return
                data = resp.json()
                parts = data.get("content") or []
                text = "".join(p.get("text", "") for p in parts if p.get("type") == "text")
                usage = data.get("usage") or {}
                yield Chunk(
                    text=text,
                    done=True,
                    tokens_in=int(usage.get("input_tokens") or 0),
                    tokens_out=int(usage.get("output_tokens") or 0),
                )
            return

        with httpx.Client(timeout=timeout_s) as client:
            with client.stream("POST", url, headers=self._headers(), json=body) as resp:
                if resp.status_code >= 400:
                    err = resp.read().decode("utf-8", errors="replace")[:500]
                    yield Chunk(text="", done=True, error=f"{resp.status_code}: {err}")
                    return
                import json

                full: list[str] = []
                tokens_in = 0
                tokens_out = 0
                for line in resp.iter_lines():
                    if not line or not line.startswith("data: "):
                        continue
                    payload = line[6:].strip()
                    if payload == "[DONE]":
                        break
                    try:
                        data = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    typ = data.get("type")
                    if typ == "content_block_delta":
                        delta = data.get("delta") or {}
                        piece = delta.get("text") or ""
                        if piece:
                            full.append(piece)
                            yield Chunk(text=piece, done=False)
                    elif typ == "message_delta":
                        usage = data.get("usage") or {}
                        tokens_out = int(usage.get("output_tokens") or tokens_out)
                    elif typ == "message_start":
                        msg = data.get("message") or {}
                        usage = msg.get("usage") or {}
                        tokens_in = int(usage.get("input_tokens") or 0)
                yield Chunk(
                    text="".join(full),
                    done=True,
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                )

    def list_models(self, *, timeout_s: float = 10.0) -> list[str]:
        # Anthropic has no simple public models list equivalent; return common defaults
        return [
            "claude-sonnet-4-20250514",
            "claude-opus-4-20250514",
            "claude-3-5-haiku-20241022",
        ]

    def health(self, *, timeout_s: float = 10.0) -> bool:
        return bool(self.api_key)
