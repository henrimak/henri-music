from __future__ import annotations

from typing import Iterator, Optional

import httpx

from app.llm.protocol import Chunk


class OpenAICompatProvider:
    """OpenAI Chat Completions + LM Studio (same schema)."""

    def __init__(self, base_url: str, api_key: Optional[str] = None, provider_name: str = "openai"):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key or ""
        self.provider_name = provider_name

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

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
        payload_messages = []
        if system:
            payload_messages.append({"role": "system", "content": system})
        payload_messages.extend(messages)
        body = {
            "model": model,
            "messages": payload_messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": stream,
        }
        url = f"{self.base_url}/chat/completions"
        if not stream:
            with httpx.Client(timeout=timeout_s) as client:
                resp = client.post(url, headers=self._headers(), json=body)
                if resp.status_code >= 400:
                    yield Chunk(text="", done=True, error=f"{resp.status_code}: {resp.text[:500]}")
                    return
                data = resp.json()
                text = data["choices"][0]["message"]["content"] or ""
                usage = data.get("usage") or {}
                yield Chunk(
                    text=text,
                    done=True,
                    tokens_in=int(usage.get("prompt_tokens") or 0),
                    tokens_out=int(usage.get("completion_tokens") or 0),
                )
            return

        with httpx.Client(timeout=timeout_s) as client:
            with client.stream("POST", url, headers=self._headers(), json=body) as resp:
                if resp.status_code >= 400:
                    err = resp.read().decode("utf-8", errors="replace")[:500]
                    yield Chunk(text="", done=True, error=f"{resp.status_code}: {err}")
                    return
                full = []
                for line in resp.iter_lines():
                    if not line:
                        continue
                    if line.startswith("data: "):
                        payload = line[6:].strip()
                        if payload == "[DONE]":
                            break
                        import json

                        try:
                            data = json.loads(payload)
                        except json.JSONDecodeError:
                            continue
                        delta = (data.get("choices") or [{}])[0].get("delta") or {}
                        piece = delta.get("content") or ""
                        if piece:
                            full.append(piece)
                            yield Chunk(text=piece, done=False)
                yield Chunk(text="".join(full), done=True)

    def list_models(self, *, timeout_s: float = 10.0) -> list[str]:
        url = f"{self.base_url}/models"
        with httpx.Client(timeout=timeout_s) as client:
            resp = client.get(url, headers=self._headers())
            resp.raise_for_status()
            data = resp.json()
            return [m["id"] for m in data.get("data", [])]

    def health(self, *, timeout_s: float = 10.0) -> bool:
        try:
            self.list_models(timeout_s=timeout_s)
            return True
        except Exception:
            return False
