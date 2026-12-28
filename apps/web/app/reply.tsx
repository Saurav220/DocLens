"use client";
import { useState } from "react";
import {
  Copy,
  Download,
  RotateCcw,
  ThumbsDown,
  ThumbsUp,
  ScanSearch,
  LoaderCircle,
  FileText,
  TriangleAlert,
} from "lucide-react";
import { api, describe, markdown, type Message, type Ref } from "./client";
import { Modal, Button, IconButton, Logo } from "./ui";

type Diagnostics = {
  query: string;
  pipeline: number;
  timings: Record<string, number>;
  usage: {
    model?: string;
    input_tokens?: number;
    output_tokens?: number;
    attempts: number;
  };
  candidates: {
    rank: number;
    filename: string;
    content: string;
    similarity: number;
    lexical_rank?: number;
    semantic_rank?: number;
    rrf: number;
    rerank_score?: number;
    page?: number;
  }[];
};
function Inspect({ data, close }: { data: Diagnostics; close: () => void }) {
  return (
    <Modal title="Retrieval details" close={close} wide>
      <div className="diagnostics">
        <p>
          Pipeline V{data.pipeline} · {data.usage.model ?? "No inference"} ·{" "}
          {data.usage.attempts} attempt{data.usage.attempts === 1 ? "" : "s"}
        </p>
        <h3>Search query</h3>
        <p className="break">{data.query}</p>
        <dl>
          {Object.entries(data.timings).map(([key, ms]) => (
            <div key={key}>
              <dt>{key.replace("_ms", "")}</dt>
              <dd>{Math.round(ms)} ms</dd>
            </div>
          ))}
          {data.usage.input_tokens != null && (
            <div>
              <dt>Tokens in / out</dt>
              <dd>
                {data.usage.input_tokens} / {data.usage.output_tokens ?? "–"}
              </dd>
            </div>
          )}
        </dl>
        <h3>Ranked passages</h3>
        {data.candidates.length === 0 && <p>No passages matched.</p>}
        {data.candidates.map((c) => (
          <details key={c.rank}>
            <summary>
              {c.rank}. {c.filename}
              {c.page ? " · p. " + c.page : ""}
            </summary>
            <small>
              Cosine {c.similarity.toFixed(3)} · Vector #
              {c.semantic_rank ?? "–"} · Lexical #{c.lexical_rank ?? "–"} · RRF{" "}
              {c.rrf.toFixed(4)} · Reranker {c.rerank_score?.toFixed(2) ?? "–"}
            </small>
            <p>{c.content}</p>
          </details>
        ))}
      </div>
    </Modal>
  );
}

const errors: Record<string, string> = {
  inference_unavailable:
    "The model is unavailable. Check service status, then try again.",
  source_removed:
    "A source was removed while preparing this reply. Choose your sources again.",
  consent_expired:
    "Your sources or settings changed. Review a new request before sending.",
  unavailable: "This message is no longer available.",
};
export function Reply({
  message,
  preview,
  notify,
  regenerate,
  stage,
  disabled,
}: {
  message: Message;
  preview: (ref: Ref) => void;
  notify: (s: string) => void;
  regenerate: () => void;
  stage: string;
  disabled: boolean;
}) {
  const [data, setData] = useState<Diagnostics>();
  const [vote, setVote] = useState(message.vote);
  const [busy, setBusy] = useState(false);
  const ref = message.citations.filter((c) => c.available);
  async function rate(value: number) {
    setBusy(true);
    try {
      await api("feedback", "POST", { message_id: message.id, vote: value });
      setVote(value);
      notify("Feedback saved.");
    } catch (e) {
      notify(describe(e));
    } finally {
      setBusy(false);
    }
  }
  async function inspect() {
    try {
      setData(
        await api<Diagnostics>("messages/" + message.id + "/diagnostics"),
      );
    } catch (e) {
      notify(describe(e));
    }
  }
  function download() {
    const url = URL.createObjectURL(
      new Blob([markdown(message)], { type: "text/markdown;charset=utf-8" }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = "DocLens-" + message.id.slice(0, 8) + ".md";
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 2000);
  }
  const retry = (
    <IconButton
      label={message.temporary ? "Ask again" : "Regenerate locally"}
      disabled={disabled}
      onClick={regenerate}
    >
      <RotateCcw />
    </IconButton>
  );
  return (
    <article className="reply">
      <div className="row reply-label">
        <Logo mark />
        DocLens
      </div>
      {message.status === "pending" && !message.content ? (
        <div className="progress" role="status">
          <LoaderCircle className="spin" />
          {stage}…
        </div>
      ) : message.status === "failed" || message.status === "cancelled" ? (
        <div className="failed-reply" role="status">
          {message.status === "cancelled" ? (
            "Reply stopped."
          ) : (
            <>
              <TriangleAlert />
              {errors[message.failure_code ?? ""] ??
                "Unable to prepare an answer. Please try again."}
            </>
          )}
          <Button variant="bare" onClick={regenerate} disabled={disabled}>
            Try again
          </Button>
        </div>
      ) : (
        <>
          <div className="answer-text">
            {message.content.split(/(\[\d+\])/g).map((t, i) => {
              if (!/^\[\d+\]$/.test(t)) return t;
              const n = Number(t.slice(1, -1));
              const source = ref.find((c) => c.number === n);
              return source ? (
                <button
                  key={i}
                  className="citation"
                  title={source.filename + " · v" + source.revision}
                  aria-label={"Open citation " + n + " in " + source.filename}
                  onClick={() => preview(source)}
                >
                  {n}
                </button>
              ) : (
                <span key={i} className="missing">
                  {message.status === "pending" ? t : "Source unavailable"}
                </span>
              );
            })}
          </div>
          {message.status === "completed" && (
            <>
              {ref.length > 0 && (
                <div className="ref-list">
                  {ref.map((c) => (
                    <button
                      key={c.number}
                      onClick={() => preview(c)}
                      title={c.filename}
                    >
                      <FileText />
                      <span>{c.filename}</span>
                      {c.page ? " · p. " + c.page : ""}
                      <b>{c.number}</b>
                    </button>
                  ))}
                </div>
              )}
              <div className="tools">
                <IconButton
                  label="Copy with citations"
                  onClick={() =>
                    void navigator.clipboard
                      .writeText(markdown(message))
                      .then(() => notify("Answer copied."))
                      .catch(() =>
                        notify(
                          "Clipboard unavailable. Try exporting the answer.",
                        ),
                      )
                  }
                >
                  <Copy />
                </IconButton>
                <IconButton label="Export Markdown" onClick={download}>
                  <Download />
                </IconButton>
                {retry}
                {!message.temporary && (
                  <>
                    <IconButton
                      label="Helpful"
                      aria-pressed={vote === 1}
                      disabled={busy}
                      onClick={() => void rate(1)}
                    >
                      <ThumbsUp />
                    </IconButton>
                    <IconButton
                      label="Not helpful"
                      aria-pressed={vote === -1}
                      disabled={busy}
                      onClick={() => void rate(-1)}
                    >
                      <ThumbsDown />
                    </IconButton>
                  </>
                )}
                <IconButton
                  label="Inspect retrieval"
                  onClick={() => void inspect()}
                >
                  <ScanSearch />
                </IconButton>
              </div>
            </>
          )}
        </>
      )}
      {data && <Inspect data={data} close={() => setData(undefined)} />}
    </article>
  );
}
