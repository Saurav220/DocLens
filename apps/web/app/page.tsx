"use client";
import { useState, useEffect, type FormEvent } from "react";
import * as Tooltip from "@radix-ui/react-tooltip";
import {
  ArrowRight,
  Eye,
  EyeOff,
  BookOpen,
  LockKeyhole,
  FileText,
} from "lucide-react";
import { api, ApiError, describe, setCsrf, type User } from "./client";
import { Button, Logo, Peaks } from "./ui";
import Workspace from "./workspace";
import Link from "next/link";

type Step = "login" | "register" | "forgot" | "reset";
const forms = {
  login: ["Welcome back", "Sign in to your document workspace.", "Sign in"],
  register: [
    "Create your account",
    "Set up a private library on this server.",
    "Create account",
  ],
  forgot: [
    "Reset your password",
    "Enter your account email to receive a reset code.",
    "Send reset code",
  ],
  reset: [
    "Choose a new password",
    "Paste the code from your email. It expires in 15 minutes.",
    "Save password",
  ],
};

function SignIn({
  ready,
  warning,
}: {
  ready: (u: User) => void;
  warning: string;
}) {
  const [step, stepTo] = useState<Step>("login");
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState(warning);
  const [show, setShow] = useState(false);
  const [notice, setNotice] = useState("");
  function change(next: Step) {
    stepTo(next);
    setProblem("");
    setNotice("");
    setShow(false);
  }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setProblem("");
    setNotice("");
    const form = new FormData(e.currentTarget);
    const password = String(form.get("password"));
    try {
      if (step === "forgot") {
        await api("auth/forgot-password", "POST", { email });
        change("reset");
        return;
      }
      if (step === "reset") {
        await api("auth/reset-password", "POST", {
          token: String(form.get("code")).trim(),
          password,
        });
        change("login");
        setNotice("Password changed. Sign in with your new password.");
        return;
      }
      if (step === "register")
        await api("auth/register", "POST", { email, password });
      const result = await api<{ csrf_token: string }>("auth/login", "POST", {
        email,
        password,
      });
      setCsrf(result.csrf_token);
      ready(await api<User>("users/me"));
    } catch (error) {
      setProblem(describe(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="auth">
      <section className="auth-entry">
        <Logo />
        <div className="auth-body">
          <h1>{forms[step][0]}</h1>
          <p>{forms[step][1]}</p>
          <form key={step} onSubmit={submit}>
            {step !== "reset" && (
              <label>
                Email address
                <input
                  name="email"
                  type="email"
                  required
                  autoComplete="email"
                  placeholder="name@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </label>
            )}
            {step === "reset" && (
              <label>
                Reset code
                <input name="code" required autoComplete="one-time-code" />
              </label>
            )}
            {step !== "forgot" && (
              <div className="password">
                <div className="row">
                  <label htmlFor="password">
                    {step === "reset" ? "New password" : "Password"}
                  </label>
                  {step === "login" && (
                    <button
                      type="button"
                      className="link"
                      onClick={() => change("forgot")}
                    >
                      Forgot password?
                    </button>
                  )}
                </div>
                <div className="field-button">
                  <input
                    required
                    name="password"
                    type={show ? "text" : "password"}
                    minLength={12}
                    maxLength={256}
                    id="password"
                    placeholder={
                      step === "login"
                        ? "Enter your password"
                        : "At least 12 characters"
                    }
                    autoComplete={
                      step === "login" ? "current-password" : "new-password"
                    }
                  />
                  <button
                    type="button"
                    aria-label={show ? "Hide password" : "Show password"}
                    onClick={() => setShow(!show)}
                  >
                    {show ? <EyeOff /> : <Eye />}
                  </button>
                </div>
              </div>
            )}
            {problem && (
              <p className="warn" role="alert">
                {problem}
              </p>
            )}
            {notice && <p role="status">{notice}</p>}
            <Button busy={busy}>
              {forms[step][2]} <ArrowRight />
            </Button>
          </form>
          <div className="auth-change">
            {step === "login"
              ? "New to DocLens? "
              : step === "register"
                ? "Already have an account? "
                : ""}
            <button
              className="link"
              onClick={() => change(step === "login" ? "register" : "login")}
            >
              {step === "login" ? "Create an account" : "Back to sign in"}
            </button>
          </div>
        </div>
        <footer>
          <span>
            <LockKeyhole /> Private by default
          </span>
          <Link href="/status">Service status</Link>
        </footer>
      </section>
      <aside className="auth-art" aria-label="A DocLens example">
        <div className="art-heading">
          <h2>
            Ask your documents.
            <br />
            <em>Verify every answer.</em>
          </h2>
        </div>
        <div className="paper-stack">
          <article className="sample-sheet">
            <div className="sheet-meta">
              <span>
                <BookOpen /> FIELD NOTES
              </span>
              <span>01 / 03</span>
            </div>
            <Peaks />
            <h3>Alpine field guide</h3>
            <p>
              The Ridge Trail starts at Pine Creek and climbs through a forest
              of mountain hemlock.{" "}
              <mark>
                The round trip is 8.4 kilometers and takes about four hours.
              </mark>
            </p>
          </article>
          <article className="sample-reply">
            <span className="row">
              <Logo mark />
              DocLens
            </span>
            <p>
              The round trip is 8.4 kilometers and takes about four hours.{" "}
              <sup>1</sup>
            </p>
            <span className="sample-ref">
              <FileText /> Alpine field guide · Ridge trail
            </span>
          </article>
        </div>
      </aside>
    </main>
  );
}

export default function Home() {
  const [user, setUser] = useState<User | null>();
  const [warning, setWarning] = useState("");
  useEffect(() => {
    let live = true;
    function expired() {
      setCsrf("");
      setWarning("Your session ended. Sign in to continue.");
      setUser(null);
    }
    window.addEventListener("doclens-expired", expired);
    async function restore() {
      try {
        const me = await api<User>("users/me");
        const token = await api<{ csrf_token: string }>("auth/csrf");
        if (live) {
          setCsrf(token.csrf_token);
          setUser(me);
        }
      } catch (error) {
        if (live) {
          if (!(error instanceof ApiError && error.status === 401))
            setWarning(describe(error));
          setUser(null);
        }
      }
    }
    void restore();
    return () => {
      live = false;
      window.removeEventListener("doclens-expired", expired);
    };
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = user?.theme ?? "system";
  }, [user?.theme]);
  return (
    <Tooltip.Provider delayDuration={400}>
      {user === undefined ? (
        <main className="loading">
          <Logo />
        </main>
      ) : user ? (
        <Workspace
          user={user}
          onChange={setUser}
          exit={() => {
            setCsrf("");
            setUser(null);
            setWarning("");
          }}
        />
      ) : (
        <SignIn ready={setUser} warning={warning} />
      )}
    </Tooltip.Provider>
  );
}
