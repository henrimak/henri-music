import { diffLines } from "diff";
import { useEffect, useMemo, useState } from "react";
import {
  api,
  type ModelProfile,
  type PromptTemplate,
  type Suggestion,
} from "../api/client";

type Props = {
  projectId: string;
  chapterId: string | null;
  layer: "summary" | "beats" | "prose";
  currentText: string;
  onApplied: () => void;
};

export function SuggestionPanel({
  projectId,
  chapterId,
  layer,
  currentText,
  onApplied,
}: Props) {
  const [profiles, setProfiles] = useState<ModelProfile[]>([]);
  const [prompts, setPrompts] = useState<PromptTemplate[]>([]);
  const [profileId, setProfileId] = useState("");
  const [promptId, setPromptId] = useState("");
  const [context, setContext] = useState("");
  const [streaming, setStreaming] = useState("");
  const [busy, setBusy] = useState(false);
  const [suggestion, setSuggestion] = useState<Suggestion | null>(null);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [critique, setCritique] = useState("");
  const [error, setError] = useState<string | null>(null);

  const documentId = chapterId ? `${chapterId}:${layer}` : null;

  useEffect(() => {
    Promise.all([api.listProfiles(), api.listPrompts(projectId)])
      .then(([p, t]) => {
        setProfiles(p);
        setPrompts(t);
        if (p[0]) setProfileId(p[0].id);
      })
      .catch((e) => setError(String(e)));
  }, [projectId]);

  useEffect(() => {
    if (!documentId) return;
    const match = prompts.find((t) => t.layer === layer && t.action === "generate");
    setPromptId(match?.id || "");
    api
      .compileContext(projectId, documentId, "generate")
      .then((r) => setContext(r.context))
      .catch(() => undefined);
    setSuggestion(null);
    setStreaming("");
    setSelected(new Set());
  }, [documentId, layer, projectId, prompts]);

  const paragraphs = useMemo(
    () => (suggestion?.content_md || streaming || "").split(/\n\n+/).filter(Boolean),
    [suggestion, streaming],
  );

  const diffs = useMemo(() => {
    const right = suggestion?.content_md || streaming || "";
    if (!right) return [];
    return diffLines(currentText || "", right);
  }, [currentText, suggestion, streaming]);

  async function run(action: "generate" | "critique") {
    if (!documentId) return;
    setBusy(true);
    setError(null);
    setStreaming("");
    setSuggestion(null);
    setSelected(new Set());
    try {
      const prompt =
        prompts.find((t) => t.layer === layer && t.action === action)?.id || promptId || undefined;
      await api.streamSuggestion(
        projectId,
        {
          document_id: documentId,
          action,
          profile_id: profileId || undefined,
          prompt_id: prompt,
          context,
        },
        {
          onDelta: (t) => setStreaming((s) => s + t),
          onDone: (sug) => {
            setSuggestion(sug);
            setStreaming("");
          },
          onError: (e) => setError(e),
        },
      );
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }

  if (!chapterId) {
    return (
      <p className="text-xs text-[#6b6254]">Kapitel wählen, um Vorschläge anzufordern.</p>
    );
  }

  return (
    <div className="space-y-3 border-t border-[var(--color-line)] pt-3">
      <h4 className="font-[family-name:var(--font-display)] text-lg">KI-Vorschlag</h4>
      {error && <p className="text-xs text-red-800">{error}</p>}

      <label className="block text-xs">
        Modellprofil
        <select
          className="mt-1 w-full rounded border border-[var(--color-line)] bg-white px-2 py-1"
          value={profileId}
          onChange={(e) => setProfileId(e.target.value)}
        >
          {profiles.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name} ({p.provider}/{p.model_id})
              {p.last_health_ok === false ? " — offline" : ""}
            </option>
          ))}
        </select>
      </label>

      <div className="flex gap-1">
        <button
          className="flex-1 rounded border border-[var(--color-line)] px-2 py-1 text-xs"
          disabled={busy || !profileId}
          onClick={async () => {
            try {
              const r = await api.checkProfileHealth(profileId);
              setProfiles((ps) =>
                ps.map((p) => (p.id === profileId ? { ...p, last_health_ok: r.ok } : p)),
              );
            } catch (e) {
              setError(String(e));
            }
          }}
        >
          Health
        </button>
        <button
          className="flex-1 rounded border border-[var(--color-line)] px-2 py-1 text-xs"
          disabled={busy}
          onClick={async () => {
            try {
              await api.warmup(projectId, profileId || undefined);
            } catch (e) {
              setError(String(e));
            }
          }}
        >
          Warmup
        </button>
      </div>

      <label className="block text-xs">
        Kontext (editierbar)
        <textarea
          className="mt-1 max-h-40 w-full rounded border border-[var(--color-line)] bg-white/80 p-2 font-mono text-[11px] leading-snug"
          value={context}
          onChange={(e) => setContext(e.target.value)}
        />
      </label>

      <div className="flex gap-1">
        <button
          className="flex-1 rounded bg-[var(--color-accent)] px-2 py-1.5 text-xs text-white disabled:opacity-50"
          disabled={busy}
          onClick={() => void run("generate")}
        >
          {busy ? "Läuft…" : "Text vorschlagen"}
        </button>
        <button
          className="flex-1 rounded border border-[var(--color-line)] px-2 py-1.5 text-xs disabled:opacity-50"
          disabled={busy}
          onClick={() => void run("critique")}
        >
          Kritik statt Text
        </button>
      </div>

      {(streaming || suggestion) && (
        <>
          <div className="max-h-48 overflow-auto rounded border border-[var(--color-line)] bg-white/70 p-2 text-xs">
            <div className="mb-1 font-medium">Diff</div>
            {diffs.map((part, i) => (
              <span
                key={i}
                className={
                  part.added
                    ? "bg-emerald-100 text-emerald-950"
                    : part.removed
                      ? "bg-red-100 text-red-950 line-through"
                      : ""
                }
              >
                {part.value}
              </span>
            ))}
          </div>

          <div className="max-h-40 space-y-1 overflow-auto">
            <div className="text-xs font-medium">Absätze (Auswahl für Teilübernahme)</div>
            {paragraphs.map((p, i) => (
              <label key={i} className="flex gap-2 rounded bg-white/60 px-2 py-1 text-xs">
                <input
                  type="checkbox"
                  checked={selected.has(i)}
                  onChange={(e) => {
                    const next = new Set(selected);
                    if (e.target.checked) next.add(i);
                    else next.delete(i);
                    setSelected(next);
                  }}
                />
                <span className="min-w-0 flex-1 whitespace-pre-wrap">{p}</span>
              </label>
            ))}
          </div>

          {suggestion && suggestion.status === "open" && (
            <div className="flex flex-wrap gap-1">
              <button
                className="rounded bg-[var(--color-accent)] px-2 py-1 text-xs text-white"
                onClick={async () => {
                  await api.acceptSuggestion(projectId, suggestion.id);
                  onApplied();
                  setSuggestion({ ...suggestion, status: "accepted" });
                }}
              >
                Übernehmen
              </button>
              <button
                className="rounded border border-[var(--color-line)] px-2 py-1 text-xs"
                disabled={selected.size === 0}
                onClick={async () => {
                  const paras = paragraphs.filter((_, i) => selected.has(i));
                  await api.mergeParagraphs(projectId, suggestion.id, paras);
                  onApplied();
                  setSuggestion({ ...suggestion, status: "merged" });
                }}
              >
                Markierte Absätze
              </button>
              <button
                className="rounded border border-[var(--color-line)] px-2 py-1 text-xs"
                onClick={async () => {
                  await api.rejectSuggestion(projectId, suggestion.id);
                  setSuggestion({ ...suggestion, status: "rejected" });
                }}
              >
                Verwerfen
              </button>
            </div>
          )}

          {suggestion && suggestion.status === "open" && suggestion.action !== "critique" && (
            <div className="space-y-1">
              <textarea
                className="w-full rounded border border-[var(--color-line)] bg-white p-2 text-xs"
                rows={2}
                placeholder="Kritik zum Nachschärfen…"
                value={critique}
                onChange={(e) => setCritique(e.target.value)}
              />
              <button
                className="w-full rounded border border-[var(--color-line)] px-2 py-1 text-xs"
                disabled={!critique.trim() || busy}
                onClick={async () => {
                  setBusy(true);
                  try {
                    const refined = await api.refineSuggestion(
                      projectId,
                      suggestion.id,
                      critique,
                      profileId || undefined,
                    );
                    setSuggestion(refined);
                    setCritique("");
                  } catch (e) {
                    setError(String(e));
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                Nachschärfen
              </button>
            </div>
          )}

          {suggestion && (
            <p className="text-[10px] text-[#6b6254]">
              {suggestion.model} · {suggestion.tokens_in}/{suggestion.tokens_out} Tok ·{" "}
              {suggestion.latency_ms} ms · status {suggestion.status}
            </p>
          )}
        </>
      )}
    </div>
  );
}
