from __future__ import annotations

from typing import Iterator

from app.llm.protocol import Chunk
from app.llm.openai_compat import OpenAICompatProvider
from app.llm.anthropic import AnthropicProvider
from app.llm.routing import pick_profile
from app.llm.store import render_template, estimate_cost, build_simple_context


class MockProvider:
    def __init__(self, text: str = "Mock-Vorschlag Absatz eins.\n\nAbsatz zwei."):
        self.text = text
        self.calls = []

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
        self.calls.append(
            {
                "system": system,
                "messages": messages,
                "model": model,
                "stream": stream,
            }
        )
        if stream:
            for word in self.text.split(" "):
                yield Chunk(text=word + " ", done=False)
            yield Chunk(text=self.text, done=True, tokens_in=10, tokens_out=5)
        else:
            yield Chunk(text=self.text, done=True, tokens_in=10, tokens_out=5)

    def list_models(self, *, timeout_s: float = 10.0) -> list[str]:
        return ["mock-model"]

    def health(self, *, timeout_s: float = 10.0) -> bool:
        return True


def test_openai_compat_nonstream(httpx_mock=None):
    # use respx-like manual monkeypatch via httpx MockTransport
    import httpx

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "Hallo Welt"}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2},
            },
        )

    transport = httpx.MockTransport(handler)
    provider = OpenAICompatProvider("https://example.test/v1", api_key="sk-test")

    # patch Client to use transport
    original = httpx.Client

    def client_factory(*args, **kwargs):
        kwargs["transport"] = transport
        return original(*args, **kwargs)

    import app.llm.openai_compat as mod

    old = mod.httpx.Client
    mod.httpx.Client = client_factory  # type: ignore
    try:
        chunks = list(
            provider.complete(
                "sys",
                [{"role": "user", "content": "hi"}],
                model="gpt-test",
                temperature=0.1,
                max_tokens=100,
                timeout_s=5,
                stream=False,
            )
        )
    finally:
        mod.httpx.Client = old

    assert len(chunks) == 1
    assert chunks[0].text == "Hallo Welt"
    assert chunks[0].tokens_in == 3
    assert chunks[0].done


def test_anthropic_nonstream():
    import httpx
    import app.llm.anthropic as mod

    def handler(request: httpx.Request) -> httpx.Response:
        assert "/v1/messages" in str(request.url)
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": "Claude sagt hallo"}],
                "usage": {"input_tokens": 4, "output_tokens": 6},
            },
        )

    transport = httpx.MockTransport(handler)
    original = httpx.Client

    def client_factory(*args, **kwargs):
        kwargs["transport"] = transport
        return original(*args, **kwargs)

    old = mod.httpx.Client
    mod.httpx.Client = client_factory  # type: ignore
    try:
        provider = AnthropicProvider(api_key="ak-test")
        chunks = list(
            provider.complete(
                "sys",
                [{"role": "user", "content": "hi"}],
                model="claude-test",
                temperature=0,
                max_tokens=50,
                timeout_s=5,
                stream=False,
            )
        )
    finally:
        mod.httpx.Client = old

    assert chunks[0].text == "Claude sagt hallo"
    assert chunks[0].tokens_out == 6


def test_pick_profile_routing():
    profiles = [
        {
            "id": "a",
            "role_tags": ["ideation"],
            "last_health_ok": True,
        },
        {
            "id": "b",
            "role_tags": ["prose"],
            "last_health_ok": False,
            "fallback_profile_id": "a",
        },
        {
            "id": "c",
            "role_tags": ["prose"],
            "last_health_ok": True,
        },
    ]
    assert pick_profile(profiles, role_tag="prose")["id"] == "c"
    assert pick_profile(profiles, role_tag="prose", profile_id="b")["id"] == "a"


def test_render_and_context():
    assert render_template("A {{x}} B", {"x": "1"}) == "A 1 B"
    assert estimate_cost("lmstudio", 1000, 1000) == 0.0
    ctx = build_simple_context(
        {
            "title": "T",
            "premise": "P",
            "genre": "G",
            "logline": "L",
            "style_sample": "S",
            "settings": [{"key": "spannung", "value_int": 9}],
            "setting_rubrics": [
                {
                    "key": "spannung",
                    "bands": [{"min": 8, "max": 10, "directive": "Umschlag"}],
                }
            ],
        }
    )
    assert "Umschlag" in ctx
    assert "T" in ctx


def test_suggestion_flow_with_mock(tmp_path, monkeypatch):
    from app.config import settings
    from app.api.deps import get_store
    from app.main import app
    from fastapi.testclient import TestClient
    from app.llm import routing

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    get_store.cache_clear()

    mock = MockProvider("Absatz A.\n\nAbsatz B.")

    def fake_provider_for_profile(profile):
        return mock

    monkeypatch.setattr(routing, "provider_for_profile", fake_provider_for_profile)
    import app.api.routes_llm as routes_llm

    monkeypatch.setattr(routes_llm, "provider_for_profile", fake_provider_for_profile)

    client = TestClient(app)
    p = client.post("/api/projects", json={"title": "LLM Test"}).json()
    pid = p["id"]
    ch = client.post(f"/api/projects/{pid}/chapters", json={"title": "Eins"}).json()
    doc_id = f"{ch['id']}:summary"

    # non-stream generation
    sug = client.post(
        f"/api/projects/{pid}/suggestions",
        json={"document_id": doc_id, "action": "generate", "stream": False},
    ).json()
    assert sug["status"] == "open"
    assert "Absatz" in sug["content_md"]
    assert mock.calls

    accepted = client.post(f"/api/projects/{pid}/suggestions/{sug['id']}/accept").json()
    assert accepted["status"] == "accepted"
    doc = client.get(f"/api/projects/{pid}/chapters/{ch['id']}/documents/summary").json()
    assert "Absatz" in doc["content"]

    # critique
    sug2 = client.post(
        f"/api/projects/{pid}/suggestions",
        json={"document_id": doc_id, "action": "critique", "stream": False},
    ).json()
    assert sug2["action"] == "critique"

    # reject
    client.post(f"/api/projects/{pid}/suggestions/{sug2['id']}/reject")
    listed = client.get(f"/api/projects/{pid}/suggestions", params={"status": "rejected"}).json()
    assert any(s["id"] == sug2["id"] for s in listed)

    # merge paragraphs
    sug3 = client.post(
        f"/api/projects/{pid}/suggestions",
        json={"document_id": doc_id, "action": "generate", "stream": False},
    ).json()
    merged = client.post(
        f"/api/projects/{pid}/suggestions/{sug3['id']}/merge-paragraphs",
        json={"paragraphs": ["Nur dieser."], "mode": "replace_all"},
    ).json()
    assert merged["suggestion"]["status"] == "merged"
    doc = client.get(f"/api/projects/{pid}/chapters/{ch['id']}/documents/summary").json()
    assert doc["content"] == "Nur dieser."

    logs = client.get(f"/api/projects/{pid}/run-log").json()
    assert len(logs) >= 1

    profiles = client.get("/api/model-profiles").json()
    assert len(profiles) >= 1

    get_store.cache_clear()
