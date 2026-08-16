import {
  DndContext,
  PointerSensor,
  closestCenter,
  useSensor,
  useSensors,
  type DragEndEvent,
} from "@dnd-kit/core";
import {
  SortableContext,
  arrayMove,
  useSortable,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { EditorContent, useEditor } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  api,
  type ChapterListItem,
  type DocumentLayer,
  type Project,
  type Question,
  type Strand,
} from "../api/client";
import { SuggestionPanel } from "../components/SuggestionPanel";

type NavMode = "global" | "structure" | "chapter" | "analytics";
type Layer = "summary" | "beats" | "prose";

const STATUS_DOT: Record<string, string> = {
  empty: "○",
  summary: "◐",
  beats: "◑",
  prose: "●",
  reviewed: "◆",
};

const EVENT_KINDS = [
  "gestellt",
  "verschaerft",
  "teilbeantwortet",
  "falsche_Fahrte",
  "beantwortet",
  "fallengelassen",
];

function SortableChapter({
  chapter,
  active,
  strandColor,
  onSelect,
}: {
  chapter: ChapterListItem;
  active: boolean;
  strandColor?: string;
  onSelect: () => void;
}) {
  const { attributes, listeners, setNodeRef, transform, transition } = useSortable({
    id: chapter.id,
  });
  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
  };
  return (
    <button
      ref={setNodeRef}
      style={style}
      {...attributes}
      {...listeners}
      onClick={onSelect}
      className={`flex w-full items-start gap-2 rounded px-2 py-1.5 text-left text-sm ${
        active ? "bg-[var(--color-accent)]/15" : "hover:bg-black/5"
      } ${chapter.dirty ? "text-[var(--color-warn)]" : ""}`}
    >
      <span className="mt-0.5 w-4 shrink-0 opacity-70">{STATUS_DOT[chapter.status] || "○"}</span>
      <span
        className="mt-1 h-2 w-2 shrink-0 rounded-full"
        style={{ background: strandColor || "#999" }}
      />
      <span className="min-w-0 flex-1">
        <span className="font-medium">
          {chapter.number}. {chapter.title}
        </span>
        {chapter.dirty && <span className="ml-1 text-xs">dirty</span>}
      </span>
    </button>
  );
}

function ProseEditor({
  content,
  onChange,
}: {
  content: string;
  onChange: (md: string) => void;
}) {
  const editor = useEditor({
    extensions: [StarterKit],
    content: paragraphsToHtml(content),
    onUpdate: ({ editor: ed }) => {
      onChange(htmlToParagraphs(ed.getHTML()));
    },
  });

  useEffect(() => {
    if (!editor) return;
    const current = htmlToParagraphs(editor.getHTML());
    if (current !== content) {
      editor.commands.setContent(paragraphsToHtml(content), { emitUpdate: false });
    }
  }, [content, editor]);

  return (
    <div className="rounded border border-[var(--color-line)] bg-white/70 px-4 py-3 font-[family-name:var(--font-body)] text-[1.05rem] leading-relaxed">
      <EditorContent editor={editor} />
    </div>
  );
}

function paragraphsToHtml(text: string): string {
  if (!text.trim()) return "<p></p>";
  return text
    .split(/\n\n+/)
    .map((p) => `<p>${escapeHtml(p).replace(/\n/g, "<br>")}</p>`)
    .join("");
}

function htmlToParagraphs(html: string): string {
  const tmp = document.createElement("div");
  tmp.innerHTML = html;
  return Array.from(tmp.querySelectorAll("p"))
    .map((p) => p.innerText)
    .join("\n\n");
}

function escapeHtml(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

export function WorkspacePage() {
  const { projectId = "" } = useParams();
  const [project, setProject] = useState<Project | null>(null);
  const [chapters, setChapters] = useState<ChapterListItem[]>([]);
  const [arcs, setArcs] = useState<{ id: string; title: string; body: string }[]>([]);
  const [questions, setQuestions] = useState<Question[]>([]);
  const [nav, setNav] = useState<NavMode>("global");
  const [chapterId, setChapterId] = useState<string | null>(null);
  const [layer, setLayer] = useState<Layer>("summary");
  const [strandFilter, setStrandFilter] = useState<string>("");
  const [order, setOrder] = useState<"sort" | "time">("sort");
  const [focus, setFocus] = useState(false);
  const [doc, setDoc] = useState<DocumentLayer | null>(null);
  const [draft, setDraft] = useState("");
  const [versions, setVersions] = useState<
    { version: number; author: string; created: string; content_md: string }[]
  >([]);
  const [openQs, setOpenQs] = useState<{ label: string; importance: number; last_kind: string }[]>(
    [],
  );
  const [knowledge, setKnowledge] = useState<{ fact: string; certainty: string; source: string }[]>(
    [],
  );
  const [knowChar, setKnowChar] = useState<string>("");
  const [curve, setCurve] = useState<{ number: number; open_count: number; weighted: number }[]>([]);
  const [checklist, setChecklist] = useState<{ label: string; importance: number; status: string }[]>(
    [],
  );
  const [wordcounts, setWordcounts] = useState<{ total: number; target: number } | null>(null);
  const [dirtyCount, setDirtyCount] = useState(0);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cliff, setCliff] = useState({ text: "", type: "", strength: 0 });
  const [qLabel, setQLabel] = useState("");
  const [eventKind, setEventKind] = useState("gestellt");
  const [eventQuestionId, setEventQuestionId] = useState("");

  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 6 } }));

  const strandMap = useMemo(() => {
    const m = new Map<string, Strand>();
    project?.strands.forEach((s) => m.set(s.id, s));
    return m;
  }, [project]);

  const refresh = useCallback(async () => {
    const [p, ch, a, q, health, wc] = await Promise.all([
      api.getProject(projectId),
      api.listChapters(projectId, {
        strand_id: strandFilter || undefined,
        order,
      }),
      api.listArcs(projectId),
      api.listQuestions(projectId),
      api.projectHealth(projectId),
      api.wordcounts(projectId),
    ]);
    setProject(p);
    setChapters(ch);
    setArcs(a);
    setQuestions(q);
    setDirtyCount(health.dirty_count);
    setWordcounts({ total: wc.total, target: wc.target });
    if (!knowChar && p.characters[0]) setKnowChar(p.characters[0].id);
  }, [projectId, strandFilter, order, knowChar]);

  useEffect(() => {
    refresh().catch((e) => setError(String(e)));
  }, [refresh]);

  useEffect(() => {
    if (!chapterId) return;
    api
      .getDocument(projectId, chapterId, layer)
      .then((d) => {
        setDoc(d);
        setDraft(d.content || "");
      })
      .catch((e) => setError(String(e)));
    api.listVersions(projectId, chapterId, layer).then(setVersions).catch(() => setVersions([]));
    api
      .getChapter(projectId, chapterId)
      .then((c) => {
        const cl = (c.cliffhanger as { text: string; type: string; strength: number }) || {
          text: "",
          type: "",
          strength: 0,
        };
        setCliff(cl);
      })
      .catch(() => undefined);
    api
      .openAt(projectId, chapterId)
      .then((rows) => setOpenQs(rows as typeof openQs))
      .catch(() => setOpenQs([]));
  }, [projectId, chapterId, layer]);

  useEffect(() => {
    if (!chapterId || !knowChar) return;
    api
      .knowledge(projectId, knowChar, chapterId)
      .then((r) => setKnowledge(r.knows))
      .catch(() => setKnowledge([]));
  }, [projectId, chapterId, knowChar]);

  useEffect(() => {
    if (nav !== "analytics") return;
    Promise.all([api.curve(projectId), api.checklist(projectId)])
      .then(([c, cl]) => {
        setCurve(c as typeof curve);
        setChecklist(cl as typeof checklist);
      })
      .catch((e) => setError(String(e)));
  }, [nav, projectId]);

  async function saveDocument() {
    if (!chapterId) return;
    setStatusMsg("Speichern…");
    try {
      const d = await api.putDocument(projectId, chapterId, layer, draft, { clear_dirty: true });
      setDoc(d);
      setStatusMsg(`Gespeichert (v${d.version})`);
      await refresh();
    } catch (e) {
      setError(String(e));
    }
  }

  async function onDragEnd(event: DragEndEvent) {
    const { active, over } = event;
    if (!over || active.id === over.id) return;
    const oldIndex = chapters.findIndex((c) => c.id === active.id);
    const newIndex = chapters.findIndex((c) => c.id === over.id);
    const next = arrayMove(chapters, oldIndex, newIndex);
    setChapters(next);
    // reorder needs full chapter list without filter
    const all = await api.listChapters(projectId, { order: "sort" });
    const idSet = new Set(next.map((c) => c.id));
    const filteredOrder = next.map((c) => c.id);
    const rest = all.filter((c) => !idSet.has(c.id)).map((c) => c.id);
    // When filtering, only reorder within filtered view relative to full list:
    // replace positions of filtered ids with new order
    const fullIds = all.map((c) => c.id);
    const positions = fullIds.map((id, i) => (idSet.has(id) ? i : -1)).filter((i) => i >= 0);
    const merged = [...fullIds];
    positions.forEach((pos, i) => {
      merged[pos] = filteredOrder[i];
    });
    await api.reorderChapters(projectId, strandFilter ? merged : next.map((c) => c.id));
    void rest;
    await refresh();
  }

  if (!project) {
    return (
      <div className="p-8">
        {error ? <p className="text-red-800">{error}</p> : <p>Lade Projekt…</p>}
      </div>
    );
  }

  return (
    <div className={`flex h-screen flex-col ${focus ? "bg-[#f7f3eb]" : ""}`}>
      <header className="flex items-center gap-4 border-b border-[var(--color-line)] bg-white/50 px-4 py-2 backdrop-blur">
        <Link to="/" className="text-sm text-[var(--color-accent)]">
          ← Projekte
        </Link>
        <h1 className="font-[family-name:var(--font-display)] text-xl">{project.title}</h1>
        <div className="ml-auto flex flex-wrap items-center gap-3 text-sm text-[#5c5346]">
          {dirtyCount > 0 && (
            <span className="rounded bg-amber-100 px-2 py-0.5 text-amber-900">
              {dirtyCount} dirty
            </span>
          )}
          {wordcounts && (
            <span>
              {wordcounts.total.toLocaleString("de-DE")} /{" "}
              {wordcounts.target.toLocaleString("de-DE")} Wörter
            </span>
          )}
          <button
            className="rounded border border-[var(--color-line)] px-2 py-1"
            onClick={() => setFocus((f) => !f)}
          >
            {focus ? "Fokus aus" : "Fokus"}
          </button>
          <button
            className="rounded border border-[var(--color-line)] px-2 py-1"
            onClick={async () => {
              const data = await api.exportJson(projectId);
              const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
              const url = URL.createObjectURL(blob);
              const a = document.createElement("a");
              a.href = url;
              a.download = `${project.title}.json`;
              a.click();
            }}
          >
            JSON-Export
          </button>
          <button
            className="rounded border border-[var(--color-line)] px-2 py-1"
            onClick={async () => {
              await api.rebuildIndex(projectId);
              setStatusMsg("Index neu aufgebaut");
              await refresh();
            }}
          >
            Reindex
          </button>
        </div>
      </header>

      {error && (
        <div className="bg-red-50 px-4 py-2 text-sm text-red-900">
          {error}
          <button className="ml-2 underline" onClick={() => setError(null)}>
            schließen
          </button>
        </div>
      )}
      {statusMsg && <div className="bg-emerald-50 px-4 py-1 text-sm text-emerald-900">{statusMsg}</div>}

      <div className="flex min-h-0 flex-1">
        {!focus && (
          <aside className="flex w-72 shrink-0 flex-col border-r border-[var(--color-line)] bg-white/40">
            <nav className="flex flex-col gap-1 border-b border-[var(--color-line)] p-3 text-sm">
              {(
                [
                  ["global", "Global"],
                  ["structure", "Struktur"],
                  ["chapter", "Kapitel"],
                  ["analytics", "Analysen"],
                ] as const
              ).map(([k, label]) => (
                <button
                  key={k}
                  className={`rounded px-2 py-1 text-left ${nav === k ? "bg-[var(--color-accent)] text-white" : "hover:bg-black/5"}`}
                  onClick={() => setNav(k)}
                >
                  {label}
                </button>
              ))}
            </nav>

            {nav === "chapter" && (
              <div className="flex min-h-0 flex-1 flex-col p-2">
                <div className="mb-2 flex gap-2">
                  <select
                    className="flex-1 rounded border border-[var(--color-line)] bg-white/80 px-1 text-xs"
                    value={strandFilter}
                    onChange={(e) => setStrandFilter(e.target.value)}
                  >
                    <option value="">Alle Stränge</option>
                    {project.strands.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name}
                      </option>
                    ))}
                  </select>
                  <button
                    className="rounded border border-[var(--color-line)] px-2 text-xs"
                    onClick={() => setOrder((o) => (o === "sort" ? "time" : "sort"))}
                  >
                    {order === "sort" ? "Lesereihenfolge" : "Zeitachse"}
                  </button>
                </div>
                <div className="mb-2 flex gap-1">
                  <button
                    className="flex-1 rounded bg-[var(--color-accent)] px-2 py-1 text-xs text-white"
                    onClick={async () => {
                      await api.createChapter(projectId, {});
                      await refresh();
                    }}
                  >
                    + Kapitel
                  </button>
                  <button
                    className="rounded border border-[var(--color-line)] px-2 py-1 text-xs"
                    onClick={async () => {
                      await api.bulkChapters(projectId, 60);
                      await refresh();
                    }}
                  >
                    +60
                  </button>
                </div>
                <div className="min-h-0 flex-1 overflow-auto">
                  <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
                    <SortableContext items={chapters.map((c) => c.id)} strategy={verticalListSortingStrategy}>
                      {chapters.map((c) => (
                        <SortableChapter
                          key={c.id}
                          chapter={c}
                          active={chapterId === c.id}
                          strandColor={c.strand_id ? strandMap.get(c.strand_id)?.color : undefined}
                          onSelect={() => {
                            setChapterId(c.id);
                            setNav("chapter");
                          }}
                        />
                      ))}
                    </SortableContext>
                  </DndContext>
                </div>
              </div>
            )}

            {nav === "structure" && (
              <div className="space-y-2 overflow-auto p-3 text-sm">
                {arcs.map((a) => (
                  <div key={a.id} className="rounded border border-[var(--color-line)] bg-white/60 p-2">
                    {a.title}
                  </div>
                ))}
                <button
                  className="w-full rounded bg-[var(--color-accent)] px-2 py-1 text-white"
                  onClick={async () => {
                    const title = prompt("Arctitel?");
                    if (!title) return;
                    await api.createArc(projectId, { title });
                    await refresh();
                  }}
                >
                  + Arc
                </button>
              </div>
            )}
          </aside>
        )}

        <main className="min-w-0 flex-1 overflow-auto p-4">
          {nav === "global" && (
            <GlobalEditor
              project={project}
              onChange={async (patch) => {
                const p = await api.patchProject(projectId, patch);
                setProject(p);
              }}
              onSettings={async (settings) => {
                await api.putSettings(projectId, settings);
                await refresh();
              }}
              onAddStrand={async () => {
                const name = prompt("Strangname?");
                if (!name) return;
                await api.createStrand(projectId, { name, color: randomColor() });
                await refresh();
              }}
              onAddCharacter={async () => {
                const name = prompt("Figur?");
                if (!name) return;
                await api.createCharacter(projectId, { name });
                await refresh();
              }}
              onAddPlace={async () => {
                const name = prompt("Ort?");
                if (!name) return;
                await api.createPlace(projectId, { name });
                await refresh();
              }}
            />
          )}

          {nav === "structure" && (
            <div className="mx-auto max-w-3xl space-y-4">
              <h2 className="font-[family-name:var(--font-display)] text-3xl">Grobstruktur</h2>
              {arcs.map((a) => (
                <ArcEditor
                  key={a.id}
                  arc={a}
                  onSave={async (body) => {
                    await api.patchArc(projectId, a.id, { body });
                    await refresh();
                  }}
                />
              ))}
            </div>
          )}

          {nav === "chapter" && chapterId && (
            <div className="mx-auto max-w-3xl space-y-4">
              <ChapterMeta
                project={project}
                chapter={chapters.find((c) => c.id === chapterId)}
                onPatch={async (body) => {
                  await api.patchChapter(projectId, chapterId, body);
                  await refresh();
                }}
              />
              <div className="flex gap-2">
                {(["summary", "beats", "prose"] as Layer[]).map((l) => (
                  <button
                    key={l}
                    className={`rounded px-3 py-1 text-sm ${layer === l ? "bg-[var(--color-accent)] text-white" : "border border-[var(--color-line)]"}`}
                    onClick={() => setLayer(l)}
                  >
                    {l === "summary" ? "Übersicht" : l === "beats" ? "Beats" : "Prosa"}
                  </button>
                ))}
                <button
                  className="ml-auto rounded bg-[var(--color-accent)] px-3 py-1 text-sm text-white"
                  onClick={() => void saveDocument()}
                >
                  Speichern
                </button>
                <button
                  className="rounded border border-[var(--color-line)] px-3 py-1 text-sm"
                  onClick={async () => {
                    await api.clearDirty(projectId, chapterId);
                    await refresh();
                  }}
                >
                  Dirty ignorieren
                </button>
              </div>
              {doc?.dirty && (
                <p className="text-sm text-[var(--color-warn)]">
                  Dieses Dokument ist als dirty markiert (Elternknoten geändert).
                </p>
              )}
              {layer === "prose" ? (
                <ProseEditor content={draft} onChange={setDraft} />
              ) : (
                <textarea
                  className="min-h-[40vh] w-full rounded border border-[var(--color-line)] bg-white/70 p-3 font-[family-name:var(--font-body)]"
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                />
              )}
              <div className="rounded border border-[var(--color-line)] bg-white/50 p-3">
                <h3 className="mb-2 font-medium">Cliffhanger</h3>
                <textarea
                  className="mb-2 w-full rounded border border-[var(--color-line)] bg-white/80 p-2 text-sm"
                  rows={2}
                  value={cliff.text}
                  onChange={(e) => setCliff({ ...cliff, text: e.target.value })}
                />
                <div className="flex gap-2">
                  <input
                    className="flex-1 rounded border border-[var(--color-line)] px-2 py-1 text-sm"
                    placeholder="Typ"
                    value={cliff.type}
                    onChange={(e) => setCliff({ ...cliff, type: e.target.value })}
                  />
                  <input
                    type="number"
                    min={0}
                    max={3}
                    className="w-20 rounded border border-[var(--color-line)] px-2 py-1 text-sm"
                    value={cliff.strength}
                    onChange={(e) =>
                      setCliff({ ...cliff, strength: Number(e.target.value) })
                    }
                  />
                  <button
                    className="rounded bg-[var(--color-accent)] px-3 py-1 text-sm text-white"
                    onClick={async () => {
                      await api.putCliffhanger(projectId, chapterId, cliff);
                      setStatusMsg("Cliffhanger gespeichert");
                    }}
                  >
                    Speichern
                  </button>
                </div>
              </div>
            </div>
          )}

          {nav === "chapter" && !chapterId && (
            <p className="text-[#6b6254]">Kapitel in der Navigation wählen.</p>
          )}

          {nav === "analytics" && (
            <div className="mx-auto max-w-3xl space-y-8">
              <h2 className="font-[family-name:var(--font-display)] text-3xl">Analysen</h2>
              <section>
                <h3 className="mb-2 text-lg font-medium">Spannungskurve</h3>
                <div className="flex h-40 items-end gap-1 rounded border border-[var(--color-line)] bg-white/50 p-3">
                  {curve.map((p) => (
                    <div
                      key={p.number}
                      title={`Kap ${p.number}: ${p.open_count} offen (gewicht ${p.weighted})`}
                      className="flex-1 bg-[var(--color-accent)]/80"
                      style={{ height: `${Math.min(100, p.weighted * 12)}%` }}
                    />
                  ))}
                </div>
              </section>
              <section>
                <h3 className="mb-2 text-lg font-medium">Prüfliste offener Fragen</h3>
                <ul className="space-y-1 text-sm">
                  {checklist.map((q, i) => (
                    <li key={i} className="rounded border border-[var(--color-line)] bg-white/60 px-3 py-2">
                      <strong>{q.label}</strong> · {q.status} · Wichtigkeit {q.importance}
                    </li>
                  ))}
                  {checklist.length === 0 && <li>Keine offenen Fragen.</li>}
                </ul>
              </section>
            </div>
          )}
        </main>

        {!focus && (
          <aside className="flex w-80 shrink-0 flex-col gap-4 overflow-auto border-l border-[var(--color-line)] bg-white/40 p-3 text-sm">
            <div>
              <h3 className="mb-1 font-[family-name:var(--font-display)] text-lg">Assistenz</h3>
              <p className="text-xs text-[#6b6254]">
                Vorschläge schreiben nie direkt — Übernahme nur nach Prüfung.
              </p>
            </div>

            {nav === "chapter" && chapterId && (
              <SuggestionPanel
                projectId={projectId}
                chapterId={chapterId}
                layer={layer}
                currentText={draft}
                onApplied={async () => {
                  const d = await api.getDocument(projectId, chapterId, layer);
                  setDoc(d);
                  setDraft(d.content || "");
                  const vers = await api.listVersions(projectId, chapterId, layer);
                  setVersions(vers);
                  await refresh();
                  setStatusMsg("Vorschlag übernommen");
                }}
              />
            )}

            {chapterId && (
              <>
                <div>
                  <h4 className="mb-1 font-medium">Offene Fragen hier</h4>
                  <ul className="space-y-1">
                    {openQs.map((q, i) => (
                      <li key={i} className="rounded bg-amber-50 px-2 py-1 text-amber-950">
                        {q.label} ({q.last_kind})
                      </li>
                    ))}
                    {openQs.length === 0 && <li className="text-[#6b6254]">Keine</li>}
                  </ul>
                </div>

                <div>
                  <h4 className="mb-1 font-medium">Wissensstand</h4>
                  <select
                    className="mb-2 w-full rounded border border-[var(--color-line)] bg-white px-2 py-1"
                    value={knowChar}
                    onChange={(e) => setKnowChar(e.target.value)}
                  >
                    {project.characters.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                  <ul className="space-y-1">
                    {knowledge.map((k, i) => (
                      <li key={i} className="rounded bg-white/70 px-2 py-1">
                        <span className="font-medium">{k.fact}</span>
                        <div className="text-xs text-[#6b6254]">
                          {k.certainty} · {k.source}
                        </div>
                      </li>
                    ))}
                    {knowledge.length === 0 && (
                      <li className="text-[#6b6254]">Noch kein Wissen erfasst.</li>
                    )}
                  </ul>
                  <button
                    className="mt-2 w-full rounded border border-[var(--color-line)] px-2 py-1"
                    onClick={async () => {
                      if (!knowChar || !chapterId) return;
                      const fact = prompt("Neue Tatsache?");
                      if (!fact) return;
                      await api.createBeat(projectId, chapterId, {
                        character_id: knowChar,
                        learns: [{ fact, source: "manuell", certainty: "weiss" }],
                        relationships: [],
                      });
                      const r = await api.knowledge(projectId, knowChar, chapterId);
                      setKnowledge(r.knows);
                    }}
                  >
                    Wissen hinzufügen
                  </button>
                </div>

                <div>
                  <h4 className="mb-1 font-medium">Frageereignis</h4>
                  <div className="mb-2 flex gap-1">
                    <input
                      className="flex-1 rounded border border-[var(--color-line)] px-2 py-1"
                      placeholder="Neue Frage"
                      value={qLabel}
                      onChange={(e) => setQLabel(e.target.value)}
                    />
                    <button
                      className="rounded bg-[var(--color-accent)] px-2 text-white"
                      onClick={async () => {
                        if (!qLabel.trim()) return;
                        const q = await api.createQuestion(projectId, { label: qLabel.trim() });
                        setQLabel("");
                        setEventQuestionId(q.id);
                        await refresh();
                      }}
                    >
                      +
                    </button>
                  </div>
                  <select
                    className="mb-1 w-full rounded border border-[var(--color-line)] bg-white px-2 py-1"
                    value={eventQuestionId}
                    onChange={(e) => setEventQuestionId(e.target.value)}
                  >
                    <option value="">Frage wählen</option>
                    {questions.map((q) => (
                      <option key={q.id} value={q.id}>
                        {q.label}
                      </option>
                    ))}
                  </select>
                  <select
                    className="mb-1 w-full rounded border border-[var(--color-line)] bg-white px-2 py-1"
                    value={eventKind}
                    onChange={(e) => setEventKind(e.target.value)}
                  >
                    {EVENT_KINDS.map((k) => (
                      <option key={k} value={k}>
                        {k}
                      </option>
                    ))}
                  </select>
                  <button
                    className="w-full rounded border border-[var(--color-line)] px-2 py-1"
                    onClick={async () => {
                      if (!eventQuestionId || !chapterId) return;
                      await api.addQuestionEvent(projectId, eventQuestionId, {
                        chapter_id: chapterId,
                        kind: eventKind,
                      });
                      await refresh();
                      const rows = await api.openAt(projectId, chapterId);
                      setOpenQs(rows as typeof openQs);
                    }}
                  >
                    Ereignis setzen
                  </button>
                </div>

                <div>
                  <h4 className="mb-1 font-medium">Versionen ({layer})</h4>
                  <ul className="max-h-40 space-y-1 overflow-auto">
                    {versions.map((v) => (
                      <li key={v.version} className="rounded bg-white/70 px-2 py-1 text-xs">
                        v{v.version} · {v.author} · {v.created}
                      </li>
                    ))}
                    {versions.length === 0 && <li className="text-[#6b6254]">Keine</li>}
                  </ul>
                </div>
              </>
            )}
          </aside>
        )}
      </div>
    </div>
  );
}

function GlobalEditor({
  project,
  onChange,
  onSettings,
  onAddStrand,
  onAddCharacter,
  onAddPlace,
}: {
  project: Project;
  onChange: (patch: Partial<Project>) => Promise<void>;
  onSettings: (settings: Project["settings"]) => Promise<void>;
  onAddStrand: () => Promise<void>;
  onAddCharacter: () => Promise<void>;
  onAddPlace: () => Promise<void>;
}) {
  const [local, setLocal] = useState(project);
  useEffect(() => setLocal(project), [project]);

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <h2 className="font-[family-name:var(--font-display)] text-3xl">Global</h2>
      {(
        [
          ["title", "Titel"],
          ["premise", "Prämisse"],
          ["genre", "Genre"],
          ["audience", "Zielgruppe"],
          ["logline", "Logline"],
          ["style_sample", "Stilprobe"],
        ] as const
      ).map(([key, label]) => (
        <label key={key} className="block text-sm">
          {label}
          <textarea
            className="mt-1 w-full rounded border border-[var(--color-line)] bg-white/70 p-2"
            rows={key === "premise" || key === "style_sample" ? 4 : 2}
            value={(local as Record<string, unknown>)[key] as string}
            onChange={(e) => setLocal({ ...local, [key]: e.target.value })}
            onBlur={() => void onChange({ [key]: (local as Record<string, unknown>)[key] as string })}
          />
        </label>
      ))}
      <label className="block text-sm">
        Zielumfang (Wörter)
        <input
          type="number"
          className="mt-1 w-full rounded border border-[var(--color-line)] bg-white/70 p-2"
          value={local.target_wordcount}
          onChange={(e) => setLocal({ ...local, target_wordcount: Number(e.target.value) })}
          onBlur={() => void onChange({ target_wordcount: local.target_wordcount })}
        />
      </label>

      <section>
        <h3 className="mb-2 text-lg font-medium">Regler</h3>
        <div className="grid gap-3 sm:grid-cols-2">
          {local.settings.map((s, idx) => (
            <label key={s.key} className="rounded border border-[var(--color-line)] bg-white/50 p-2 text-sm">
              {s.key.replace(/_/g, " ")}: {s.value_int}
              <input
                type="range"
                min={0}
                max={10}
                className="mt-1 w-full"
                value={s.value_int ?? 5}
                onChange={(e) => {
                  const next = [...local.settings];
                  next[idx] = { ...s, value_int: Number(e.target.value) };
                  setLocal({ ...local, settings: next });
                }}
                onMouseUp={() => void onSettings(local.settings)}
                onTouchEnd={() => void onSettings(local.settings)}
              />
            </label>
          ))}
        </div>
      </section>

      <section className="space-y-2">
        <div className="flex items-center justify-between">
          <h3 className="text-lg font-medium">Erzählstränge ({local.strands.length})</h3>
          <button className="rounded bg-[var(--color-accent)] px-2 py-1 text-sm text-white" onClick={() => void onAddStrand()}>
            +
          </button>
        </div>
        <ul className="space-y-1">
          {local.strands.map((s) => (
            <li key={s.id} className="flex items-center gap-2 rounded bg-white/60 px-2 py-1 text-sm">
              <span className="h-3 w-3 rounded-full" style={{ background: s.color }} />
              {s.name}
            </li>
          ))}
        </ul>
      </section>

      <section className="space-y-2">
        <div className="flex items-center justify-between">
          <h3 className="text-lg font-medium">Figuren ({local.characters.length})</h3>
          <button
            className="rounded bg-[var(--color-accent)] px-2 py-1 text-sm text-white"
            onClick={() => void onAddCharacter()}
          >
            +
          </button>
        </div>
        <ul className="columns-2 gap-2 text-sm">
          {local.characters.map((c) => (
            <li key={c.id} className="mb-1 break-inside-avoid rounded bg-white/60 px-2 py-1">
              {c.name}
            </li>
          ))}
        </ul>
      </section>

      <section className="space-y-2">
        <div className="flex items-center justify-between">
          <h3 className="text-lg font-medium">Orte ({local.places.length})</h3>
          <button className="rounded bg-[var(--color-accent)] px-2 py-1 text-sm text-white" onClick={() => void onAddPlace()}>
            +
          </button>
        </div>
        <ul className="text-sm">
          {local.places.map((p) => (
            <li key={p.id} className="rounded bg-white/60 px-2 py-1">
              {p.name}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

function ArcEditor({ arc, onSave }: { arc: { id: string; title: string; body: string }; onSave: (body: string) => Promise<void> }) {
  const [body, setBody] = useState(arc.body);
  useEffect(() => setBody(arc.body), [arc.body]);
  return (
    <div className="rounded border border-[var(--color-line)] bg-white/60 p-3">
      <h3 className="mb-2 font-[family-name:var(--font-display)] text-xl">{arc.title}</h3>
      <textarea
        className="mb-2 min-h-32 w-full rounded border border-[var(--color-line)] bg-white/80 p-2"
        value={body}
        onChange={(e) => setBody(e.target.value)}
      />
      <button
        className="rounded bg-[var(--color-accent)] px-3 py-1 text-sm text-white"
        onClick={() => void onSave(body)}
      >
        Speichern
      </button>
    </div>
  );
}

function ChapterMeta({
  project,
  chapter,
  onPatch,
}: {
  project: Project;
  chapter?: ChapterListItem;
  onPatch: (body: Record<string, unknown>) => Promise<void>;
}) {
  if (!chapter) return null;
  return (
    <div className="space-y-2">
      <input
        className="w-full border-0 border-b border-[var(--color-line)] bg-transparent font-[family-name:var(--font-display)] text-3xl outline-none"
        value={chapter.title}
        onChange={(e) => void onPatch({ title: e.target.value })}
      />
      <div className="flex flex-wrap gap-2 text-sm">
        <select
          className="rounded border border-[var(--color-line)] bg-white/70 px-2 py-1"
          value={chapter.strand_id || ""}
          onChange={(e) => void onPatch({ strand_id: e.target.value || null })}
        >
          <option value="">Kein Strang</option>
          {project.strands.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
        <select
          className="rounded border border-[var(--color-line)] bg-white/70 px-2 py-1"
          value={chapter.pov_character_id || ""}
          onChange={(e) => void onPatch({ pov_character_id: e.target.value || null })}
        >
          <option value="">Kein POV</option>
          {project.characters.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
        <input
          className="rounded border border-[var(--color-line)] bg-white/70 px-2 py-1"
          placeholder="Zeit"
          value={chapter.time_label || ""}
          onChange={(e) => void onPatch({ time_label: e.target.value })}
        />
        <input
          className="rounded border border-[var(--color-line)] bg-white/70 px-2 py-1"
          placeholder="time_sort (ISO)"
          value={chapter.time_sort || ""}
          onChange={(e) => void onPatch({ time_sort: e.target.value || null })}
        />
        <input
          className="min-w-[12rem] flex-1 rounded border border-[var(--color-line)] bg-white/70 px-2 py-1"
          placeholder="Funktion"
          value={chapter.function || ""}
          onChange={(e) => void onPatch({ function: e.target.value })}
        />
      </div>
    </div>
  );
}

function randomColor(): string {
  const colors = ["#0f5c4c", "#8b3a2a", "#3b4d6b", "#6b4f2a", "#2f5d7c", "#5c2d5a"];
  return colors[Math.floor(Math.random() * colors.length)];
}
