"use client";

import { useState, useEffect, type FormEvent } from "react";
import {
  ChevronRight,
  KeyRound,
  Monitor,
  Sun,
  Moon,
  Activity,
  LogOut,
  Trash2,
  Copy,
  ArrowLeft,
  ExternalLink,
} from "lucide-react";
import { api, describe, type User, type Page } from "./client";
import { Modal, Button } from "./ui";

type Token = {
  id: string;
  label: string;
  scopes: string[];
  expires_at: string;
  revoked_at?: string;
};
const permissions = [
  "documents:read",
  "documents:write",
  "documents:delete",
  "chat:read",
  "chat:write",
  "search:read",
  "evaluations:read",
  "evaluations:write",
];

function Tokens({ report }: { report: (s: string) => void }) {
  const [tokens, setTokens] = useState<Token[]>([]);
  const [secret, setSecret] = useState("");
  const [busy, setBusy] = useState(false);
  const [chosen, choose] = useState<string[]>([]);
  async function refresh() {
    const page = await api<Page<Token>>("api-tokens");
    setTokens(page.items.filter((t) => !t.revoked_at));
  }
  useEffect(() => {
    void api<Page<Token>>("api-tokens")
      .then((page) => setTokens(page.items.filter((t) => !t.revoked_at)))
      .catch((e) => report(describe(e)));
  }, [report]);
  async function issue(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    setBusy(true);
    report("");
    try {
      const result = await api<{ token: string }>("api-tokens", "POST", {
        label: data.get("label"),
        days: Number(data.get("days")),
        scopes: chosen,
      });
      setSecret(result.token);
      form.reset();
      choose([]);
      await refresh();
    } catch (error) {
      report(describe(error));
    } finally {
      setBusy(false);
    }
  }
  async function revoke(id: string) {
    try {
      await api("api-tokens/" + id, "DELETE");
      setSecret("");
      await refresh();
    } catch (error) {
      report(describe(error));
    }
  }
  return (
    <>
      <p>
        Choose exactly what the script can do. Access is limited to your
        account.
      </p>
      {!secret ? (
        <form onSubmit={issue} className="token-form">
          <div className="row">
            <label>
              Token name
              <input
                required
                name="label"
                maxLength={100}
                placeholder="My script"
              />
            </label>
            <label>
              Days valid
              <input
                type="number"
                name="days"
                min={1}
                max={365}
                required
                defaultValue={30}
              />
            </label>
          </div>
          <fieldset>
            <legend>Permissions</legend>
            {permissions.map((value) => (
              <label key={value} className="check">
                <input
                  type="checkbox"
                  checked={chosen.includes(value)}
                  onChange={(e) =>
                    choose(
                      e.target.checked
                        ? [...chosen, value]
                        : chosen.filter((s) => s !== value),
                    )
                  }
                />
                {value}
              </label>
            ))}
          </fieldset>
          <Button disabled={!chosen.length} busy={busy}>
            <KeyRound />
            Create token
          </Button>
        </form>
      ) : (
        <div className="token-box">
          <strong>Copy now. This token is shown once.</strong>
          <code>{secret}</code>
          <div className="buttons">
            <Button variant="bare" onClick={() => setSecret("")}>
              Dismiss
            </Button>
            <Button
              onClick={() =>
                void navigator.clipboard
                  .writeText(secret)
                  .then(() => setSecret(""))
                  .catch(() => report("Select the text to copy it manually."))
              }
            >
              <Copy />
              Copy token
            </Button>
          </div>
        </div>
      )}
      {tokens.length > 0 && (
        <div className="token-list">
          <h3>Issued tokens</h3>
          {tokens.map((t) => (
            <div key={t.id} className="row">
              <span className="break">
                {t.label}
                <small>
                  Expires {new Date(t.expires_at).toLocaleDateString()} ·{" "}
                  {t.scopes.join(", ")}
                </small>
              </span>
              <Button variant="outline" onClick={() => void revoke(t.id)}>
                Revoke
              </Button>
            </div>
          ))}
        </div>
      )}
    </>
  );
}

export function Settings({
  user,
  onChange,
  exit,
  close,
}: {
  user: User;
  onChange: (u: User) => void;
  exit: () => void;
  close: () => void;
}) {
  const [panel, setPanel] = useState<
    "Settings" | "API tokens" | "Delete account"
  >("Settings");
  const [busy, setBusy] = useState(false);
  const [problem, report] = useState("");
  function back() {
    report("");
    setPanel("Settings");
  }
  async function run(action: () => Promise<void>) {
    setBusy(true);
    report("");
    try {
      await action();
    } catch (error) {
      report(describe(error));
    } finally {
      setBusy(false);
    }
  }
  function save(data: Partial<User>) {
    void run(async () => onChange(await api<User>("users/me", "PATCH", data)));
  }
  function logout(all = false) {
    void run(async () => {
      await api(all ? "auth/logout-all" : "auth/logout", "POST");
      exit();
    });
  }
  function remove(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const password = new FormData(e.currentTarget).get("password");
    void run(async () => {
      await api("users/me", "DELETE", { password, confirm: true });
      exit();
    });
  }
  return (
    <Modal title={panel} close={close}>
      {panel !== "Settings" && (
        <Button variant="bare" onClick={back}>
          <ArrowLeft />
          Settings
        </Button>
      )}
      {panel === "API tokens" ? (
        <Tokens report={report} />
      ) : panel === "Delete account" ? (
        <form className="settings-form" onSubmit={remove}>
          <p>
            This permanently deletes <strong>{user.email}</strong>, all
            documents, saved chats, evaluations and API tokens.
          </p>
          <label>
            Current password
            <input
              required
              type="password"
              name="password"
              autoComplete="current-password"
            />
          </label>
          <label className="check">
            <input required type="checkbox" />I understand that this cannot be
            undone.
          </label>
          <div className="buttons">
            <Button variant="bare" type="button" onClick={back}>
              Cancel
            </Button>
            <Button variant="danger" busy={busy}>
              Delete my account
            </Button>
          </div>
        </form>
      ) : (
        <>
          <p className="break">{user.email}</p>
          <div className="setting">
            <h3>Appearance</h3>
            <div className="segments">
              {(["system", "light", "dark"] as const).map((t, i) => {
                const Symbol = [Monitor, Sun, Moon][i];
                return (
                  <button
                    key={t}
                    disabled={busy}
                    aria-pressed={user.theme === t}
                    onClick={() => save({ theme: t })}
                  >
                    <Symbol />
                    {t}
                  </button>
                );
              })}
            </div>
          </div>
          <div className="setting">
            <h3>Answer generation</h3>
            {!user.cloud_available ? (
              <p>
                Local only. Your questions and documents stay on this server. No
                cloud provider is connected.
              </p>
            ) : (
              <>
                <div className="segments">
                  {(["local", "cloud"] as const).map((t) => (
                    <button
                      key={t}
                      disabled={busy}
                      aria-pressed={user.inference === t}
                      onClick={() => save({ inference: t })}
                    >
                      {t === "local" ? "Local only" : "Review cloud requests"}
                    </button>
                  ))}
                </div>
                <small>
                  {user.inference === "local"
                    ? "Your questions and sources stay on this server."
                    : "You’ll see the provider, question and passages before each cloud request. Provider charges may apply. Regeneration runs locally."}
                </small>
              </>
            )}
          </div>
          <div className="setting">
            <button
              className="nav-button"
              onClick={() => setPanel("API tokens")}
            >
              <KeyRound />
              API tokens
              <ChevronRight />
            </button>
            <a
              className="nav-button"
              href="/status"
              target="_blank"
              rel="noreferrer"
            >
              <Activity />
              Service status
              <ExternalLink />
            </a>
            <button
              className="nav-button"
              disabled={busy}
              onClick={() => logout(true)}
            >
              <LogOut />
              Sign out on all devices
            </button>
            <button
              className="nav-button warn"
              onClick={() => setPanel("Delete account")}
            >
              <Trash2 />
              Delete account
            </button>
          </div>
          <div className="buttons">
            <Button variant="outline" busy={busy} onClick={() => logout()}>
              Sign out
            </Button>
          </div>
        </>
      )}
      {!!problem && (
        <p role="alert" className="warn">
          {problem}
        </p>
      )}
    </Modal>
  );
}
