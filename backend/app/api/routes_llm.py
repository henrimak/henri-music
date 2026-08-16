from __future__ import annotations

import json
import time
from typing import Any, Iterator, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import folder_for, get_store
from app.config import settings
from app.llm.routing import ROLE_TO_DEFAULT_TAG, pick_profile, provider_for_profile
from app.llm.store import (
    AppConfigStore,
    append_llm_log,
    build_simple_context,
    estimate_cost,
    get_suggestion,
    load_suggestions,
    new_suggestion_id,
    render_template,
    upsert_suggestion,
)
from app.persistence.io import new_id, utc_now

router = APIRouter(prefix="/api")


def app_cfg() -> AppConfigStore:
    return AppConfigStore(settings.data_dir)


class ProfileIn(BaseModel):
    name: str
    provider: str
    model_id: str
    base_url: Optional[str] = None
    temperature: float = 0.7
    max_tokens: int = 4096
    context_budget: int = 32000
    timeout_s: int = 120
    role_tags: list[str] = Field(default_factory=list)
    fallback_profile_id: Optional[str] = None


class ProfilePatch(BaseModel):
    name: Optional[str] = None
    provider: Optional[str] = None
    model_id: Optional[str] = None
    base_url: Optional[str] = None
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None
    context_budget: Optional[int] = None
    timeout_s: Optional[int] = None
    role_tags: Optional[list[str]] = None
    fallback_profile_id: Optional[str] = None


class SuggestionCreate(BaseModel):
    document_id: str  # e.g. ch-xxx:prose
    action: str = "generate"  # generate | critique
    prompt_id: Optional[str] = None
    profile_id: Optional[str] = None
    context: Optional[str] = None  # editable override
    stream: bool = True


class RefineIn(BaseModel):
    critique: str
    profile_id: Optional[str] = None
    context: Optional[str] = None
    stream: bool = True


class MergeParagraphsIn(BaseModel):
    paragraphs: list[str]  # selected suggestion paragraphs to merge into current
    mode: str = "replace_all"  # replace_all | append


class AcceptIn(BaseModel):
    as_new_version: bool = True


class ContextPreviewIn(BaseModel):
    document_id: str
    action: str = "generate"
    extra: str = ""


# --- profiles ---


@router.get("/model-profiles")
def list_profiles():
    return app_cfg().list_profiles()


@router.post("/model-profiles")
def create_profile(body: ProfileIn):
    profile = {"id": new_id("profile"), **body.model_dump(), "last_health_ok": None, "last_health_ts": None}
    return app_cfg().upsert_profile(profile)


@router.patch("/model-profiles/{profile_id}")
def patch_profile(profile_id: str, body: ProfilePatch):
    cfg = app_cfg()
    try:
        profile = cfg.get_profile(profile_id)
    except KeyError as e:
        raise HTTPException(404, "profile not found") from e
    profile.update(body.model_dump(exclude_unset=True))
    return cfg.upsert_profile(profile)


@router.delete("/model-profiles/{profile_id}")
def delete_profile(profile_id: str):
    app_cfg().delete_profile(profile_id)
    return {"ok": True}


@router.post("/model-profiles/{profile_id}/health")
def check_health(profile_id: str):
    cfg = app_cfg()
    try:
        profile = cfg.get_profile(profile_id)
    except KeyError as e:
        raise HTTPException(404, "profile not found") from e
    try:
        provider = provider_for_profile(profile)
        ok = provider.health(timeout_s=min(30, float(profile.get("timeout_s") or 30)))
    except Exception:
        ok = False
    profile["last_health_ok"] = ok
    profile["last_health_ts"] = utc_now()
    cfg.upsert_profile(profile)
    return {"id": profile_id, "ok": ok, "ts": profile["last_health_ts"]}


@router.get("/model-profiles/{profile_id}/models")
def list_models(profile_id: str):
    cfg = app_cfg()
    try:
        profile = cfg.get_profile(profile_id)
    except KeyError as e:
        raise HTTPException(404, "profile not found") from e
    try:
        provider = provider_for_profile(profile)
        models = provider.list_models(timeout_s=min(30, float(profile.get("timeout_s") or 30)))
    except Exception as e:
        raise HTTPException(502, f"model list failed: {e}") from e
    return {"models": models}


@router.post("/projects/{project_id}/warmup")
def warmup(project_id: str, profile_id: Optional[str] = None):
    """Trigger a tiny completion / models call to load local models."""
    folder_for(project_id)  # ensure exists
    cfg = app_cfg()
    profiles = cfg.list_profiles()
    if profile_id:
        profile = cfg.get_profile(profile_id)
    else:
        profile = pick_profile(profiles, role_tag="ideation")
    provider = provider_for_profile(profile)
    t0 = time.perf_counter()
    try:
        ok = provider.health(timeout_s=float(profile.get("timeout_s") or 120))
        latency = int((time.perf_counter() - t0) * 1000)
        profile["last_health_ok"] = ok
        profile["last_health_ts"] = utc_now()
        cfg.upsert_profile(profile)
        return {"ok": ok, "profile_id": profile["id"], "latency_ms": latency}
    except Exception as e:
        profile["last_health_ok"] = False
        profile["last_health_ts"] = utc_now()
        cfg.upsert_profile(profile)
        raise HTTPException(502, str(e)) from e


# --- prompts ---


@router.get("/prompt-templates")
def list_prompts(project_id: Optional[str] = None):
    return app_cfg().list_prompts(project_id)


@router.post("/projects/{project_id}/compile-context")
def compile_context_preview(project_id: str, body: ContextPreviewIn):
    """Phase-2 simple context; Phase 3 replaces with full compiler."""
    store = get_store()
    folder = folder_for(project_id)
    projekt = store.load_projekt(folder)
    chapter = None
    owner_id, layer = _parse_document_id(body.document_id)
    if owner_id.startswith("ch-"):
        _, chapter = store.load_chapter(folder, owner_id)
    ctx = build_simple_context(projekt, chapter=chapter, extra=body.extra)
    return {
        "document_id": body.document_id,
        "layer": layer,
        "action": body.action,
        "context": ctx,
        "truncated": False,
        "note": "Phase-2-Stub; voller Compiler in Phase 3",
    }


# --- suggestions ---


@router.get("/projects/{project_id}/suggestions")
def list_project_suggestions(
    project_id: str,
    document_id: Optional[str] = None,
    status: Optional[str] = None,
):
    folder = folder_for(project_id)
    items = load_suggestions(folder)
    if document_id:
        items = [s for s in items if s.get("document_id") == document_id]
    if status:
        items = [s for s in items if s.get("status") == status]
    items.sort(key=lambda s: s.get("created") or "", reverse=True)
    return items


@router.get("/projects/{project_id}/suggestions/{suggestion_id}")
def get_project_suggestion(project_id: str, suggestion_id: str):
    try:
        return get_suggestion(folder_for(project_id), suggestion_id)
    except FileNotFoundError as e:
        raise HTTPException(404, "suggestion not found") from e


def _parse_document_id(document_id: str) -> tuple[str, str]:
    if ":" not in document_id:
        raise HTTPException(400, "document_id must be owner:layer")
    owner, layer = document_id.split(":", 1)
    return owner, layer


def _current_content(project_id: str, document_id: str) -> tuple[str, Optional[dict], Optional[dict]]:
    store = get_store()
    folder = folder_for(project_id)
    owner, layer = _parse_document_id(document_id)
    projekt = store.load_projekt(folder)
    chapter = None
    if owner.startswith("ch-"):
        _, chapter = store.load_chapter(folder, owner)
        if layer == "prose":
            content = store.read_prose(folder, chapter)
        elif layer in ("summary", "beats"):
            content = (chapter.get("documents") or {}).get(layer, {}).get("content") or ""
        elif layer == "review":
            from app.persistence.store import strip_frontmatter

            rel = (chapter.get("documents") or {}).get("review", {}).get("file")
            content = ""
            if rel and (folder / "kapitel" / rel).exists():
                content = strip_frontmatter((folder / "kapitel" / rel).read_text(encoding="utf-8"))
        else:
            raise HTTPException(400, f"unsupported layer {layer}")
        return content, projekt, chapter
    raise HTTPException(400, "only chapter documents supported in Phase 2")


def _run_generation(
    *,
    project_id: str,
    document_id: str,
    action: str,
    prompt_id: Optional[str],
    profile_id: Optional[str],
    context_override: Optional[str],
    extra_vars: Optional[dict[str, str]] = None,
) -> tuple[dict[str, Any], Iterator]:
    store = get_store()
    folder = folder_for(project_id)
    cfg = app_cfg()
    current, projekt, chapter = _current_content(project_id, document_id)
    owner, layer = _parse_document_id(document_id)

    if prompt_id:
        prompts = {p["id"]: p for p in cfg.list_prompts(project_id)}
        if prompt_id not in prompts:
            raise HTTPException(404, "prompt not found")
        prompt = prompts[prompt_id]
    else:
        try:
            prompt = cfg.find_prompt(layer=layer, action=action, project_id=project_id)
        except KeyError as e:
            raise HTTPException(404, str(e)) from e

    role_tag = prompt.get("role_tag") or ROLE_TO_DEFAULT_TAG.get(
        "critique" if action == "critique" else layer, "prose"
    )
    try:
        profile = pick_profile(cfg.list_profiles(), role_tag=role_tag, profile_id=profile_id)
    except Exception as e:
        raise HTTPException(400, str(e)) from e

    if profile.get("last_health_ok") is False and not profile_id:
        # already handled by pick_profile fallbacks; if still false, block
        pass
    if profile.get("last_health_ok") is False:
        raise HTTPException(503, f"Profil {profile['id']} nicht erreichbar")

    context = context_override or build_simple_context(projekt, chapter=chapter)
    variables = {
        "context": context,
        "current": current or "(leer)",
        "suggestion": "",
        "critique": "",
        **(extra_vars or {}),
    }
    system = render_template(prompt.get("system_md") or "", variables)
    user = render_template(prompt.get("user_md") or "", variables)

    suggestion = {
        "id": new_suggestion_id(),
        "document_id": document_id,
        "content_md": "",
        "model": profile.get("model_id"),
        "profile_id": profile["id"],
        "prompt_id": prompt["id"],
        "action": action,
        "context_used": context,
        "tokens_in": 0,
        "tokens_out": 0,
        "cost": 0.0,
        "latency_ms": 0,
        "status": "open",
        "created": utc_now(),
        "error": None,
    }
    upsert_suggestion(folder, suggestion)

    provider = provider_for_profile(profile)

    def iterate():
        t0 = time.perf_counter()
        acc: list[str] = []
        tokens_in = 0
        tokens_out = 0
        err = None
        try:
            for chunk in provider.complete(
                system,
                [{"role": "user", "content": user}],
                model=profile["model_id"],
                temperature=float(profile.get("temperature") or 0.7),
                max_tokens=int(profile.get("max_tokens") or 4096),
                timeout_s=float(profile.get("timeout_s") or 120),
                stream=True,
            ):
                if chunk.error:
                    err = chunk.error
                    yield {"event": "error", "error": err}
                    break
                if not chunk.done:
                    acc.append(chunk.text)
                    yield {"event": "delta", "text": chunk.text}
                else:
                    if chunk.text and not acc:
                        acc.append(chunk.text)
                    tokens_in = chunk.tokens_in
                    tokens_out = chunk.tokens_out or max(1, len("".join(acc)) // 4)
                    if not tokens_in:
                        tokens_in = max(1, (len(system) + len(user)) // 4)
        except Exception as e:
            err = str(e)
            yield {"event": "error", "error": err}

        text = "".join(acc)
        latency = int((time.perf_counter() - t0) * 1000)
        cost = estimate_cost(profile.get("provider") or "", tokens_in, tokens_out)
        suggestion["content_md"] = text
        suggestion["tokens_in"] = tokens_in
        suggestion["tokens_out"] = tokens_out
        suggestion["cost"] = cost
        suggestion["latency_ms"] = latency
        suggestion["error"] = err
        if err:
            suggestion["status"] = "rejected"
        upsert_suggestion(folder, suggestion)
        log_entry = {
            "id": new_id("run"),
            "ts": utc_now(),
            "provider": profile.get("provider"),
            "model": profile.get("model_id"),
            "purpose": f"{action}:{document_id}",
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "cost": cost,
            "ok": err is None,
            "error": err,
            "suggestion_id": suggestion["id"],
            "latency_ms": latency,
        }
        append_llm_log(folder, log_entry)
        yield {
            "event": "done",
            "suggestion": suggestion,
        }

    return suggestion, iterate()


@router.post("/projects/{project_id}/suggestions")
def create_suggestion(project_id: str, body: SuggestionCreate):
    suggestion, iterator = _run_generation(
        project_id=project_id,
        document_id=body.document_id,
        action=body.action,
        prompt_id=body.prompt_id,
        profile_id=body.profile_id,
        context_override=body.context,
    )
    if not body.stream:
        final = None
        for ev in iterator:
            if ev.get("event") == "done":
                final = ev["suggestion"]
            elif ev.get("event") == "error":
                raise HTTPException(502, ev.get("error") or "generation failed")
        return final or suggestion

    def sse() -> Iterator[str]:
        yield f"event: start\ndata: {json.dumps({'suggestion_id': suggestion['id']}, ensure_ascii=False)}\n\n"
        for ev in iterator:
            yield f"event: {ev['event']}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"

    return StreamingResponse(sse(), media_type="text/event-stream")


@router.post("/projects/{project_id}/suggestions/{suggestion_id}/accept")
def accept_suggestion(project_id: str, suggestion_id: str, body: AcceptIn = AcceptIn()):
    store = get_store()
    folder = folder_for(project_id)
    try:
        sug = get_suggestion(folder, suggestion_id)
    except FileNotFoundError as e:
        raise HTTPException(404, "suggestion not found") from e
    owner, layer = _parse_document_id(sug["document_id"])
    _, chapter = store.load_chapter(folder, owner)
    author = f"model:{sug.get('model') or 'unknown'}"
    store.write_layer_content(
        folder,
        chapter,
        layer,
        sug.get("content_md") or "",
        author=author,
        bump_version=body.as_new_version,
    )
    sug["status"] = "accepted"
    upsert_suggestion(folder, sug)
    return sug


@router.post("/projects/{project_id}/suggestions/{suggestion_id}/reject")
def reject_suggestion(project_id: str, suggestion_id: str):
    folder = folder_for(project_id)
    try:
        sug = get_suggestion(folder, suggestion_id)
    except FileNotFoundError as e:
        raise HTTPException(404, "suggestion not found") from e
    sug["status"] = "rejected"
    upsert_suggestion(folder, sug)
    return sug


@router.post("/projects/{project_id}/suggestions/{suggestion_id}/merge-paragraphs")
def merge_paragraphs(project_id: str, suggestion_id: str, body: MergeParagraphsIn):
    store = get_store()
    folder = folder_for(project_id)
    try:
        sug = get_suggestion(folder, suggestion_id)
    except FileNotFoundError as e:
        raise HTTPException(404, "suggestion not found") from e
    owner, layer = _parse_document_id(sug["document_id"])
    current, _, chapter = _current_content(project_id, sug["document_id"])
    selected = "\n\n".join(p.strip() for p in body.paragraphs if p.strip())
    if body.mode == "append":
        merged = (current.rstrip() + "\n\n" + selected).strip()
    else:
        # replace whole document with selected paragraphs (partial take)
        merged = selected
    author = f"model:{sug.get('model') or 'unknown'}"
    store.write_layer_content(folder, chapter, layer, merged, author=author, bump_version=True)
    sug["status"] = "merged"
    upsert_suggestion(folder, sug)
    return {"suggestion": sug, "content": merged}


@router.post("/projects/{project_id}/suggestions/{suggestion_id}/refine")
def refine_suggestion(project_id: str, suggestion_id: str, body: RefineIn):
    folder = folder_for(project_id)
    try:
        sug = get_suggestion(folder, suggestion_id)
    except FileNotFoundError as e:
        raise HTTPException(404, "suggestion not found") from e
    new_sug, iterator = _run_generation(
        project_id=project_id,
        document_id=sug["document_id"],
        action="refine",
        prompt_id=None,
        profile_id=body.profile_id or sug.get("profile_id"),
        context_override=body.context or sug.get("context_used"),
        extra_vars={"suggestion": sug.get("content_md") or "", "critique": body.critique},
    )
    # mark parent refined
    sug["status"] = "merged"
    sug["refined_into"] = new_sug["id"]
    upsert_suggestion(folder, sug)

    if not body.stream:
        final = None
        for ev in iterator:
            if ev.get("event") == "done":
                final = ev["suggestion"]
        return final or new_sug

    def sse() -> Iterator[str]:
        yield f"event: start\ndata: {json.dumps({'suggestion_id': new_sug['id'], 'from': suggestion_id}, ensure_ascii=False)}\n\n"
        for ev in iterator:
            yield f"event: {ev['event']}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"

    return StreamingResponse(sse(), media_type="text/event-stream")


@router.get("/projects/{project_id}/run-log")
def run_log(project_id: str, limit: int = Query(50, ge=1, le=500)):
    folder = folder_for(project_id)
    path = folder / "logs" / "llm.jsonl"
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    rows = []
    for line in lines[-limit:]:
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    rows.reverse()
    return rows
