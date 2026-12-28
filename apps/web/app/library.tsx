"use client";

import { useState, useRef, useEffect, type ChangeEvent } from "react";
import {
  ArrowLeft,
  Check,
  ChevronRight,
  CloudUpload,
  FileText,
  FileUp,
  History,
  LibraryBig,
  LoaderCircle,
  RotateCcw,
  Search,
  Trash2,
  X,
  BookOpen,
  FileDown,
  ExternalLink,
} from "lucide-react";
import {
  api,
  describe,
  formattedSize,
  excerpt,
  type Ref,
  type Source,
  type Version,
  type Page,
} from "./client";
import { Button, IconButton, Modal } from "./ui";

export const pending = (doc: Source) =>
  !["ready", "failed", "cancelled"].includes(doc.status);

export function FileIcon({ format }: { format: string }) {
  return (
    <span className={"file-icon " + format}>
      <FileText strokeWidth={1.5} />
      <span>{format || "file"}</span>
    </span>
  );
}

export function Scope({
  docs,
  selection,
  select,
  close,
}: {
  docs: Source[];
  selection: string[] | null;
  select: (ids: string[] | null) => void;
  close: () => void;
}) {
  const [picked, setPicked] = useState<string[] | null>(
    selection?.filter((id) =>
      docs.some((d) => d.id === id && d.active_version_id),
    ) ?? null,
  );
  const [search, setSearch] = useState("");
  return (
    <Modal title="Choose sources" close={close}>
      <p>Set which documents can be used for this chat.</p>
      <div className="find">
        <Search />
        <input
          type="search"
          placeholder="Find a document"
          aria-label="Filter sources"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>
      <button
        className="pick"
        aria-pressed={picked === null}
        onClick={() => setPicked(null)}
      >
        <LibraryBig /> Entire library {picked === null && <Check />}
      </button>
      <div className="pick-list">
        {docs
          .filter((d) => d.title.toLowerCase().includes(search.toLowerCase()))
          .map((d) => (
            <button
              key={d.id}
              className="pick"
              aria-pressed={picked?.includes(d.id) ?? false}
              disabled={!d.active_version_id}
              onClick={() =>
                setPicked((current) =>
                  current?.includes(d.id)
                    ? current.filter((x) => x !== d.id)
                    : [...(current ?? []), d.id],
                )
              }
            >
              <FileIcon format={d.format} />
              <span>{d.title}</span>
              {picked?.includes(d.id) && <Check />}
            </button>
          ))}
      </div>
      <div className="buttons">
        <Button variant="bare" onClick={close}>
          Cancel
        </Button>
        <Button
          disabled={picked?.length === 0}
          onClick={() => {
            select(picked);
            close();
          }}
        >
          Apply selection
        </Button>
      </div>
    </Modal>
  );
}

type Props = {
  docs: Source[];
  upload: (files: File[], replace?: string) => Promise<void>;
  busy: boolean;
  refresh: () => Promise<void>;
  notify: (message: string) => void;
  chat: (id: string) => void;
  preview: (ref: Ref) => void;
};
export function Library({
  docs,
  upload,
  busy,
  refresh,
  notify,
  chat,
  preview,
}: Props) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("All");
  const [detail, setDetail] = useState<Source>();
  const [versions, setVersions] = useState<Version[]>([]);
  const [confirm, setConfirm] = useState<Source>();
  const [drag, setDrag] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const replacement = useRef<string | undefined>(undefined);
  function browse(id?: string) {
    replacement.current = id;
    input.current?.click();
  }
  function files(e: ChangeEvent<HTMLInputElement>) {
    const selected = Array.from(e.target.files ?? []);
    e.target.value = "";
    if (selected.length) void upload(selected, replacement.current);
  }
  async function run(path: string, method = "POST") {
    try {
      await api(path, method);
      setConfirm(undefined);
      await refresh();
    } catch (e) {
      notify(describe(e));
    }
  }
  async function history(doc: Source) {
    try {
      const result = await api<Page<Version>>(
        "documents/" + doc.id + "/versions",
      );
      setVersions(result.items);
      setDetail(doc);
    } catch (e) {
      notify(describe(e));
    }
  }
  const results = docs.filter(
    (doc) =>
      doc.title.toLowerCase().includes(query.toLowerCase()) &&
      (filter === "All" ||
        (filter === "Processing"
          ? pending(doc)
          : doc.status === filter.toLowerCase())),
  );
  return (
    <div className="scroll">
      <div className="content library">
        <header className="section-heading">
          <div>
            <h1>Library</h1>
            <p>
              {docs.length} document{docs.length === 1 ? "" : "s"} ·{" "}
              {docs.filter((d) => d.active_version_id).length} searchable
            </p>
          </div>
          <Button busy={busy} onClick={() => browse()}>
            <FileUp />
            Upload files
          </Button>
        </header>
        <input
          ref={input}
          type="file"
          hidden
          multiple
          accept=".pdf,.txt,.docx,.md"
          onChange={files}
          aria-label="Upload documents"
        />
        <button
          className={"drop" + (drag ? " drag" : "")}
          disabled={busy}
          onDragOver={(e) => {
            e.preventDefault();
            setDrag(true);
          }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDrag(false);
            void upload(Array.from(e.dataTransfer.files));
          }}
          onClick={() => browse()}
        >
          <CloudUpload />
          <strong>
            {busy ? "Uploading…" : "Drop documents here or browse"}
          </strong>
          <span>PDF, DOCX, Markdown or TXT · Up to 50 MB each</span>
        </button>
        <div className="filters">
          <div className="find">
            <Search />
            <input
              aria-label="Search library"
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search your documents"
            />
          </div>
          <select
            aria-label="Filter by status"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          >
            {["All", "Ready", "Processing", "Failed", "Cancelled"].map((f) => (
              <option key={f}>{f}</option>
            ))}
          </select>
        </div>
        <div className="doc-table">
          {!results.length && (
            <p className="empty">
              {docs.length
                ? "No matches. Try a different search or filter."
                : "Your uploads will appear here."}
            </p>
          )}
          {results.map((d) => (
            <div className="doc-row" key={d.id}>
              <FileIcon format={d.format} />
              <div className="doc-name">
                <button title={d.title} onClick={() => void history(d)}>
                  {d.title}
                </button>
                <small>
                  {formattedSize(d.bytes)} · v{d.revision}{" "}
                  {d.active_version_id &&
                  d.active_version_id !== d.latest_version_id
                    ? " · Previous version active"
                    : ""}
                </small>
                {d.failure_code && (
                  <small className="warn">
                    {d.failure_code.replaceAll("_", " ")}
                  </small>
                )}
              </div>
              <span className={"state " + d.status}>
                {pending(d) && <LoaderCircle className="spin" />}
                {d.status} {pending(d) ? d.progress + "%" : ""}
              </span>
              <div className="doc-actions">
                {d.active_version_id && (
                  <Button variant="bare" onClick={() => chat(d.id)}>
                    Ask <ChevronRight />
                  </Button>
                )}
                {pending(d) && (
                  <IconButton
                    label="Cancel processing"
                    onClick={() =>
                      void run("ingestion-jobs/" + d.job_id + "/cancel")
                    }
                  >
                    <X />
                  </IconButton>
                )}
                {["failed", "cancelled"].includes(d.status) && d.job_id && (
                  <IconButton
                    label="Retry"
                    onClick={() =>
                      void run("ingestion-jobs/" + d.job_id + "/retry")
                    }
                  >
                    <RotateCcw />
                  </IconButton>
                )}
                <IconButton
                  label="Version history"
                  onClick={() => void history(d)}
                >
                  <History />
                </IconButton>
                <IconButton
                  label="Replace file"
                  disabled={pending(d)}
                  onClick={() => browse(d.id)}
                >
                  <FileUp />
                </IconButton>
                <IconButton
                  label="Delete document"
                  onClick={() => setConfirm(d)}
                >
                  <Trash2 />
                </IconButton>
              </div>
            </div>
          ))}
        </div>
        {detail && (
          <Modal title="Version history" close={() => setDetail(undefined)}>
            <p className="break">{detail.title}</p>
            {versions.map((v) => (
              <button
                key={v.id}
                className="pick"
                disabled={v.status !== "ready"}
                onClick={() => {
                  setDetail(undefined);
                  preview({
                    number: 0,
                    filename: v.filename,
                    document_id: detail.id,
                    version_id: v.id,
                    revision: v.revision,
                    format: v.format,
                    available: true,
                    quote: "",
                    start_offset: 0,
                    end_offset: 0,
                  });
                }}
              >
                <FileIcon format={v.format} />
                <span>
                  v{v.revision} · {v.filename}
                  <small>
                    {new Date(v.created_at).toLocaleDateString()} ·{" "}
                    {v.id === detail.active_version_id ? "Active" : v.status}
                  </small>
                </span>
                <ChevronRight />
              </button>
            ))}
          </Modal>
        )}
        {confirm && (
          <Modal
            title="Delete this document?"
            close={() => setConfirm(undefined)}
          >
            <p className="break">
              All versions of <strong>{confirm.title}</strong> will be
              permanently removed. Saved replies keep their text, but these
              citations will stop opening.
            </p>
            <div className="buttons">
              <Button variant="bare" onClick={() => setConfirm(undefined)}>
                Cancel
              </Button>
              <Button
                variant="danger"
                onClick={() => void run("documents/" + confirm.id, "DELETE")}
              >
                Delete permanently
              </Button>
            </div>
          </Modal>
        )}
      </div>
    </div>
  );
}

function TextBlocks({ text }: { text: string }) {
  return text.split(/^(#{1,6}[ \t]+[^\n]+)\n?/gm).map((part, index) => {
    if (index % 2 === 0) return part;
    const name = part.replace(/^#+\s+/, "");
    return part.startsWith("##") ? (
      <h3 key={index}>{name}</h3>
    ) : (
      <h2 key={index}>{name}</h2>
    );
  });
}

export function Evidence({
  source,
  close,
  inline,
}: {
  source: Ref;
  close: () => void;
  inline: boolean;
}) {
  const [view, setView] = useState<"text" | "pdf">(
    source.format === "pdf" ? "pdf" : "text",
  );
  const [body, setBody] = useState("");
  const [error, setError] = useState("");
  const mark = useRef<HTMLElement>(null);
  const path =
    "documents/" +
    source.document_id +
    "/versions/" +
    source.version_id +
    "/content";
  useEffect(() => {
    let active = true;
    api<{ text: string }>(path + "?preview=true")
      .then((data) => {
        if (active) setBody(data.text);
      })
      .catch((err) => {
        if (active) setError(describe(err));
      });
    return () => {
      active = false;
    };
  }, [path]);
  useEffect(() => {
    if (body && view === "text")
      mark.current?.scrollIntoView({ block: "center" });
  }, [body, view, source]);
  const split = excerpt(body, source.start_offset, source.end_offset);
  return (
    <div className="preview">
      <header className="row">
        <span>
          <BookOpen /> {source.number ? "Source " + source.number : "Document"}
        </span>
        <IconButton label="Close source" onClick={close} autoFocus={inline}>
          <X />
        </IconButton>
      </header>
      <div className="doc-row">
        <FileIcon format={source.format} />
        <div className="doc-name">
          <strong>{source.filename}</strong>
          <small>
            Version {source.revision}
            {source.page ? " · Page " + source.page : ""}
            {source.section ? " · " + source.section : ""}
          </small>
        </div>
        <a
          target="_blank"
          rel="noreferrer"
          className="icon-btn"
          aria-label="Open original"
          href={"/api/v1/" + path}
        >
          {source.format === "pdf" ? <ExternalLink /> : <FileDown />}
        </a>
      </div>
      {source.format === "pdf" && (
        <Button
          variant="bare"
          onClick={() => setView(view === "pdf" ? "text" : "pdf")}
        >
          <ArrowLeft />
          {view === "pdf" ? "Show extracted text" : "Show PDF"}
        </Button>
      )}
      {error ? (
        <p className="warn">{error}</p>
      ) : view === "pdf" ? (
        <>
          {source.quote && (
            <blockquote>
              <mark>{source.quote}</mark>
            </blockquote>
          )}
          <iframe
            title="Original PDF"
            src={"/api/v1/" + path + "#page=" + (source.page ?? 1)}
          />
        </>
      ) : (
        <div className="reader" tabIndex={0}>
          {body ? (
            <>
              <TextBlocks text={split.before} />
              <mark ref={mark}>{split.quote}</mark>
              <TextBlocks text={split.after} />
            </>
          ) : (
            "Opening document…"
          )}
        </div>
      )}
    </div>
  );
}
