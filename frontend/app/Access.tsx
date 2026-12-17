"use client";
import { useState, useEffect, useLayoutEffect } from "react";
import { ArrowRight, AudioLines, Check, LogOut } from "lucide-react";
import { auth, profile } from "./auth";
import { Intro, Ribbons } from "./Motion";
import { revealTheme } from "./themeReveal";
import Sound from "./Sound";
const themes = ["Burgundy", "Midnight", "Lagoon"];
function applyTheme(value: string | null | undefined) {
  const theme = themes.find((name) => name === value) ?? themes[0];
  document.documentElement.dataset.vlTheme = theme;
  return theme;
}
type Screen =
  | "home"
  | "login"
  | "register"
  | "forgot"
  | "reset"
  | "verify"
  | "setup"
  | "studio";
const labels = {
  login: "Sign in",
  register: "Create account",
  forgot: "Send reset code",
  reset: "Reset password",
  verify: "Verify email",
  setup: "Open workspace",
  home: "",
  studio: "",
};
function check(r: { error?: { message?: string; code?: string } | null }) {
  if (r.error)
    throw Error(r.error.message || "Please check your details and try again.");
}
export default function Access({
  children,
}: {
  children: (name: string, controls: React.ReactNode) => React.ReactNode;
}) {
  const [mode, set] = useState<Screen>("home"),
    [business, B] = useState(""),
    [theme, T] = useState("Burgundy");
  const [email, E] = useState(""),
    [notice, N] = useState(""),
    [busy, W] = useState(false),
    [flip, F] = useState(false);
  const [claim, C] = useState(false),
    [owner, O] = useState(""),
    [password, P] = useState(""),
    [otp, D] = useState("");
  const [intro, finish] = useState(true);
  useEffect(() => {
    const id = setTimeout(() => finish(false), 1900);
    return () => clearTimeout(id);
  }, []);
  const hosted = process.env.NEXT_PUBLIC_API_URL === "/api";
  function go(next: Screen) {
    finish(false);
    window.scrollTo(0, 0);
    F(
      (next === "register" && mode === "login") ||
        (next === "login" && mode === "register"),
    );
    N("");
    set(next);
    D("");
    P("");
    O("");
  }
  async function enter() {
    if (!hosted) {
      B("Local preview");
      go("studio");
      return;
    }
    const name = await profile();
    if (name) {
      B(name);
      go("studio");
    } else go("setup");
  }
  async function run(fn: () => Promise<void>) {
    W(true);
    N("");
    try {
      await fn();
    } catch (e) {
      N(e instanceof Error ? e.message : "Please try again.");
    } finally {
      W(false);
    }
  }
  useLayoutEffect(() => {
    window.dispatchEvent(new Event("vl-theme-ready"));
    function restoreTheme() {
      let value = document.documentElement.dataset.vlTheme;
      try {
        value = localStorage.getItem("vl.theme") ?? undefined;
      } catch {
        /* Storage may be disabled. */
      }
      T(applyTheme(value));
    }
    restoreTheme();
    window.addEventListener("storage", restoreTheme);
    window.addEventListener("pageshow", restoreTheme);
    return () => {
      window.removeEventListener("storage", restoreTheme);
      window.removeEventListener("pageshow", restoreTheme);
    };
  }, []);
  useEffect(() => {
    if (hosted)
      auth
        .getSession({ query: {} })
        .then((r) => {
          if (r.data?.user) run(enter);
        })
        .catch(() => {});
  }, []);
  async function logout() {
    if (hosted) check(await auth.signOut({}));
    window.location.replace("/");
  }
  const picker = (
    <select
      aria-label="Theme"
      className="theme"
      autoComplete="off"
      value={theme}
      onChange={(e) => {
        const next = e.currentTarget.value;
        revealTheme(e.currentTarget, () => applyTheme(next));
        T(next);
        try {
          localStorage.setItem("vl.theme", next);
        } catch {
          /* Keep this tab usable without persistent storage. */
        }
      }}
    >
      {themes.map((x) => (
        <option key={x}>{x}</option>
      ))}
    </select>
  );
  const controls = (
    <div className="tools">
      {picker}
      <button disabled={busy} onClick={() => run(logout)}>
        <LogOut />
        Sign out
      </button>
      {notice && <small>{notice}</small>}
    </div>
  );
  if (mode === "studio") return children(business, controls);
  const register = mode === "register",
    login = mode === "login";
  async function submit() {
    if (mode === "setup") {
      const name = await profile({
        name: business.trim(),
        claim: claim ? owner : "",
      });
      if (name) {
        B(name);
        go("studio");
      }
      return;
    }
    if (register) {
      const r = await auth.signUp.email({
        email,
        password,
        name: business.trim(),
        callbackURL: location.origin,
      });
      check(r);
      go("verify");
      return;
    }
    if (login) {
      const r = await auth.signIn.email({
        email,
        password,
        callbackURL: location.origin,
      });
      if (r.error?.code === "EMAIL_NOT_VERIFIED") {
        go("verify");
        return;
      }
      check(r);
      return enter();
    }
    if (mode === "verify") {
      check(await auth.emailOtp.verifyEmail({ email, otp }));
      return enter();
    }
    if (mode === "forgot") {
      check(await auth.emailOtp.requestPasswordReset({ email }));
      go("reset");
      return;
    }
    if (mode === "reset") {
      check(await auth.emailOtp.resetPassword({ email, otp, password }));
      go("login");
      N("Password changed. Sign in with your new password.");
    }
  }
  return (
    <>
      {intro && <Intro />}
      <div className={"welcome " + (intro ? "opening" : "")}>
        <div className="mast">
          <button className="word" disabled={busy} onClick={() => go("home")}>
            <AudioLines />
            VoiceLedger
          </button>
          <div>
            {picker}
            {mode === "setup" ? (
              <button onClick={() => run(logout)}>Sign out</button>
            ) : (
              <button
                className="ink"
                disabled={busy}
                onClick={() => go(register ? "login" : "register")}
              >
                {register ? "Sign in" : "Get started"}
                <ArrowRight />
              </button>
            )}
          </div>
        </div>
        {mode === "home" && notice && <p role="alert">{notice}</p>}
        {mode === "home" ? (
          <>
            <section className="cover">
              <div className="pitch">
                <small>ENGLISH · हिन्दी · HINGLISH</small>
                <h1>
                  From voice note
                  <br />
                  to <i>order.</i>
                </h1>
                <p>
                  Capture customer requests, check stock and prepare invoices.
                  Review every detail before you confirm.
                </p>
                <div>
                  <button
                    className="ink"
                    disabled={busy}
                    onClick={() => go("register")}
                  >
                    Create account <ArrowRight />
                  </button>
                  <button disabled={busy} onClick={() => go("login")}>
                    Sign in
                  </button>
                </div>
                {!hosted && (
                  <button onClick={() => run(enter)}>Open local preview</button>
                )}
              </div>
              <div className="art">
                <Ribbons />
                <Sound active={false} />
                <div className="sample">
                  <small>
                    <AudioLines /> SAMPLE REQUEST
                  </small>
                  <q>Friday tak 20 bags of basmati rice bhej do.</q>
                  <div>
                    <Check /> Basmati rice · 20 bags · Friday
                  </div>
                </div>
              </div>
            </section>
            <div className="benefits">
              {[
                [
                  "01",
                  "Capture",
                  "Speak, upload a recording or type an order.",
                ],
                [
                  "02",
                  "Check",
                  "Compare quantities with a purchase order and flag differences.",
                ],
                [
                  "03",
                  "Approve",
                  "Confirm the order to update stock and prepare a draft invoice.",
                ],
              ].map(([n, t, d]) => (
                <div key={n}>
                  <small>{n}</small>
                  <h2>{t}</h2>
                  <p>{d}</p>
                </div>
              ))}
            </div>
          </>
        ) : (
          <div
            className={
              "auth-stage " +
              (register ? "is-registering " : "") +
              (flip ? "has-switched" : "")
            }
          >
            {[false, true].map((right) => (
              <div
                key={String(right)}
                aria-hidden={right !== register}
                className={
                  "auth-poster " + (right ? "poster-right" : "poster-left")
                }
              >
                <Sound active={false} />
                <span>VoiceLedger</span>
                <svg
                  className="auth-wave"
                  viewBox="0 0 100 100"
                  preserveAspectRatio="none"
                  aria-hidden="true"
                >
                  <path d="M 72 0 C 87 14 103 28 94 49 C 87 67 76 79 84 100 H 102 V 0 Z" />
                </svg>
              </div>
            ))}
            <section key={mode} className="auth-form">
              <small>
                VOICELEDGER / {mode === "setup" ? "BUSINESS" : "ACCOUNT"}
              </small>
              <h2>
                {login
                  ? "Welcome back"
                  : register
                    ? "Join VoiceLedger"
                    : mode === "setup"
                      ? "Your business"
                      : mode === "forgot"
                        ? "Forgot password?"
                        : labels[mode]}
              </h2>
              {(login || register) && (
                <>
                  <button
                    className="google"
                    disabled={busy}
                    onClick={() =>
                      run(async () => {
                        check(
                          await auth.signIn.social({
                            provider: "google",
                            callbackURL: location.origin + "/",
                          }),
                        );
                      })
                    }
                  >
                    <b>G</b>Continue with Google
                  </button>
                  <div className="separator">or use email</div>
                </>
              )}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  run(submit);
                }}
              >
                {(register || mode === "setup") && (
                  <label>
                    Business name
                    <input
                      required
                      maxLength={90}
                      autoComplete="organization"
                      value={business}
                      onChange={(e) => B(e.target.value)}
                    />
                  </label>
                )}
                {mode === "setup" && (
                  <>
                    <p>New workspaces start with a sample catalogue.</p>
                    <label className="claim">
                      <input
                        type="checkbox"
                        checked={claim}
                        onChange={(e) => C(e.target.checked)}
                      />
                      Link the original owner workspace
                    </label>
                    {claim && (
                      <label>
                        Previous owner password
                        <input
                          required
                          type="password"
                          value={owner}
                          onChange={(e) => O(e.target.value)}
                        />
                      </label>
                    )}
                  </>
                )}
                {(login || register || mode === "forgot") && (
                  <label>
                    Email address
                    <input
                      type="email"
                      required
                      autoComplete="email"
                      value={email}
                      onChange={(e) => E(e.target.value)}
                    />
                  </label>
                )}
                {(mode === "verify" || mode === "reset") && (
                  <label>
                    Enter the code emailed to {email}
                    <input
                      required
                      autoComplete="one-time-code"
                      inputMode="numeric"
                      value={otp}
                      onChange={(e) => D(e.target.value.trim())}
                    />
                  </label>
                )}
                {(login || register || mode === "reset") && (
                  <label>
                    {mode === "reset" ? "New password" : "Password"}
                    <input
                      required
                      type="password"
                      placeholder={login ? "" : "At least 10 characters"}
                      minLength={login ? 1 : 10}
                      maxLength={128}
                      autoComplete={login ? "current-password" : "new-password"}
                      value={password}
                      onChange={(e) => P(e.target.value)}
                    />
                  </label>
                )}
                {login && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => go("forgot")}
                  >
                    Forgot password?
                  </button>
                )}
                {notice && <p role="alert">{notice}</p>}
                <button className="ink" disabled={busy}>
                  {busy ? "Please wait…" : labels[mode]}
                  <ArrowRight />
                </button>
              </form>
              {mode === "verify" && (
                <button
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      check(
                        await auth.emailOtp.sendVerificationOtp({
                          email,
                          type: "email-verification",
                        }),
                      );
                      N("New code requested.");
                    })
                  }
                >
                  Resend code
                </button>
              )}
              {mode !== "setup" && (
                <button
                  disabled={busy}
                  onClick={() => go(login ? "register" : "login")}
                >
                  {login
                    ? "New here? Create account"
                    : register
                      ? "Already registered? Sign in"
                      : "Back to sign in"}
                </button>
              )}
            </section>
          </div>
        )}
      </div>
    </>
  );
}
