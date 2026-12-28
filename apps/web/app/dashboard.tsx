"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Play,
  ArrowUpRight,
  Timer,
  ChevronRight,
  RefreshCw,
  ChartNoAxesCombined,
} from "lucide-react";
import { api, all, describe, type Page } from "./client";
import { Modal, Button, IconButton } from "./ui";

export const metrics: Record<string, string> = {
  recall: "Recall@5",
  precision: "Precision@5",
  mrr: "MRR",
  faithfulness: "Faithfulness",
  citation_accuracy: "Citation accuracy",
  correct_refusal: "Correct refusals",
  answer_completeness: "Answer completeness",
};
const labels = ["Vector", "Hybrid", "Reranked", "Rewritten"];
type Result = {
  id: string;
  question: string;
  query: string;
  category: string;
  answer?: string;
  expected_answer?: string;
  expected_refusal?: boolean;
  expected_sources?: string[];
  references?: { source: string; quote: string }[];
  ranks: number[];
  scores: Record<string, number | null>;
  timings: Record<string, number>;
  sources: { name: string; similarity: number }[];
};
type Summary = {
  metrics: Record<string, { value: number | null; n: number }>;
  count: number;
  latency: Record<string, { p50: number; p95: number }>;
};
type Run = Summary & {
  id: string;
  pipeline: number;
  split: string;
  status: string;
  progress: number;
  created_at: string;
  bundled?: boolean;
  cases?: Result[];
  categories: Record<string, Summary>;
};
export function score(name: string, value: number | null | undefined) {
  return value == null
    ? "—"
    : name === "mrr"
      ? value.toFixed(3)
      : (value * 100).toFixed(1) + "%";
}
export function missed(item: Pick<Result, "scores">) {
  return [
    "recall",
    "precision",
    "correct_refusal",
    "answer_completeness",
    "faithfulness",
    "citation_accuracy",
  ].some((key) => (item.scores[key] ?? 1) < 1);
}

function Details({ run }: { run: Run }) {
  const [category, setCategory] = useState("");
  const [failed, filter] = useState(false);
  const [item, inspect] = useState<Result>();
  const rows = (run.cases ?? []).filter(
    (c) => (!category || c.category === category) && (!failed || missed(c)),
  );
  const summary = category ? run.categories[category] : run;
  return (
    <section className="details">
      <div className="section-heading">
        <div>
          <h2>
            V{run.pipeline} · {labels[run.pipeline - 1]}
          </h2>
          <p>
            {summary.count} cases · {run.split} ·{" "}
            {new Date(run.created_at).toLocaleDateString()}
          </p>
        </div>
        <select
          aria-label="Category"
          value={category}
          onChange={(e) => setCategory(e.target.value)}
        >
          <option value="">All categories</option>
          {Object.keys(run.categories).map((c) => (
            <option value={c} key={c}>
              {c.replaceAll("_", " ")}
            </option>
          ))}
        </select>
      </div>
      <dl className="scores">
        {Object.entries(metrics)
          .filter(([key]) => summary.metrics[key])
          .map(([key, name]) => (
            <div key={key}>
              <dt>{name}</dt>
              <dd>
                {score(key, summary.metrics[key].value)}{" "}
                <small>n = {summary.metrics[key].n}</small>
              </dd>
            </div>
          ))}
      </dl>
      <div className="row case-filter">
        <h3>Case results</h3>
        <label className="check">
          <input
            type="checkbox"
            checked={failed}
            onChange={(e) => filter(e.target.checked)}
          />
          Misses only
        </label>
      </div>
      {rows.length === 0 && <p>No matching cases.</p>}
      {rows.map((r) => (
        <button key={r.id} className="case" onClick={() => inspect(r)}>
          <span>
            {r.question}
            <small>
              {r.category.replaceAll("_", " ")} ·{" "}
              {Math.round(r.timings.validated_ms ?? r.timings.retrieval_ms)} ms
            </small>
          </span>
          <span className={missed(r) ? "warn" : "success"}>
            {missed(r) ? "Miss" : "Pass"}
          </span>
          <ChevronRight />
        </button>
      ))}
      {item && (
        <Modal title="Case details" close={() => inspect(undefined)} wide>
          <div className="diagnostics">
            <h3>{item.question}</h3>
            {item.query !== item.question && (
              <p>Rewritten query · {item.query}</p>
            )}
            {item.answer && (
              <>
                <h3>Generated answer</h3>
                <p>{item.answer}</p>
              </>
            )}
            {item.references?.map((r, i) => (
              <blockquote key={i}>
                {r.quote}
                <small>{r.source}</small>
              </blockquote>
            ))}
            <dl>
              {Object.entries(item.scores)
                .filter(([k, v]) => metrics[k] && v != null)
                .map(([k, v]) => (
                  <div key={k}>
                    <dt>{metrics[k]}</dt>
                    <dd>{score(k, v)}</dd>
                  </div>
                ))}
            </dl>
            {item.expected_refusal ? (
              <p>Expected a refusal.</p>
            ) : (
              item.expected_answer && (
                <>
                  <h3>Expected answer</h3>
                  <p>{item.expected_answer}</p>
                  <small>{item.expected_sources?.join(", ")}</small>
                </>
              )
            )}
            <h3>Expected passage ranks</h3>
            <p>
              {item.ranks.length
                ? item.ranks.map((n) => n || "Missing").join(", ")
                : "No evidence expected"}
            </p>
            <h3>Retrieved candidates</h3>
            {item.sources.map((s, i) => (
              <div key={i} className="row">
                <span>
                  {i + 1}. {s.name}
                </span>
                <small>{s.similarity.toFixed(3)} cosine</small>
              </div>
            ))}
          </div>
        </Modal>
      )}
    </section>
  );
}

export function Dashboard({ notify }: { notify: (s: string) => void }) {
  const [reports, setReports] = useState<Run[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const [custom, select] = useState<Run>();
  const [split, show] = useState("development");
  const [version, setVersion] = useState(4);
  const [create, setup] = useState(false);
  const [busy, setBusy] = useState(false);
  const [generate, include] = useState(false);
  const [pipeline, choose] = useState(4);
  const [metric, setMetric] = useState("recall");
  const [timing, time] = useState("retrieval_ms");
  const [loaded, setLoaded] = useState(false);
  const refresh = useCallback(async () => {
    const [verified, list] = await Promise.all([
      api<Page<Run>>("evaluations/reports"),
      all<Run>("evaluations/runs"),
    ]);
    setReports(verified.items);
    setRuns(list);
    setLoaded(true);
  }, []);
  async function action(fn: () => Promise<void>) {
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      notify(describe(e));
    } finally {
      setBusy(false);
    }
  }
  const active = runs.find((r) => ["running", "queued"].includes(r.status));
  useEffect(() => {
    void Promise.resolve()
      .then(refresh)
      .catch((e) => notify(describe(e)));
  }, [refresh, notify]);
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(
      () =>
        void all<Run>("evaluations/runs")
          .then(setRuns)
          .catch((e) => notify(describe(e))),
      2500,
    );
    return () => window.clearInterval(timer);
  }, [active, notify]);
  function start() {
    void action(async () => {
      await api("evaluations/runs", "POST", { pipeline, generate });
      setup(false);
      await refresh();
    });
  }
  const baseline = reports.filter((r) => r.split === split);
  const current =
    custom ?? baseline.find((r) => r.pipeline === version) ?? baseline.at(-1);
  const max = Math.max(1, ...baseline.map((r) => r.latency[timing]?.p95 ?? 0));
  return (
    <div className="scroll">
      <div className="content eval">
        <header className="section-heading">
          <div>
            <h1>Evaluation</h1>
            <p>Compare four pipelines on the same synthetic documents.</p>
          </div>
          <Button disabled={!!active || busy} onClick={() => setup(true)}>
            <Play />
            Run evaluation
          </Button>
        </header>
        <div className="row split">
          <div className="segments">
            {["development", "heldout"].map((s) => (
              <button
                key={s}
                disabled={!reports.some((r) => r.split === s)}
                aria-pressed={split === s}
                onClick={() => {
                  select(undefined);
                  show(s);
                }}
              >
                {s === "development" ? "Development" : "Held out"}
              </button>
            ))}
          </div>
          <IconButton
            label="Refresh reports"
            onClick={() => void action(refresh)}
          >
            <RefreshCw />
          </IconButton>
        </div>
        {!loaded ? (
          <p>Opening reports…</p>
        ) : !baseline.length ? (
          <p>No bundled reports.</p>
        ) : (
          <div className="charts">
            <section>
              <h3>
                <ChartNoAxesCombined />
                Quality
              </h3>
              <select
                aria-label="Quality metric"
                value={metric}
                onChange={(e) => setMetric(e.target.value)}
              >
                {Object.entries(metrics).map(([key, title]) => (
                  <option key={key} value={key}>
                    {title}
                  </option>
                ))}
              </select>
              {baseline.map((r) => {
                const value = r.metrics[metric]?.value;
                return (
                  <button
                    className="bar"
                    key={r.id}
                    aria-pressed={current?.id === r.id}
                    onClick={() => {
                      select(undefined);
                      setVersion(r.pipeline);
                    }}
                  >
                    <span>V{r.pipeline}</span>
                    <i>
                      <b style={{ width: 100 * (value ?? 0) + "%" }} />
                    </i>
                    <strong>{score(metric, value)}</strong>
                  </button>
                );
              })}
            </section>
            <section>
              <h3>
                <Timer />
                Latency
              </h3>
              <select
                aria-label="Latency metric"
                value={timing}
                onChange={(e) => time(e.target.value)}
              >
                <option value="retrieval_ms">Retrieval</option>
                <option value="rerank_ms">Reranking</option>
                <option value="validated_ms">Validated answer</option>
              </select>
              {baseline.map((r) => {
                const item = r.latency[timing];
                return (
                  <button
                    className="bar latency"
                    key={r.id}
                    aria-pressed={current?.id === r.id}
                    onClick={() => {
                      select(undefined);
                      setVersion(r.pipeline);
                    }}
                  >
                    <span>V{r.pipeline}</span>
                    <i>
                      <b
                        style={{ width: (100 * (item?.p95 ?? 0)) / max + "%" }}
                      />
                      <b
                        style={{ width: (100 * (item?.p50 ?? 0)) / max + "%" }}
                      />
                    </i>
                    <strong>
                      {item
                        ? Math.round(item.p50) + " / " + Math.round(item.p95)
                        : "—"}
                    </strong>
                  </button>
                );
              })}
              <small>P50 / P95 in milliseconds</small>
            </section>
          </div>
        )}
        <p className="caption">
          Select a bar to inspect its cases. A dash indicates an unmeasured
          metric. Faithfulness checks exact source spans.
        </p>
        {runs.length > 0 && (
          <section className="runs">
            <h3>Your development runs</h3>
            {runs.slice(0, 10).map((r) => (
              <div key={r.id} className="row">
                <span>
                  V{r.pipeline} · {new Date(r.created_at).toLocaleString()}
                  <small>
                    {r.status}
                    {active?.id === r.id
                      ? " · " + r.progress + " / 70"
                      : r.metrics
                        ? " · Recall " + score("recall", r.metrics.recall.value)
                        : ""}
                  </small>
                </span>
                {active?.id === r.id ? (
                  <Button
                    variant="outline"
                    disabled={busy}
                    onClick={() =>
                      void action(async () => {
                        await api(
                          "evaluations/runs/" + r.id + "/cancel",
                          "POST",
                        );
                        await refresh();
                      })
                    }
                  >
                    Cancel
                  </Button>
                ) : (
                  r.status === "completed" && (
                    <Button
                      variant="bare"
                      onClick={() =>
                        void action(async () => {
                          select(await api<Run>("evaluations/runs/" + r.id));
                          show("development");
                        })
                      }
                    >
                      View <ArrowUpRight />
                    </Button>
                  )
                )}
              </div>
            ))}
          </section>
        )}
        {current && <Details key={current.id} run={current} />}
        {create && (
          <Modal title="Run evaluation" close={() => setup(false)}>
            <p>
              This uses the 70 development questions in an isolated library.
              Your own files are excluded.
            </p>
            <label>
              Pipeline
              <select
                value={pipeline}
                onChange={(e) => choose(Number(e.target.value))}
              >
                {labels.map((name, i) => (
                  <option value={i + 1} key={name}>
                    V{i + 1} · {name}
                  </option>
                ))}
              </select>
            </label>
            <label className="check">
              <input
                type="checkbox"
                checked={generate}
                onChange={(e) => include(e.target.checked)}
              />
              Generate answers locally with Ollama
            </label>
            <div className="buttons">
              <Button variant="bare" onClick={() => setup(false)}>
                Cancel
              </Button>
              <Button busy={busy} onClick={start}>
                <Play />
                Start run
              </Button>
            </div>
          </Modal>
        )}
      </div>
    </div>
  );
}
