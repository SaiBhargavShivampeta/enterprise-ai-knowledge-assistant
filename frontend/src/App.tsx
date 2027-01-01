import { useEffect, useRef, useState } from "react";
import {
  BookOpen,
  Library,
  ShieldCheck,
  ArrowUp,
  Plus,
  LogOut,
  FileText,
  Layers3,
  Square,
  X,
  Trash2,
} from "lucide-react";
type Session = { login: string; role: string; tenant: string; token: string };
type Doc = {
  id: string;
  filename: string;
  owner: string;
  state: string;
  pages: number;
};
type Source = {
  source_id: string;
  document_id: string;
  source_file: string;
  page: number;
  preview: string;
};
type Turn = {
  mode?: "extract" | "synthesis" | "abstain";
  fallback?: string;
  model?: string;
  id: string;
  question: string;
  answer: string;
  sources: Source[];
  done?: boolean;
  error?: boolean;
};
type Audit = { actor: string; action: string; happened: number };
type JobNotice = Pick<Doc, "filename" | "id">;

function jobStatus(job: JobNotice, docs: Doc[]) {
  const state = docs.find((doc) => doc.id === job.id)?.state;
  switch (state) {
    case "ready":
      return job.filename + " is ready to ask about.";
    case "failed":
      return "Indexing failed for " + job.filename + ". Retry in Library.";
    case "invalid":
      return (
        job.filename + " couldn't be indexed. Check the PDF for readable text."
      );
    case "processing":
    case "inline":
      return "Indexing " + job.filename + "…";
    case "queued":
      return "Queued " + job.filename + " · Track progress in Library";
    default:
      return "Checking status for " + job.filename + "…";
  }
}
const json = (data: unknown, method = "POST") => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(data),
});
async function api(path: string, init: RequestInit = {}, token = "") {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", "Bearer " + token);
  const res = await fetch("/api/" + path, { ...init, headers });
  if (!res.ok)
    throw Error(
      (await res.json().catch(() => null))?.detail || "Service unavailable",
    );
  return res;
}
export default function App() {
  const [session, set] = useState<Session>();
  const [error, fail] = useState("");
  if (session)
    return <Workspace session={session} exit={() => set(undefined)} />;
  return (
    <main className="login">
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const data = Object.fromEntries(new FormData(e.currentTarget));
          try {
            set(await (await api("login", json(data))).json());
            fail("");
          } catch (err) {
            fail(String(err));
          }
        }}
      >
        <div className="brand">
          <Layers3 /> Folio
        </div>
        <h1>Sign in to your workspace</h1>
        <label>
          Username
          <input name="login" autoComplete="username" required />
        </label>
        <label>
          Password
          <input
            name="password"
            type="password"
            autoComplete="current-password"
            required
          />
        </label>
        <button className="primary">Sign in</button>
        <p role="alert">{error}</p>
      </form>
    </main>
  );
}
function Workspace({ session, exit }: { session: Session; exit: () => void }) {
  const [docs, setDocs] = useState<Doc[]>([]);
  const [view, show] = useState("Ask");
  const [turns, update] = useState<Turn[]>([]);
  const [notice, notify] = useState<string | JobNotice>("");
  const [filter, search] = useState("");
  const [mode, setMode] = useState("synthesis");
  const [scope, select] = useState<string[]>([]);
  const [busy, wait] = useState(false);
  const [events, record] = useState<Audit[]>([]);
  const [source, open] = useState<{
    title: string;
    text: string[];
    quote: string;
  }>();
  const dialog = useRef<HTMLDialogElement>(null);
  const controller = useRef<AbortController | null>(null);
  const call = (path: string, init?: RequestInit) =>
    api(path, init, session.token);
  useEffect(() => {
    let active = true;
    let timer: number;
    async function refresh() {
      try {
        const data = await (await api("documents", {}, session.token)).json();
        if (active) setDocs(data.documents);
      } catch (err) {
        if (active) {
          notify(String(err));
          setDocs([]);
          update([]);
          open(undefined);
        }
      }
      if (active) timer = window.setTimeout(refresh, 3000);
    }
    void refresh();
    return () => {
      active = false;
      clearTimeout(timer);
      controller.current?.abort();
    };
  }, [session.token]);
  async function change(
    path: string,
    init: RequestInit,
    message: string | JobNotice,
  ) {
    try {
      const response = await call(path, init);
      if (typeof message === "string") notify(message);
      else notify({ ...message, id: message.id || (await response.json()).id });
      setDocs((await (await call("documents")).json()).documents);
    } catch (err) {
      notify(String(err));
    }
  }
  async function preview(s: Source) {
    try {
      const data = await (
        await call("library/" + s.document_id + "/pages/" + s.page)
      ).json();
      open({
        title: s.source_file + " · Page " + (s.page + 1),
        text: data.passages,
        quote: s.preview,
      });
      dialog.current?.showModal();
    } catch (err) {
      notify(String(err));
    }
  }
  async function ask(question: string) {
    if (!question || controller.current) return;
    const id = crypto.randomUUID();
    const abort = new AbortController();
    controller.current = abort;
    wait(true);
    const patch = (fields: Partial<Turn>) =>
      update((items) =>
        items.map((t) => (t.id === id ? { ...t, ...fields } : t)),
      );
    const history = turns
      .filter((t) => t.done)
      .slice(-3)
      .flatMap((t) => [
        { role: "user", content: t.question },
        { role: "assistant", content: t.answer },
      ]);
    update((items) => [...items, { id, question, answer: "", sources: [] }]);
    try {
      const res = await call("chat/stream", {
        ...json({ question, history, document_ids: scope, answer_mode: mode }),
        signal: abort.signal,
      });
      const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = "",
        answer = "",
        done = false;
      while (!done) {
        const chunk = await reader.read();
        if (chunk.done) throw Error("Response interrupted");
        buffer = (buffer + chunk.value).replace(/\r\n/g, "\n");
        let split;
        while ((split = buffer.indexOf("\n\n")) >= 0) {
          const frame = buffer.slice(0, split);
          buffer = buffer.slice(split + 2);
          const lines = frame.split("\n");
          const event = lines[0].slice(6).trim();
          const data = JSON.parse(
            lines
              .filter((l) => l.startsWith("data:"))
              .map((l) => l.slice(5))
              .join("\n"),
          );
          if (event === "token") {
            answer += data.text;
            patch({ answer });
          }
          if (event === "error") throw Error(data.message);
          if (event === "done") {
            patch({
              mode: data.answer_mode,
              model: data.model,
              fallback: data.fallback_reason,
              answer: data.answer,
              sources: data.sources,
              done: true,
            });
            done = true;
            break;
          }
        }
      }
      await reader.cancel();
    } catch (err) {
      patch({
        error: true,
        answer: abort.signal.aborted ? "Stopped" : String(err),
        sources: [],
      });
    } finally {
      controller.current = null;
      wait(false);
    }
  }
  const ready = docs.filter((d) => d.state === "ready");
  const admin = ["operator", "steward"].includes(session.role);
  return (
    <div className="shell">
      <aside>
        <div className="brand">
          <Layers3 /> Folio
        </div>
        <nav>
          {["Ask", "Library", ...(admin ? ["Activity"] : [])].map((name, i) => (
            <button
              key={name}
              aria-current={view === name ? "page" : undefined}
              onClick={async () => {
                show(name);
                if (i === 2)
                  try {
                    record(await (await call("admin/events")).json());
                  } catch (err) {
                    notify(String(err));
                  }
              }}
            >
              {[<BookOpen />, <Library />, <ShieldCheck />][i]}
              {name}
            </button>
          ))}
        </nav>
        <div className="account">
          <span>
            {session.login}
            <small>{session.role}</small>
          </span>
          <button
            title="Sign out"
            onClick={async () => {
              try {
                await call("logout", { method: "POST", body: "" });
              } finally {
                exit();
              }
            }}
          >
            <LogOut />
          </button>
        </div>
      </aside>
      <main>
        <header>
          <strong>{session.tenant}</strong>
          <span>{ready.length} ready</span>
          {["steward", "contributor"].includes(session.role) && (
            <label className="primary">
              <Plus /> Add PDF
              <input
                aria-label="Upload PDF"
                type="file"
                accept=".pdf"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (!file) return;
                  const body = new FormData();
                  body.append("file", file);
                  e.target.value = "";
                  void change(
                    "upload?background=true",
                    { method: "POST", body },
                    { filename: file.name, id: "" },
                  );
                }}
              />
            </label>
          )}
        </header>
        {notice && (
          <div role="status">
            {typeof notice === "string" ? notice : jobStatus(notice, docs)}
            <button title="Dismiss" onClick={() => notify("")}>
              <X />
            </button>
          </div>
        )}
        <section>
          {view === "Ask" ? (
            <>
              {!turns.length && (
                <div className="intro">
                  <small>RESEARCH WORKSPACE</small>
                  <h1>
                    What would you like
                    <br />
                    to find?
                  </h1>
                  <p>
                    Ask across your library or choose specific documents. Open a
                    citation to check the original passage.
                  </p>
                </div>
              )}
              {turns.map((t) => (
                <article key={t.id}>
                  <h2>{t.question}</h2>
                  {t.mode && (
                    <small className="answer-mode">
                      {t.mode === "synthesis"
                        ? "Local synthesis · " + t.model
                        : t.mode === "abstain"
                          ? "Insufficient evidence"
                          : t.fallback
                            ? "Extractive fallback · " +
                              ({
                                offline: "Ollama unavailable",
                                unchanged: "Original wording retained",
                                busy: "Model in use",
                                length: "Evidence too long",
                                verification: "Draft did not pass checks",
                              }[t.fallback] || "Model unavailable")
                            : "Extractive · Source text"}
                    </small>
                  )}
                  <div className="answer-copy">
                    {(t.answer || "Searching your documents…")
                      .split(/\n+/)
                      .map((line, n) => {
                        if (line === "Overview" || line === "Key points")
                          return <h3 key={n}>{line}</h3>;
                        return (
                          <p key={n}>
                            {line
                              .split(/(\[S\d+\])/g)
                              .map((part, i, pieces) => {
                                const citation = t.sources.find(
                                  (s) => part === "[" + s.source_id + "]",
                                );
                                if (!citation) {
                                  const next = pieces[i + 1];
                                  return next &&
                                    t.sources.some(
                                      (s) => next === "[" + s.source_id + "]",
                                    )
                                    ? part.trimEnd() + "\u00a0"
                                    : part;
                                }
                                const label =
                                  "View " +
                                  citation.source_file +
                                  " page " +
                                  (citation.page + 1);
                                return (
                                  <button
                                    key={i}
                                    className="cite"
                                    aria-label={part + " " + label}
                                    title={label}
                                    onClick={() => preview(citation)}
                                  >
                                    {part}
                                  </button>
                                );
                              })}
                          </p>
                        );
                      })}
                  </div>
                  {t.sources.length > 0 && (
                    <div
                      className="citations"
                      role="group"
                      aria-label="Sources"
                    >
                      {t.sources.map((s) => (
                        <button
                          className="chip"
                          key={s.source_id}
                          onClick={() => preview(s)}
                        >
                          <strong>[{s.source_id}]</strong>
                          <span>
                            {s.source_file} · p. {s.page + 1}
                          </span>
                        </button>
                      ))}
                    </div>
                  )}
                  {t.error && (
                    <button onClick={() => ask(t.question)}>Retry</button>
                  )}
                </article>
              ))}
              <label className="mode-picker">
                Answer mode
                <select
                  value={mode}
                  disabled={busy}
                  onChange={(e) => setMode(e.target.value)}
                >
                  <option value="synthesis">Local synthesis · Qwen</option>
                  <option value="extract">Extractive · Fast</option>
                </select>
              </label>
              <form
                className="composer"
                onSubmit={(e) => {
                  e.preventDefault();
                  const q = String(
                    new FormData(e.currentTarget).get("q"),
                  ).trim();
                  e.currentTarget.reset();
                  void ask(q);
                }}
              >
                <input
                  name="q"
                  aria-label="Question"
                  maxLength={1200}
                  placeholder="Ask about your documents…"
                  disabled={busy}
                />
                {busy ? (
                  <button
                    type="button"
                    className="primary"
                    title="Stop"
                    onClick={() => controller.current?.abort()}
                  >
                    <Square />
                  </button>
                ) : (
                  <button className="primary" title="Send">
                    <ArrowUp />
                  </button>
                )}
              </form>
              <button className="scope" onClick={() => show("Library")}>
                <Library />
                {scope.length
                  ? scope.length + " selected"
                  : "All accessible documents"}
              </button>
            </>
          ) : view === "Library" ? (
            <>
              <h1>Knowledge library</h1>
              <input
                aria-label="Search library"
                placeholder="Filter by filename"
                value={filter}
                onChange={(e) => search(e.target.value)}
              />
              <p>Select documents to focus your next question.</p>
              {docs
                .filter((d) =>
                  d.filename.toLowerCase().includes(filter.toLowerCase()),
                )
                .map((d) => (
                  <article key={d.id}>
                    <div className="row">
                      <input
                        type="checkbox"
                        aria-label={"Select " + d.filename}
                        checked={scope.includes(d.id)}
                        disabled={d.state !== "ready"}
                        onChange={() =>
                          select(
                            scope.includes(d.id)
                              ? scope.filter((v) => v !== d.id)
                              : [...scope, d.id],
                          )
                        }
                      />
                      <FileText />
                      <strong>{d.filename}</strong>
                      {session.login === d.owner && (
                        <button
                          title="Delete"
                          disabled={busy}
                          onClick={() => {
                            if (
                              confirm(
                                "Delete " +
                                  d.filename +
                                  " and its searchable passages?",
                              )
                            ) {
                              update([]);
                              select([]);
                              void change(
                                "documents/" + encodeURIComponent(d.filename),
                                { method: "DELETE" },
                                "Document deleted",
                              );
                            }
                          }}
                        >
                          <Trash2 />
                        </button>
                      )}
                    </div>
                    <small>
                      {d.owner} · {d.pages} pages · {d.state}
                    </small>
                    {d.state === "failed" && (
                      <button
                        onClick={() =>
                          change(
                            "library/" + d.id + "/retry",
                            { method: "POST", body: "" },
                            { filename: d.filename, id: d.id },
                          )
                        }
                      >
                        Retry
                      </button>
                    )}
                    {session.role === "steward" &&
                      session.login === d.owner && (
                        <div className="row">
                          {["Grant", "Revoke"].map((label) => (
                            <button
                              key={label}
                              onClick={() => {
                                const login = prompt(
                                  label + " access for username",
                                );
                                if (login)
                                  void change(
                                    "library/" + d.id + "/access",
                                    json(
                                      { login, allow: label === "Grant" },
                                      "PUT",
                                    ),
                                    "Permissions updated",
                                  );
                              }}
                            >
                              {label}
                            </button>
                          ))}
                        </div>
                      )}
                  </article>
                ))}
            </>
          ) : (
            <>
              <h1>Workspace activity</h1>
              {events.map((event, i) => (
                <article key={i}>
                  {event.actor} · {event.action}
                  <small>
                    {new Date(event.happened * 1000).toLocaleString()}
                  </small>
                </article>
              ))}
            </>
          )}
        </section>
      </main>
      <dialog ref={dialog}>
        <button title="Close" onClick={() => dialog.current?.close()}>
          <X />
        </button>
        <h2>{source?.title}</h2>
        {source?.text.map((t, i) => (
          <p key={i}>
            {source.quote && t.includes(source.quote) ? (
              <>
                {t.slice(0, t.indexOf(source.quote))}
                <mark>{source.quote}</mark>
                {t.slice(t.indexOf(source.quote) + source.quote.length)}
              </>
            ) : (
              t
            )}
          </p>
        ))}
      </dialog>
    </div>
  );
}
