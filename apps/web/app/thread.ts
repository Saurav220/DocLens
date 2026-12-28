"use client";

import { useEffect, useState } from "react";
import {
  all,
  api,
  ApiError,
  describe,
  type Chat,
  type Page,
  type Message,
} from "./client";

type RequestBody = {
  question: string;
  conversation_id?: string;
  temporary?: boolean;
  document_ids?: string[] | null;
  previous_question?: string;
};
type Consent = {
  provider: string;
  model: string;
  prompt: string;
  digest: string;
  request: RequestBody;
};

export function useThread(cloud: boolean, notify: (s: string) => void) {
  const [current, select] = useState<Chat>();
  const [history, setHistory] = useState<Chat[]>([]);
  const [temporary, setTemporary] = useState(false);
  const [selection, setSelection] = useState<string[] | null>(null);
  const [items, update] = useState<Message[]>([]);
  const [cursor, setCursor] = useState<string | null>();
  const [input, write] = useState("");
  const [stage, showStage] = useState("Understanding");
  const [busy, setBusy] = useState(false);
  const [review, askConsent] = useState<Consent>();
  const pending = items.find((m) => m.status === "pending")?.id;
  const sending = busy || Boolean(pending);

  async function refreshHistory() {
    setHistory(await all<Chat>("conversations"));
  }
  useEffect(() => {
    let active = true;
    void all<Chat>("conversations")
      .then((rows) => {
        if (active) setHistory(rows);
      })
      .catch((e) => notify(describe(e)));
    return () => {
      active = false;
    };
  }, [notify]);
  useEffect(() => {
    if (!pending) return;
    let live = true;
    const path = "messages/" + pending;
    const stream = new EventSource("/api/v1/" + path + "/events");
    function finish(item: Message) {
      if (!live) return;
      live = false;
      stream.close();
      update((prev) =>
        prev.map((m) => (m.id === pending ? { ...m, ...item } : m)),
      );
    }
    stream.addEventListener("progress", (e) => {
      const step = JSON.parse(e.data).stage;
      if (live) showStage(step.charAt(0).toUpperCase() + step.slice(1));
    });
    stream.addEventListener("text", (e) => {
      const next = JSON.parse(e.data).text;
      if (live)
        update((prev) =>
          prev.map((m) =>
            m.id === pending ? { ...m, content: m.content + next } : m,
          ),
        );
    });
    for (const status of ["completed", "cancelled", "failed"]) {
      stream.addEventListener(status, (e) =>
        finish({ ...JSON.parse((e as MessageEvent).data), status }),
      );
    }
    async function check() {
      if (!live) return;
      try {
        const item = await api<Message>(path);
        if (item.status !== "pending") finish(item);
      } catch (e) {
        if (live && e instanceof ApiError && [401, 404].includes(e.status))
          finish({
            id: pending!,
            status: "failed",
            content: "",
            citations: [],
            role: "assistant",
            failure_code: "unavailable",
          });
      }
    }
    stream.onerror = () => void check();
    const fallback = window.setInterval(() => void check(), 8000);
    return () => {
      live = false;
      stream.close();
      window.clearInterval(fallback);
    };
  }, [pending]);
  function discardTemporary() {
    if (temporary)
      for (const item of items) {
        if (item.role === "assistant")
          void api("messages/" + item.id, "DELETE").catch(() => undefined);
      }
  }
  function start(ids: string[] | null = null, temp = false) {
    discardTemporary();
    setTemporary(temp);
    select(undefined);
    update([]);
    write("");
    askConsent(undefined);
    setSelection(ids);
    setCursor(null);
  }
  async function run(action: () => Promise<void>) {
    setBusy(true);
    try {
      await action();
    } catch (e) {
      notify(describe(e));
    } finally {
      setBusy(false);
    }
  }
  async function open(id: string) {
    await run(async () => {
      const [chat, page] = await Promise.all([
        api<Chat>("conversations/" + id),
        api<Page<Message>>("conversations/" + id + "/messages"),
      ]);
      discardTemporary();
      setTemporary(false);
      select(chat);
      setSelection(chat.document_ids);
      write("");
      showStage("Understanding");
      update(page.items);
      setCursor(page.next_cursor);
    });
  }
  function older() {
    if (current && cursor)
      void run(async () => {
        const page = await api<Page<Message>>(
          "conversations/" +
            current.id +
            "/messages?cursor=" +
            encodeURIComponent(cursor),
        );
        update((prev) => [...page.items, ...prev]);
        setCursor(page.next_cursor);
      });
  }
  async function edit(id: string, title?: string) {
    await run(async () => {
      if (title) {
        const changed = await api<Chat>("conversations/" + id, "PATCH", {
          title,
        });
        if (current?.id === id) select(changed);
      } else {
        await api("conversations/" + id, "DELETE");
        if (current?.id === id) start();
      }
      await refreshHistory();
    });
  }
  function scope(ids: string[] | null) {
    void run(async () => {
      if (current)
        select(
          await api<Chat>("conversations/" + current.id, "PATCH", {
            document_ids: ids,
          }),
        );
      setSelection(ids);
    });
  }
  async function dispatch(body: RequestBody, digest?: string, parent?: string) {
    const result = await api<{ id: string }>(
      parent ? "messages/" + parent + "/regenerate" : "messages",
      "POST",
      parent ? undefined : { ...body, cloud_consent: digest },
      crypto.randomUUID(),
    );
    const generated: Message = {
      id: result.id,
      role: "assistant",
      content: "",
      status: "pending",
      citations: [],
      temporary,
    };
    const question: Message = {
      id: crypto.randomUUID(),
      role: "user",
      content: body.question,
      status: "completed",
      citations: [],
    };
    showStage("Understanding");
    update((prev) => [...prev, ...(parent ? [] : [question]), generated]);
    if (!parent) write("");
    askConsent(undefined);
    if (!temporary) await refreshHistory();
  }
  function send(question = input, parent?: string) {
    question = question.trim();
    if (sending || !question) return;
    void run(async () => {
      let cid = current?.id;
      if (!temporary && !cid) {
        const chat = await api<Chat>("conversations", "POST", {
          document_ids: selection,
        });
        select(chat);
        cid = chat.id;
        setHistory((prev) => [chat, ...prev]);
      }
      const request: RequestBody = temporary
        ? {
            temporary: true,
            question,
            document_ids: selection,
            previous_question: items.findLast((m) => m.role === "user")
              ?.content,
          }
        : { question, conversation_id: cid };
      if (cloud && !parent) {
        const preview = await api<Omit<Consent, "request">>(
          "messages/cloud-preview",
          "POST",
          request,
        );
        askConsent({ ...preview, request });
        return;
      }
      await dispatch(request, undefined, parent);
    });
  }
  function submitCloud(allow: boolean) {
    if (review)
      void run(() =>
        dispatch(review.request, allow ? review.digest : undefined),
      );
  }
  async function stop() {
    try {
      await api("messages/" + pending + "/cancel", "POST");
    } catch (error) {
      notify(describe(error));
    }
  }
  return {
    current,
    history,
    temporary,
    selection,
    items,
    cursor,
    input,
    write,
    stage,
    busy,
    pending,
    sending,
    review,
    askConsent,
    submitCloud,
    send,
    stop,
    scope,
    edit,
    open,
    older,
    start,
    discardTemporary,
  };
}
