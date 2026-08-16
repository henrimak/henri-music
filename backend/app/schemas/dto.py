from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    title: str
    slug: Optional[str] = None


class ProjectPatch(BaseModel):
    title: Optional[str] = None
    premise: Optional[str] = None
    genre: Optional[str] = None
    audience: Optional[str] = None
    logline: Optional[str] = None
    themes: Optional[list[str]] = None
    style_sample: Optional[str] = None
    target_wordcount: Optional[int] = None
    pov_default: Optional[str] = None
    tense: Optional[str] = None


class SettingItem(BaseModel):
    key: str
    value_int: Optional[int] = None
    value_text: Optional[str] = None


class RubricBand(BaseModel):
    min: int
    max: int
    directive: str


class RubricItem(BaseModel):
    key: str
    bands: list[RubricBand]


class StrandIn(BaseModel):
    name: str
    color: str = "#4a6fa5"
    pov_character_id: Optional[str] = None
    description: str = ""
    sort: int = 0


class StrandPatch(BaseModel):
    name: Optional[str] = None
    color: Optional[str] = None
    pov_character_id: Optional[str] = None
    description: Optional[str] = None
    sort: Optional[int] = None


class CharacterIn(BaseModel):
    name: str
    role: str = ""
    age: Optional[str] = None
    voice: str = ""
    goal: str = ""
    secret: str = ""
    arc: str = ""
    notes: str = ""


class CharacterPatch(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    age: Optional[str] = None
    voice: Optional[str] = None
    goal: Optional[str] = None
    secret: Optional[str] = None
    arc: Optional[str] = None
    notes: Optional[str] = None


class PlaceIn(BaseModel):
    name: str
    description: str = ""


class PlacePatch(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None


class CanonFactIn(BaseModel):
    key: str
    value: str
    unit: Optional[str] = None
    scope: Optional[str] = None
    locked: bool = False
    source_chapter_id: Optional[str] = None


class CanonFactPatch(BaseModel):
    key: Optional[str] = None
    value: Optional[str] = None
    unit: Optional[str] = None
    scope: Optional[str] = None
    locked: Optional[bool] = None
    source_chapter_id: Optional[str] = None


class ArcIn(BaseModel):
    title: str
    strand_id: Optional[str] = None
    body: str = ""
    sort: int = 0
    status: str = "draft"


class ArcPatch(BaseModel):
    title: Optional[str] = None
    strand_id: Optional[str] = None
    body: Optional[str] = None
    sort: Optional[int] = None
    status: Optional[str] = None


class DocumentPut(BaseModel):
    content: str
    bump_version: bool = True
    author: str = "human"
    clear_dirty: bool = False


class ChapterIn(BaseModel):
    title: str = ""
    number: Optional[int] = None
    strand_id: Optional[str] = None
    arc_id: Optional[str] = None
    pov_character_id: Optional[str] = None
    time_label: str = ""
    time_sort: Optional[str] = None
    place_id: Optional[str] = None
    function: str = ""


class ChapterBulkIn(BaseModel):
    count: int = Field(ge=1, le=500)
    title_prefix: str = "Kapitel"


class ChapterPatch(BaseModel):
    title: Optional[str] = None
    number: Optional[int] = None
    strand_id: Optional[str] = None
    arc_id: Optional[str] = None
    pov_character_id: Optional[str] = None
    time_label: Optional[str] = None
    time_sort: Optional[str] = None
    place_id: Optional[str] = None
    function: Optional[str] = None


class ReorderIn(BaseModel):
    ids: list[str]


class CliffhangerIn(BaseModel):
    text: str = ""
    type: str = ""
    strength: int = Field(default=0, ge=0, le=3)


class QuestionIn(BaseModel):
    label: str
    type: str = "Raetsel"
    strand_id: Optional[str] = None
    importance: int = 1
    notes: str = ""
    planned_close_arc_id: Optional[str] = None


class QuestionPatch(BaseModel):
    label: Optional[str] = None
    type: Optional[str] = None
    strand_id: Optional[str] = None
    importance: Optional[int] = None
    notes: Optional[str] = None
    planned_close_arc_id: Optional[str] = None


class QuestionEventIn(BaseModel):
    chapter_id: str
    kind: str
    note: str = ""
    sort: int = 0


class KnowledgeIn(BaseModel):
    fact: str
    source: str = ""
    certainty: str = "weiss"


class RelationshipIn(BaseModel):
    character_b_id: str
    change: str = ""
    new_state: str = ""


class CharacterBeatIn(BaseModel):
    character_id: str
    arc_position: str = ""
    change: str = ""
    emotional_state: str = ""
    decision: str = ""
    cost: str = ""
    notes: str = ""
    learns: list[KnowledgeIn] = []
    relationships: list[RelationshipIn] = []


class ImportMarkdownChapter(BaseModel):
    number: int
    title: str = ""
    prose_md: str = ""
    summary: str = ""
