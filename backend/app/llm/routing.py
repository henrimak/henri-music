from __future__ import annotations

import os
from typing import Any, Optional

from app.llm.anthropic import AnthropicProvider
from app.llm.openai_compat import OpenAICompatProvider


def provider_for_profile(profile: dict[str, Any]):
    provider = (profile.get("provider") or "").lower()
    base_url = profile.get("base_url")
    if provider == "anthropic":
        key = os.getenv("ANTHROPIC_API_KEY", "")
        return AnthropicProvider(api_key=key, base_url=base_url or "https://api.anthropic.com")
    if provider == "openai":
        key = os.getenv("OPENAI_API_KEY", "")
        return OpenAICompatProvider(
            base_url=base_url or "https://api.openai.com/v1",
            api_key=key,
            provider_name="openai",
        )
    if provider in ("lmstudio", "lm_studio", "local"):
        return OpenAICompatProvider(
            base_url=base_url or os.getenv("LM_STUDIO_BASE_URL", "http://127.0.0.1:1234/v1"),
            api_key="",
            provider_name="lmstudio",
        )
    raise ValueError(f"Unknown provider: {provider}")


ROLE_TO_DEFAULT_TAG = {
    "summary": "structure",
    "beats": "structure",
    "prose": "prose",
    "review": "editor",
    "arc_body": "structure",
    "project_core": "ideation",
    "critique": "audit",
}


def pick_profile(
    profiles: list[dict[str, Any]],
    *,
    role_tag: str,
    profile_id: Optional[str] = None,
) -> dict[str, Any]:
    if profile_id:
        for p in profiles:
            if p["id"] == profile_id:
                if p.get("last_health_ok") is False:
                    # try fallback
                    fb = p.get("fallback_profile_id")
                    if fb:
                        for q in profiles:
                            if q["id"] == fb and q.get("last_health_ok") is not False:
                                return q
                    raise RuntimeError(f"Profile {profile_id} unhealthy and no usable fallback")
                return p
        raise KeyError(profile_id)
    # route by role tag
    candidates = [p for p in profiles if role_tag in (p.get("role_tags") or [])]
    for p in candidates:
        if p.get("last_health_ok") is not False:
            return p
    # any healthy
    for p in profiles:
        if p.get("last_health_ok") is not False:
            return p
    if profiles:
        return profiles[0]
    raise RuntimeError("No model profiles configured")
