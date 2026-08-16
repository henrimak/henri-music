from __future__ import annotations

from typing import Optional

from sqlmodel import Field, SQLModel


class ProjectRow(SQLModel, table=True):
    __tablename__ = "project"
    id: str = Field(primary_key=True)
    title: str
    premise: str = ""
    genre: str = ""
    audience: str = ""
    logline: str = ""
    themes_json: str = "[]"
    style_sample: str = ""
    target_wordcount: int = 0
    pov_default: Optional[str] = None
    tense: str = "past"
    folder_path: str
    created: str
    updated: str


class SettingRow(SQLModel, table=True):
    __tablename__ = "setting"
    project_id: str = Field(primary_key=True)
    key: str = Field(primary_key=True)
    value_int: Optional[int] = None
    value_text: Optional[str] = None


class SettingRubricRow(SQLModel, table=True):
    __tablename__ = "setting_rubric"
    project_id: str = Field(primary_key=True)
    key: str = Field(primary_key=True)
    bands_json: str = "[]"


class StrandRow(SQLModel, table=True):
    __tablename__ = "strand"
    id: str = Field(primary_key=True)
    project_id: str = Field(index=True)
    name: str
    color: str = "#4a6fa5"
    pov_character_id: Optional[str] = None
    description: str = ""
    sort: int = 0


class CharacterRow(SQLModel, table=True):
    __tablename__ = "character"
    id: str = Field(primary_key=True)
    project_id: str = Field(index=True)
    name: str
    role: str = ""
    age: Optional[str] = None
    voice: str = ""
    goal: str = ""
    secret: str = ""
    arc: str = ""
    notes: str = ""


class PlaceRow(SQLModel, table=True):
    __tablename__ = "place"
    id: str = Field(primary_key=True)
    project_id: str = Field(index=True)
    name: str
    description: str = ""


class CanonFactRow(SQLModel, table=True):
    __tablename__ = "canon_fact"
    id: str = Field(primary_key=True)
    project_id: str = Field(index=True)
    key: str
    value: str
    unit: Optional[str] = None
    scope: Optional[str] = None
    locked: bool = False
    source_chapter_id: Optional[str] = None


class ArcRow(SQLModel, table=True):
    __tablename__ = "arc"
    id: str = Field(primary_key=True)
    project_id: str = Field(index=True)
    strand_id: Optional[str] = None
    level: int = 2
    title: str
    body: str = ""
    sort: int = 0
    status: str = "draft"


class ChapterRow(SQLModel, table=True):
    __tablename__ = "chapter"
    id: str = Field(primary_key=True)
    project_id: str = Field(index=True)
    strand_id: Optional[str] = None
    arc_id: Optional[str] = None
    number: int
    title: str = ""
    pov_character_id: Optional[str] = None
    time_label: str = ""
    time_sort: Optional[str] = None
    place_id: Optional[str] = None
    function: str = ""
    status: str = "empty"
    sort: int = 0


class DocumentRow(SQLModel, table=True):
    __tablename__ = "document"
    id: str = Field(primary_key=True)
    project_id: str = Field(index=True)
    chapter_id: Optional[str] = Field(default=None, index=True)
    arc_id: Optional[str] = None
    owner_kind: str  # project|arc|chapter
    layer: str
    content_md: str = ""
    file_relpath: Optional[str] = None
    sha256: Optional[str] = None
    words: int = 0
    version: int = 0
    model_used: Optional[str] = None
    dirty: bool = False
    updated: Optional[str] = None


class DocumentVersionRow(SQLModel, table=True):
    __tablename__ = "document_version"
    id: str = Field(primary_key=True)
    document_id: str = Field(index=True)
    version: int
    content_md: str
    author: str
    created: str


class SuggestionRow(SQLModel, table=True):
    __tablename__ = "suggestion"
    id: str = Field(primary_key=True)
    document_id: str
    content_md: str = ""
    model: Optional[str] = None
    prompt_id: Optional[str] = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost: float = 0.0
    latency_ms: int = 0
    status: str = "open"
    created: str = ""


class QuestionRow(SQLModel, table=True):
    __tablename__ = "question"
    id: str = Field(primary_key=True)
    project_id: str = Field(index=True)
    label: str
    type: str = "Raetsel"
    strand_id: Optional[str] = None
    importance: int = 1
    status: str = "offen"
    opened_chapter_id: Optional[str] = None
    closed_chapter_id: Optional[str] = None
    planned_close_arc_id: Optional[str] = None
    notes: str = ""


class QuestionEventRow(SQLModel, table=True):
    __tablename__ = "question_event"
    id: str = Field(primary_key=True)
    question_id: str = Field(index=True)
    chapter_id: str = Field(index=True)
    kind: str
    note: str = ""
    sort: int = 0


class CliffhangerRow(SQLModel, table=True):
    __tablename__ = "cliffhanger"
    chapter_id: str = Field(primary_key=True)
    text: str = ""
    type: str = ""
    strength: int = 0


class CharacterBeatRow(SQLModel, table=True):
    __tablename__ = "character_beat"
    id: str = Field(primary_key=True)
    chapter_id: str = Field(index=True)
    character_id: str = Field(index=True)
    arc_position: str = ""
    change: str = ""
    emotional_state: str = ""
    decision: str = ""
    cost: str = ""
    notes: str = ""


class KnowledgeEventRow(SQLModel, table=True):
    __tablename__ = "knowledge_event"
    id: str = Field(primary_key=True)
    chapter_id: str = Field(index=True)
    character_id: str = Field(index=True)
    fact: str
    source: str = ""
    certainty: str = "weiss"


class RelationshipBeatRow(SQLModel, table=True):
    __tablename__ = "relationship_beat"
    id: str = Field(primary_key=True)
    chapter_id: str = Field(index=True)
    character_a_id: str
    character_b_id: str
    change: str = ""
    new_state: str = ""


class PromptTemplateRow(SQLModel, table=True):
    __tablename__ = "prompt_template"
    id: str = Field(primary_key=True)
    project_id: Optional[str] = None
    layer: str = ""
    action: str = ""
    system_md: str = ""
    user_md: str = ""
    version: int = 1


class ModelProfileRow(SQLModel, table=True):
    __tablename__ = "model_profile"
    id: str = Field(primary_key=True)
    name: str
    provider: str
    model_id: str
    base_url: Optional[str] = None
    temperature: float = 0.7
    max_tokens: int = 4096
    context_budget: int = 32000
    timeout_s: int = 120
    role_tags_json: str = "[]"
    fallback_profile_id: Optional[str] = None
    last_health_ok: Optional[bool] = None
    last_health_ts: Optional[str] = None


class RunLogRow(SQLModel, table=True):
    __tablename__ = "run_log"
    id: str = Field(primary_key=True)
    ts: str
    provider: str = ""
    model: str = ""
    purpose: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    cost: float = 0.0
    ok: bool = True
    error: Optional[str] = None
