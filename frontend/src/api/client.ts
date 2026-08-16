const BASE = "";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || res.statusText);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export type ProjectSummary = {
  id: string;
  title: string;
  updated?: string;
  wordcount: number;
  chapter_count: number;
  slug: string;
};

export type Project = {
  id: string;
  title: string;
  premise: string;
  genre: string;
  audience: string;
  logline: string;
  themes: string[];
  style_sample: string;
  target_wordcount: number;
  pov_default: string | null;
  tense: string;
  settings: { key: string; value_int: number | null; value_text: string | null }[];
  setting_rubrics: { key: string; bands: { min: number; max: number; directive: string }[] }[];
  strands: Strand[];
  characters: Character[];
  places: Place[];
  canon_facts: CanonFact[];
};

export type Strand = {
  id: string;
  name: string;
  color: string;
  pov_character_id: string | null;
  description: string;
  sort: number;
};

export type Character = {
  id: string;
  name: string;
  role: string;
  age: string | null;
  voice: string;
  goal: string;
  secret: string;
  arc: string;
  notes: string;
};

export type Place = { id: string; name: string; description: string };
export type CanonFact = {
  id: string;
  key: string;
  value: string;
  unit: string | null;
  scope: string | null;
  locked: boolean;
  source_chapter_id: string | null;
};

export type ChapterListItem = {
  id: string;
  number: number;
  title: string;
  strand_id: string | null;
  arc_id: string | null;
  pov_character_id: string | null;
  time_label: string;
  time_sort: string | null;
  place_id: string | null;
  function: string;
  status: string;
  sort: number;
  dirty: boolean;
  words: number;
  cliffhanger?: { text: string; type: string; strength: number };
};

export type DocumentLayer = {
  content: string;
  version?: number;
  dirty?: boolean;
  words?: number;
  updated?: string | null;
};

export type Question = {
  id: string;
  label: string;
  type: string;
  strand_id: string | null;
  importance: number;
  status: string;
  notes: string;
  events: { id: string; chapter_id: string; kind: string; note: string; sort: number }[];
};

export type Arc = {
  id: string;
  title: string;
  strand_id: string | null;
  body: string;
  sort: number;
  status: string;
  document?: { content: string; version: number; dirty: boolean };
};

export const api = {
  health: () => request<{ ok: boolean }>("/api/health"),
  listProjects: () => request<ProjectSummary[]>("/api/projects"),
  createProject: (title: string) =>
    request<Project>("/api/projects", { method: "POST", body: JSON.stringify({ title }) }),
  getProject: (id: string) => request<Project>(`/api/projects/${id}`),
  patchProject: (id: string, body: Partial<Project>) =>
    request<Project>(`/api/projects/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  rebuildIndex: (id: string) =>
    request<{ ok: boolean }>(`/api/projects/${id}/rebuild-index`, { method: "POST" }),
  projectHealth: (id: string) =>
    request<{ dirty_count: number; wordcount: number; chapter_count: number }>(
      `/api/projects/${id}/health`,
    ),
  putSettings: (id: string, settings: Project["settings"]) =>
    request(`/api/projects/${id}/settings`, { method: "PUT", body: JSON.stringify(settings) }),

  listStrands: (id: string) => request<Strand[]>(`/api/projects/${id}/strands`),
  createStrand: (id: string, body: Partial<Strand> & { name: string }) =>
    request<Strand>(`/api/projects/${id}/strands`, { method: "POST", body: JSON.stringify(body) }),
  patchStrand: (id: string, strandId: string, body: Partial<Strand>) =>
    request<Strand>(`/api/projects/${id}/strands/${strandId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  createCharacter: (id: string, body: Partial<Character> & { name: string }) =>
    request<Character>(`/api/projects/${id}/characters`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  patchCharacter: (id: string, charId: string, body: Partial<Character>) =>
    request<Character>(`/api/projects/${id}/characters/${charId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  createPlace: (id: string, body: { name: string; description?: string }) =>
    request<Place>(`/api/projects/${id}/places`, { method: "POST", body: JSON.stringify(body) }),

  listArcs: (id: string) => request<Arc[]>(`/api/projects/${id}/arcs`),
  createArc: (id: string, body: { title: string; body?: string; strand_id?: string | null }) =>
    request<Arc>(`/api/projects/${id}/arcs`, { method: "POST", body: JSON.stringify(body) }),
  patchArc: (id: string, arcId: string, body: Partial<Arc>) =>
    request<Arc>(`/api/projects/${id}/arcs/${arcId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  listChapters: (id: string, opts?: { strand_id?: string; order?: string }) => {
    const q = new URLSearchParams();
    if (opts?.strand_id) q.set("strand_id", opts.strand_id);
    if (opts?.order) q.set("order", opts.order);
    const qs = q.toString();
    return request<ChapterListItem[]>(`/api/projects/${id}/chapters${qs ? `?${qs}` : ""}`);
  },
  getChapter: (id: string, chapterId: string) =>
    request<Record<string, unknown>>(`/api/projects/${id}/chapters/${chapterId}`),
  createChapter: (id: string, body: { title?: string; strand_id?: string | null }) =>
    request(`/api/projects/${id}/chapters`, { method: "POST", body: JSON.stringify(body) }),
  bulkChapters: (id: string, count: number) =>
    request(`/api/projects/${id}/chapters/bulk`, {
      method: "POST",
      body: JSON.stringify({ count, title_prefix: "Kapitel" }),
    }),
  patchChapter: (id: string, chapterId: string, body: Record<string, unknown>) =>
    request(`/api/projects/${id}/chapters/${chapterId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  reorderChapters: (id: string, ids: string[]) =>
    request<ChapterListItem[]>(`/api/projects/${id}/chapters/reorder`, {
      method: "PUT",
      body: JSON.stringify({ ids }),
    }),
  getDocument: (id: string, chapterId: string, layer: string) =>
    request<DocumentLayer>(`/api/projects/${id}/chapters/${chapterId}/documents/${layer}`),
  putDocument: (
    id: string,
    chapterId: string,
    layer: string,
    content: string,
    opts?: { clear_dirty?: boolean },
  ) =>
    request<DocumentLayer>(`/api/projects/${id}/chapters/${chapterId}/documents/${layer}`, {
      method: "PUT",
      body: JSON.stringify({ content, bump_version: true, clear_dirty: opts?.clear_dirty ?? false }),
    }),
  listVersions: (id: string, chapterId: string, layer: string) =>
    request<{ version: number; author: string; created: string; content_md: string }[]>(
      `/api/projects/${id}/chapters/${chapterId}/documents/${layer}/versions`,
    ),
  putCliffhanger: (
    id: string,
    chapterId: string,
    body: { text: string; type: string; strength: number },
  ) =>
    request(`/api/projects/${id}/chapters/${chapterId}/cliffhanger`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  clearDirty: (id: string, chapterId: string) =>
    request(`/api/projects/${id}/chapters/${chapterId}/dirty/clear`, { method: "POST" }),

  listQuestions: (id: string) => request<Question[]>(`/api/projects/${id}/questions`),
  createQuestion: (id: string, body: { label: string; type?: string; importance?: number }) =>
    request<Question>(`/api/projects/${id}/questions`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  addQuestionEvent: (
    id: string,
    questionId: string,
    body: { chapter_id: string; kind: string; note?: string },
  ) =>
    request(`/api/projects/${id}/questions/${questionId}/events`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  listBeats: (id: string, chapterId: string) =>
    request<Record<string, unknown>[]>(
      `/api/projects/${id}/chapters/${chapterId}/character-beats`,
    ),
  createBeat: (id: string, chapterId: string, body: Record<string, unknown>) =>
    request(`/api/projects/${id}/chapters/${chapterId}/character-beats`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  openAt: (id: string, chapterId: string) =>
    request(`/api/projects/${id}/analytics/questions/open-at/${chapterId}`),
  curve: (id: string) => request(`/api/projects/${id}/analytics/questions/curve`),
  matrix: (id: string) => request(`/api/projects/${id}/analytics/questions/matrix`),
  checklist: (id: string) => request(`/api/projects/${id}/analytics/questions/checklist`),
  knowledge: (id: string, characterId: string, asOf: string) =>
    request<{ knows: { fact: string; certainty: string; source: string }[] }>(
      `/api/projects/${id}/analytics/knowledge/${characterId}?as_of_chapter_id=${asOf}`,
    ),
  wordcounts: (id: string) =>
    request<{ total: number; target: number; by_strand: Record<string, number> }>(
      `/api/projects/${id}/analytics/wordcounts`,
    ),
  exportJson: (id: string) => request<Record<string, unknown>>(`/api/projects/${id}/export/json`, { method: "POST" }),
  importJson: (payload: Record<string, unknown>) =>
    request<Project>(`/api/projects/import/json`, { method: "POST", body: JSON.stringify(payload) }),
  exportMarkdown: (id: string) =>
    request<{ filename: string; content: string }>(`/api/projects/${id}/export/markdown`, {
      method: "POST",
    }),

  listProfiles: () => request<ModelProfile[]>("/api/model-profiles"),
  checkProfileHealth: (profileId: string) =>
    request<{ id: string; ok: boolean }>(`/api/model-profiles/${profileId}/health`, {
      method: "POST",
    }),
  listProfileModels: (profileId: string) =>
    request<{ models: string[] }>(`/api/model-profiles/${profileId}/models`),
  listPrompts: (projectId?: string) =>
    request<PromptTemplate[]>(
      `/api/prompt-templates${projectId ? `?project_id=${projectId}` : ""}`,
    ),
  compileContext: (id: string, documentId: string, action = "generate") =>
    request<{ context: string; note?: string }>(`/api/projects/${id}/compile-context`, {
      method: "POST",
      body: JSON.stringify({ document_id: documentId, action }),
    }),
  warmup: (id: string, profileId?: string) =>
    request<{ ok: boolean }>(
      `/api/projects/${id}/warmup${profileId ? `?profile_id=${profileId}` : ""}`,
      { method: "POST" },
    ),
  createSuggestion: (
    id: string,
    body: {
      document_id: string;
      action: string;
      profile_id?: string;
      prompt_id?: string;
      context?: string;
      stream?: boolean;
    },
  ) =>
    request<Suggestion>(`/api/projects/${id}/suggestions`, {
      method: "POST",
      body: JSON.stringify({ ...body, stream: false }),
    }),
  streamSuggestion: async (
    id: string,
    body: {
      document_id: string;
      action: string;
      profile_id?: string;
      prompt_id?: string;
      context?: string;
    },
    handlers: {
      onStart?: (suggestionId: string) => void;
      onDelta?: (text: string) => void;
      onDone?: (suggestion: Suggestion) => void;
      onError?: (error: string) => void;
    },
  ) => {
    const res = await fetch(`/api/projects/${id}/suggestions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...body, stream: true }),
    });
    if (!res.ok || !res.body) {
      throw new Error(await res.text());
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split("\n\n");
      buffer = parts.pop() || "";
      for (const part of parts) {
        const lines = part.split("\n");
        let event = "message";
        let data = "";
        for (const line of lines) {
          if (line.startsWith("event: ")) event = line.slice(7).trim();
          if (line.startsWith("data: ")) data += line.slice(6);
        }
        if (!data) continue;
        const payload = JSON.parse(data);
        if (event === "start") handlers.onStart?.(payload.suggestion_id);
        if (event === "delta") handlers.onDelta?.(payload.text || "");
        if (event === "done") handlers.onDone?.(payload.suggestion);
        if (event === "error") handlers.onError?.(payload.error || "Fehler");
      }
    }
  },
  acceptSuggestion: (id: string, suggestionId: string) =>
    request<Suggestion>(`/api/projects/${id}/suggestions/${suggestionId}/accept`, {
      method: "POST",
      body: JSON.stringify({ as_new_version: true }),
    }),
  rejectSuggestion: (id: string, suggestionId: string) =>
    request<Suggestion>(`/api/projects/${id}/suggestions/${suggestionId}/reject`, {
      method: "POST",
    }),
  mergeParagraphs: (id: string, suggestionId: string, paragraphs: string[]) =>
    request(`/api/projects/${id}/suggestions/${suggestionId}/merge-paragraphs`, {
      method: "POST",
      body: JSON.stringify({ paragraphs, mode: "replace_all" }),
    }),
  refineSuggestion: (id: string, suggestionId: string, critique: string, profileId?: string) =>
    request<Suggestion>(`/api/projects/${id}/suggestions/${suggestionId}/refine`, {
      method: "POST",
      body: JSON.stringify({ critique, profile_id: profileId, stream: false }),
    }),
};

export type ModelProfile = {
  id: string;
  name: string;
  provider: string;
  model_id: string;
  role_tags: string[];
  last_health_ok: boolean | null;
  timeout_s: number;
  context_budget: number;
};

export type PromptTemplate = {
  id: string;
  layer: string;
  action: string;
  role_tag?: string;
  system_md: string;
  user_md: string;
};

export type Suggestion = {
  id: string;
  document_id: string;
  content_md: string;
  model?: string;
  profile_id?: string;
  prompt_id?: string;
  action?: string;
  context_used?: string;
  status: string;
  tokens_in?: number;
  tokens_out?: number;
  cost?: number;
  latency_ms?: number;
  error?: string | null;
};
