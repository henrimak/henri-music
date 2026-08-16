import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, type ProjectSummary } from "../api/client";

export function ProjectListPage() {
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [title, setTitle] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function refresh() {
    setProjects(await api.listProjects());
  }

  useEffect(() => {
    refresh().catch((e) => setError(String(e)));
  }, []);

  async function onCreate(e: FormEvent) {
    e.preventDefault();
    if (!title.trim()) return;
    setBusy(true);
    try {
      const p = await api.createProject(title.trim());
      setTitle("");
      await refresh();
      window.location.href = `/p/${p.id}`;
    } catch (err) {
      setError(String(err));
    } finally {
      setBusy(false);
    }
  }

  async function onImport(file: File) {
    setBusy(true);
    try {
      const text = await file.text();
      const payload = JSON.parse(text);
      const p = await api.importJson(payload);
      await refresh();
      window.location.href = `/p/${p.id}`;
    } catch (err) {
      setError(String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto flex min-h-screen max-w-4xl flex-col px-6 py-16">
      <header className="mb-12">
        <p className="font-[family-name:var(--font-display)] text-5xl tracking-tight text-[var(--color-ink)]">
          Manuskript-Werkbank
        </p>
        <p className="mt-3 max-w-xl font-[family-name:var(--font-body)] text-lg text-[#5c5346]">
          Fünf Ebenen. Ein Kontext. Kein Textgenerator — eine Schreibumgebung mit optionaler KI.
        </p>
      </header>

      <form onSubmit={onCreate} className="mb-10 flex flex-wrap items-end gap-3">
        <label className="flex min-w-[16rem] flex-1 flex-col gap-1 text-sm">
          Neues Projekt
          <input
            className="rounded border border-[var(--color-line)] bg-white/70 px-3 py-2"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Arbeitstitel"
          />
        </label>
        <button
          type="submit"
          disabled={busy}
          className="rounded bg-[var(--color-accent)] px-4 py-2 text-white hover:opacity-90 disabled:opacity-50"
        >
          Anlegen
        </button>
        <label className="cursor-pointer rounded border border-[var(--color-line)] bg-white/60 px-4 py-2 text-sm">
          JSON importieren
          <input
            type="file"
            accept="application/json,.json"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) void onImport(f);
            }}
          />
        </label>
      </form>

      {error && <p className="mb-4 text-sm text-red-800">{error}</p>}

      <ul className="space-y-3">
        {projects.map((p) => (
          <li key={p.id}>
            <Link
              to={`/p/${p.id}`}
              className="block rounded-lg border border-[var(--color-line)] bg-white/55 px-5 py-4 transition hover:border-[var(--color-accent)] hover:bg-white/80"
            >
              <div className="font-[family-name:var(--font-display)] text-2xl">{p.title}</div>
              <div className="mt-1 text-sm text-[#6b6254]">
                {p.chapter_count} Kapitel · {p.wordcount.toLocaleString("de-DE")} Wörter
                {p.updated ? ` · ${new Date(p.updated).toLocaleString("de-DE")}` : ""}
              </div>
            </Link>
          </li>
        ))}
        {projects.length === 0 && (
          <li className="text-[#6b6254]">Noch keine Projekte. Lege das erste an.</li>
        )}
      </ul>
    </div>
  );
}
