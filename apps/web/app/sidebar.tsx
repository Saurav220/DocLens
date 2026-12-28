"use client";
import * as Menu from "@radix-ui/react-dropdown-menu";
import { useState, type FormEvent } from "react";
import {
  SquarePen,
  LibraryBig,
  ChartNoAxesCombined,
  MessageSquare,
  Ellipsis,
  Settings2,
  Trash2,
  Pencil,
  PanelLeftClose,
} from "lucide-react";
import { Button, IconButton, Logo, Modal } from "./ui";
import { type Chat } from "./client";
import { type useThread } from "./thread";

export type View = "Chat" | "Library" | "Evaluation";
type Props = {
  thread: ReturnType<typeof useThread>;
  view: View;
  email: string;
  count: number;
  go: (v: View) => void;
  settings: () => void;
  collapse: () => void;
};

export function Sidebar({
  thread,
  view,
  email,
  count,
  go,
  settings,
  collapse,
}: Props) {
  const [change, setChange] = useState<{
    action: "Rename" | "Delete";
    chat: Chat;
  }>();
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!change) return;
    const name = new FormData(e.currentTarget).get("title")?.toString().trim();
    if (change.action === "Rename" && !name) return;
    void thread.edit(change.chat.id, name).then(() => setChange(undefined));
  }
  return (
    <nav className="sidebar" aria-label="Workspace">
      <div className="row side-brand">
        <Logo />
        <IconButton
          className="desktop"
          label="Collapse sidebar"
          onClick={collapse}
        >
          <PanelLeftClose />
        </IconButton>
      </div>
      <Button
        className="new-chat"
        disabled={thread.busy}
        onClick={() => {
          thread.start();
          go("Chat");
        }}
      >
        <SquarePen />
        New chat
      </Button>
      <button
        className="nav-button"
        aria-current={view === "Library" ? "page" : undefined}
        onClick={() => go("Library")}
      >
        <LibraryBig />
        Library<b>{count}</b>
      </button>
      <button
        className="nav-button"
        aria-current={view === "Evaluation" ? "page" : undefined}
        onClick={() => go("Evaluation")}
      >
        <ChartNoAxesCombined />
        Evaluation
      </button>
      <h2>Recent chats</h2>
      <div className="history">
        {!thread.history.length && <p>Your saved chats will appear here.</p>}
        {thread.history.map((c) => (
          <div
            className="chat-row"
            key={c.id}
            data-active={view === "Chat" && thread.current?.id === c.id}
          >
            <button
              type="button"
              className="nav-button"
              title={c.title}
              disabled={thread.busy}
              onClick={() => {
                void thread.open(c.id);
                go("Chat");
              }}
            >
              <MessageSquare />
              <span>{c.title}</span>
            </button>
            <Menu.Root>
              <Menu.Trigger
                aria-label={"Options for " + c.title}
                className="icon-btn"
              >
                <Ellipsis />
              </Menu.Trigger>
              <Menu.Portal>
                <Menu.Content className="menu" align="end" sideOffset={5}>
                  <Menu.Item
                    onSelect={() => setChange({ action: "Rename", chat: c })}
                  >
                    <Pencil />
                    Rename
                  </Menu.Item>
                  <Menu.Item
                    className="warn"
                    onSelect={() => setChange({ action: "Delete", chat: c })}
                  >
                    <Trash2 />
                    Delete
                  </Menu.Item>
                </Menu.Content>
              </Menu.Portal>
            </Menu.Root>
          </div>
        ))}
      </div>
      <button className="account" title="Settings" onClick={settings}>
        <b aria-hidden="true">{email.charAt(0).toUpperCase()}</b>
        <span>
          <strong>Settings</strong>
          <small>{email}</small>
        </span>
        <Settings2 />
      </button>
      {change && (
        <Modal
          title={change.action + " chat"}
          close={() => setChange(undefined)}
        >
          <form onSubmit={submit}>
            {change.action === "Rename" ? (
              <label>
                Chat title
                <input
                  name="title"
                  autoComplete="off"
                  defaultValue={change.chat.title}
                  required
                  maxLength={150}
                />
              </label>
            ) : (
              <p className="break">
                Permanently delete “{change.chat.title}” and all its messages?
              </p>
            )}
            <div className="buttons">
              <Button
                type="button"
                variant="bare"
                onClick={() => setChange(undefined)}
              >
                Cancel
              </Button>
              <Button
                variant={change.action === "Delete" ? "danger" : "primary"}
                busy={thread.busy}
              >
                {change.action}
              </Button>
            </div>
          </form>
        </Modal>
      )}
    </nav>
  );
}
