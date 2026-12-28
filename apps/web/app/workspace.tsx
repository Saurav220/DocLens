"use client";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import {
  ArrowUp,
  ArrowUpRight,
  ArrowRight,
  BookOpen,
  ChevronDown,
  Cloud,
  CircleDashed,
  FileUp,
  LibraryBig,
  LoaderCircle,
  LockKeyhole,
  Menu,
  Paperclip,
  PanelLeftOpen,
  Square,
  TriangleAlert,
  X,
  Files,
  MessageSquarePlus,
} from "lucide-react";
import {
  all,
  api,
  describe,
  sampleName,
  sampleText,
  suggestions,
  type Page,
  type User,
  type Source,
  type Ref,
  type Upload,
} from "./client";
import { Button, IconButton, Modal, Peaks } from "./ui";
import { Library, Scope, Evidence, pending, FileIcon } from "./library";
import { Reply } from "./reply";
import { Settings } from "./settings";
import { Sidebar, type View } from "./sidebar";
import { Dashboard } from "./dashboard";
import { useThread } from "./thread";

type Props = { user: User; onChange: (u: User) => void; exit: () => void };
export default function Workspace({ user, onChange, exit }: Props) {
  const [docs, setDocs] = useState<Source[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [view, viewAs] = useState<View>("Chat");
  const [collapsed, collapse] = useState(false);
  const [mobile, setMobile] = useState(false);
  const [drawer, navigate] = useState(false);
  const [settings, showSettings] = useState(false);
  const [scope, showScope] = useState(false);
  const [source, preview] = useState<Ref>();
  const sourceOrigin = useRef<HTMLElement | null>(null);
  function openSource(next: Ref) {
    const current = document.activeElement;
    sourceOrigin.current = current instanceof HTMLElement ? current : null;
    preview(next);
  }
  function closeSource() {
    preview(undefined);
    if (!mobile && sourceOrigin.current?.isConnected) {
      sourceOrigin.current.focus({ preventScroll: true });
    }
  }
  const [notice, show] = useState("");
  const [busy, setBusy] = useState(false);
  const [issues, report] = useState<Upload[]>([]);
  const uploadInput = useRef<HTMLInputElement>(null);
  const question = useRef<HTMLTextAreaElement>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const notify = useCallback((s: string) => show(s), []);
  const thread = useThread(user.inference === "cloud", notify);
  const { items, selection, temporary, current, review } = thread;
  const jobs = docs.filter(pending);
  const tracked = jobs
    .slice(0, 2)
    .map((d) => d.job_id)
    .join(",");
  const ready = docs.filter((d) => d.active_version_id);
  const selected =
    selection === null ? ready : ready.filter((d) => selection.includes(d.id));
  const sample = docs.find((d) => d.title === sampleName);
  const stale =
    current?.unavailable ||
    selection?.some((id) => loaded && !docs.some((d) => d.id === id));
  const target = stale
    ? "Choose sources"
    : selection === null
      ? "Entire library"
      : selected.length === 1
        ? selected[0].title
        : selection.length + " selected";
  const canSend = !stale && selected.length > 0 && !thread.sending;
  const refresh = useCallback(async () => {
    const data = await all<Source>("documents");
    setDocs(data);
    setLoaded(true);
    preview((old) =>
      old && data.some((d) => d.id === old.document_id) ? old : undefined,
    );
  }, []);
  useEffect(() => {
    const onFocus = () => {
      void refresh().catch((e) => notify(describe(e)));
    };
    onFocus();
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [refresh, notify]);
  useEffect(() => {
    const media = matchMedia("(max-width: 920px)");
    const changed = () => {
      setMobile(media.matches);
      navigate(false);
    };
    changed();
    media.addEventListener("change", changed);
    return () => media.removeEventListener("change", changed);
  }, []);
  useEffect(() => {
    if (!tracked) return;
    const sync = () => void refresh().catch((e) => notify(describe(e)));
    const streams = tracked.split(",").map((id) => {
      const s = new EventSource("/api/v1/ingestion-jobs/" + id + "/events");
      s.addEventListener("progress", (e) => {
        const step = JSON.parse(e.data);
        if (["ready", "cancelled", "failed"].includes(step.stage)) {
          s.close();
          sync();
        } else
          setDocs((rows) =>
            rows.map((d) =>
              d.job_id === id
                ? { ...d, status: step.stage, progress: step.progress }
                : d,
            ),
          );
      });
      s.addEventListener("unavailable", () => {
        s.close();
        sync();
      });
      return s;
    });
    const timer = window.setInterval(sync, 3000);
    return () => {
      streams.forEach((s) => s.close());
      window.clearInterval(timer);
    };
  }, [tracked, refresh, notify]);
  useEffect(() => {
    if (notice) {
      const timer = window.setTimeout(() => show(""), 4400);
      return () => window.clearTimeout(timer);
    }
  }, [notice]);
  const tail = items.at(-1);
  useEffect(() => {
    if (view === "Chat")
      bottom.current?.scrollIntoView({ behavior: "instant" });
  }, [view, tail]);
  useEffect(() => {
    const box = question.current;
    if (box) {
      box.style.height = "auto";
      box.style.height = box.scrollHeight + "px";
    }
  }, [thread.input, view]);
  function go(next: View) {
    show("");
    navigate(false);
    viewAs(next);
    preview(undefined);
    void refresh().catch((e) => notify(describe(e)));
  }
  async function upload(files: File[], replace?: string) {
    if (busy || !files.length) return;
    if (replace && files.length !== 1) {
      notify("Choose a single replacement file.");
      return;
    }
    const body = new FormData();
    for (const file of files) body.append(replace ? "file" : "files", file);
    setBusy(true);
    try {
      const result = await api<Page<Upload>>(
        replace ? "documents/" + replace + "/versions" : "documents",
        "POST",
        body,
        crypto.randomUUID(),
      );
      const problems = result.items.filter((i) => i.status !== "queued");
      report(problems);
      if (!problems.length)
        notify(replace ? "New version queued." : "Added to your library.");
      await refresh();
    } catch (error) {
      notify(describe(error));
    } finally {
      setBusy(false);
    }
  }
  function begin(id?: string) {
    thread.start(id ? [id] : null);
    go("Chat");
  }
  function submit(e: FormEvent) {
    e.preventDefault();
    if (canSend) thread.send();
  }
  const nav = (
    <Sidebar
      thread={thread}
      view={view}
      count={docs.length}
      email={user.email}
      go={go}
      settings={() => {
        navigate(false);
        showSettings(true);
      }}
      collapse={() => collapse(true)}
    />
  );
  const panel = source ? (
    <Evidence
      key={source.version_id + "-" + source.start_offset}
      source={source}
      inline={!mobile}
      close={closeSource}
    />
  ) : null;
  return (
    <div className={"workspace" + (source ? " with-source" : "")}>
      {!mobile && !collapsed && (
        <aside className="navigation desktop">{nav}</aside>
      )}
      {mobile && drawer && (
        <Modal title="Navigation" drawer="left" close={() => navigate(false)}>
          {nav}
        </Modal>
      )}
      <main className="main">
        <header className="top">
          <div className="row">
            <IconButton
              label="Open navigation"
              className="mobile"
              onClick={() => navigate(true)}
            >
              <Menu />
            </IconButton>
            {collapsed && (
              <IconButton
                label="Show sidebar"
                className="desktop"
                onClick={() => collapse(false)}
              >
                <PanelLeftOpen />
              </IconButton>
            )}
            <strong>
              {view !== "Chat"
                ? "DocLens"
                : temporary
                  ? "Temporary chat"
                  : (thread.history.find((chat) => chat.id === current?.id)
                      ?.title ??
                    current?.title ??
                    "New chat")}
            </strong>
          </div>
          {view === "Chat" ? (
            <Button
              variant="bare"
              className="temporary"
              disabled={thread.busy}
              aria-pressed={temporary}
              onClick={() => {
                thread.start(null, !temporary);
                preview(undefined);
              }}
            >
              <CircleDashed />
              {temporary ? "Leave temporary chat" : "Temporary"}
            </Button>
          ) : (
            <Button variant="bare" onClick={() => go("Chat")}>
              <ArrowRight />
              Back to chat
            </Button>
          )}
        </header>
        {view === "Library" ? (
          <Library
            docs={docs}
            upload={upload}
            busy={busy}
            refresh={refresh}
            notify={notify}
            chat={begin}
            preview={openSource}
          />
        ) : view === "Evaluation" ? (
          <Dashboard notify={notify} />
        ) : (
          <>
            <input
              type="file"
              multiple
              hidden
              ref={uploadInput}
              aria-label="Attach files to library"
              accept=".pdf,.txt,.docx,.md"
              onChange={(e) => {
                void upload(Array.from(e.target.files ?? []));
                e.target.value = "";
              }}
            />
            <div
              className="scroll transcript"
              role="region"
              aria-label="Conversation"
              tabIndex={0}
            >
              {!items.length ? (
                <div className="intro">
                  <div className="intro-heading">
                    <h1>
                      {temporary
                        ? "Temporary chat"
                        : selected.length
                          ? "What would you like to know?"
                          : "Ask your documents."}
                    </h1>
                    <p>
                      {temporary
                        ? "This chat stays out of history. Uploaded files still go to your library."
                        : selected.length
                          ? "Answers include links to the exact passages in your sources."
                          : "Add a document to get answers with verifiable citations."}
                    </p>
                  </div>
                  {!loaded ? (
                    <p role="status">
                      <LoaderCircle className="spin" />
                      Opening library…
                    </p>
                  ) : !docs.length ? (
                    <div className="start-options">
                      <button
                        disabled={busy}
                        className="start-upload"
                        onClick={() => uploadInput.current?.click()}
                      >
                        <FileUp />
                        <strong>Upload documents</strong>
                        <span>PDF, DOCX, Markdown or TXT</span>
                        <b>
                          Browse files <ArrowUpRight />
                        </b>
                      </button>
                      <button
                        disabled={busy}
                        className="start-sample"
                        onClick={() =>
                          void upload([
                            new File([sampleText], sampleName, {
                              type: "text/markdown",
                            }),
                          ])
                        }
                      >
                        <Peaks />
                        <span className="sample-info">
                          <strong>Alpine field guide</strong>
                          <span>Try a sample document</span>
                          <ArrowRight />
                        </span>
                      </button>
                    </div>
                  ) : sample?.active_version_id && selected.includes(sample) ? (
                    <div className="suggestions">
                      <div className="sample-header">
                        <BookOpen />
                        Alpine field guide
                      </div>
                      {suggestions.map((q) => (
                        <button
                          key={q}
                          disabled={!canSend}
                          onClick={() => thread.send(q)}
                        >
                          {q}
                          <ArrowUpRight />
                        </button>
                      ))}
                    </div>
                  ) : selected.length ? (
                    <div className="suggestions">
                      <div className="sample-header">
                        <Files />
                        {selection === null
                          ? "Recent documents"
                          : "Selected documents"}
                      </div>
                      {selected.slice(0, 3).map((d) => (
                        <button
                          key={d.id}
                          onClick={() => {
                            thread.scope([d.id]);
                            question.current?.focus();
                          }}
                        >
                          <FileIcon format={d.format} />
                          <span>{d.title}</span>
                          <MessageSquarePlus />
                        </button>
                      ))}
                    </div>
                  ) : (
                    <Button variant="outline" onClick={() => go("Library")}>
                      <LibraryBig />
                      View library
                    </Button>
                  )}
                </div>
              ) : (
                <div className="conversation">
                  {thread.cursor && (
                    <Button
                      variant="bare"
                      busy={thread.busy}
                      onClick={thread.older}
                    >
                      Load earlier messages
                    </Button>
                  )}
                  {items.map((m, i) =>
                    m.role === "user" ? (
                      <div key={m.id} className="question">
                        {m.content}
                      </div>
                    ) : (
                      <Reply
                        key={m.id}
                        message={
                          loaded
                            ? {
                                ...m,
                                citations: m.citations.map((c) =>
                                  c.available &&
                                  !docs.some((d) => d.id === c.document_id)
                                    ? { ...c, available: false }
                                    : c,
                                ),
                              }
                            : m
                        }
                        stage={thread.stage}
                        disabled={thread.sending || !!stale}
                        notify={notify}
                        preview={openSource}
                        regenerate={() =>
                          thread.send(
                            items.slice(0, i).findLast((x) => x.role === "user")
                              ?.content,
                            temporary ? undefined : m.id,
                          )
                        }
                      />
                    ),
                  )}
                  <div ref={bottom} />
                </div>
              )}
            </div>
            <div className="compose-wrap">
              {stale && (
                <div role="alert">
                  <button
                    className="scope-warning"
                    onClick={() => showScope(true)}
                  >
                    <TriangleAlert />A selected source was removed. Choose
                    sources to continue.
                  </button>
                </div>
              )}
              {jobs.length > 0 && (
                <button className="job-info" onClick={() => go("Library")}>
                  <LoaderCircle className="spin" />
                  <span>{jobs[0].title}</span> · {jobs[0].status}{" "}
                  {jobs[0].progress}%
                  {jobs.length > 1 ? " +" + (jobs.length - 1) : ""}
                  <ArrowUpRight />
                </button>
              )}
              <form className="composer" onSubmit={submit}>
                <div className="sr-only" aria-live="polite" aria-atomic="true">
                  {tail?.role === "assistant" && tail.status === "completed"
                    ? tail.content
                    : ""}
                </div>
                <textarea
                  ref={question}
                  rows={1}
                  maxLength={4000}
                  aria-label="Question"
                  placeholder="Ask a question about your documents…"
                  value={thread.input}
                  onChange={(e) => thread.write(e.target.value)}
                  onKeyDown={(e) => {
                    if (
                      e.key === "Enter" &&
                      !e.shiftKey &&
                      !e.nativeEvent.isComposing
                    ) {
                      e.preventDefault();
                      if (canSend) thread.send();
                    }
                  }}
                />
                <div className="row">
                  <IconButton
                    disabled={busy}
                    label="Upload to library"
                    onClick={() => uploadInput.current?.click()}
                  >
                    <Paperclip />
                  </IconButton>
                  <button
                    className="scope-picker"
                    type="button"
                    disabled={thread.sending}
                    onClick={() => showScope(true)}
                  >
                    <LibraryBig />
                    <span>{target}</span>
                    <ChevronDown />
                  </button>
                  {thread.pending ? (
                    <IconButton
                      className="send"
                      label="Stop answer"
                      onClick={() => void thread.stop()}
                    >
                      <Square fill="currentColor" />
                    </IconButton>
                  ) : (
                    <button
                      type="submit"
                      className="send"
                      aria-label={
                        user.inference === "cloud"
                          ? "Review question"
                          : "Send question"
                      }
                      disabled={!canSend || !thread.input.trim()}
                    >
                      {thread.busy ? (
                        <LoaderCircle className="spin" />
                      ) : (
                        <ArrowUp />
                      )}
                    </button>
                  )}
                </div>
              </form>
              <small>
                {user.inference === "cloud" ? (
                  <>
                    <Cloud />
                    Review before sharing with cloud
                  </>
                ) : (
                  <>
                    <LockKeyhole />
                    Local inference
                  </>
                )}
                <span>·</span>
                {temporary ? "History off" : "Check citations for accuracy"}
              </small>
            </div>
          </>
        )}
      </main>
      {source &&
        (mobile ? (
          <Modal title="Source preview" drawer="right" close={closeSource}>
            {panel}
          </Modal>
        ) : (
          <aside
            className="source-panel"
            aria-label="Source preview"
            onKeyDown={(event) => {
              if (event.key === "Escape") closeSource();
            }}
          >
            {panel}
          </aside>
        ))}
      {settings && (
        <Settings
          user={user}
          onChange={onChange}
          close={() => showSettings(false)}
          exit={exit}
        />
      )}
      {scope && (
        <Scope
          docs={docs}
          selection={selection}
          select={thread.scope}
          close={() => showScope(false)}
        />
      )}
      {review && (
        <Modal
          title="Review cloud request"
          close={() => thread.askConsent(undefined)}
          wide
        >
          <p>
            Send this question and the following passages to{" "}
            <strong>{review.provider}</strong> using {review.model}? The
            provider’s data policy and pricing will apply. DocLens may retry
            once if the reply cannot be verified. This approval expires in five
            minutes.
          </p>
          <pre className="packet" tabIndex={0}>
            {review.prompt}
          </pre>
          <div className="buttons">
            <Button
              variant="outline"
              disabled={thread.busy}
              onClick={() => thread.submitCloud(false)}
            >
              Keep local
            </Button>
            <Button busy={thread.busy} onClick={() => thread.submitCloud(true)}>
              <Cloud />
              Approve request
            </Button>
          </div>
        </Modal>
      )}
      {issues.length > 0 && (
        <Modal title="Upload details" close={() => report([])}>
          {issues.map((i, j) => (
            <p key={j} className="break">
              <strong>{i.filename}</strong> ·{" "}
              {i.status === "duplicate"
                ? "Already in your library. Reusing the existing document."
                : (i.reason?.replaceAll("_", " ") ?? i.status)}
            </p>
          ))}
          <div className="buttons">
            <Button onClick={() => report([])}>Done</Button>
          </div>
        </Modal>
      )}
      {notice && (
        <div className="toast" role="status">
          {notice}
          <button aria-label="Dismiss notification" onClick={() => show("")}>
            <X />
          </button>
        </div>
      )}
    </div>
  );
}
