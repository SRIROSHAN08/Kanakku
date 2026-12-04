import { FormEvent, useEffect, useState } from "react";
import { ArrowRight, LockKeyhole, Sparkles } from "lucide-react";
import { ApiError, apiRequest } from "../../shared/api/client";
import { User } from "../../shared/types";

type Props = { onAuthenticated: (user: User) => void };

export default function AuthPage({ onAuthenticated }: Props) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [googleEnabled, setGoogleEnabled] = useState(false);

  useEffect(() => {
    let active = true;
    apiRequest<{ google: boolean }>("/api/auth/providers")
      .then((providers) => {
        if (active) setGoogleEnabled(providers.google);
      })
      .catch((reason: unknown) => {
        if (active) setError(reason instanceof Error ? reason.message : "Could not load sign-in options.");
      });
    const authError = new URLSearchParams(window.location.search).get("auth_error");
    if (authError === "google_cancelled") setError("Google sign-in was cancelled.");
    if (authError === "google_failed") setError("Google sign-in could not be completed. Please try again.");
    if (authError) window.history.replaceState(null, "", window.location.pathname);
    return () => { active = false; };
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const user = await apiRequest<User>(`/api/auth/${mode === "login" ? "login" : "register"}`, {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      onAuthenticated(user);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not reach Kanakku. Please try again.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-brand-panel">
        <a className="brand auth-brand" href="/" aria-label="Kanakku home">
          <span className="brand-mark"><span /></span>
          <span>kanakku<span className="brand-dot">.</span></span>
        </a>
        <div className="auth-brand-message">
          <span className="auth-orbit"><Sparkles size={20} /></span>
          <p className="eyebrow">A CALMER WAY TO HANDLE MONEY</p>
          <h1>Your money,<br /><span>in balance.</span></h1>
          <p>One thoughtful place for your everyday finances, your goals, and the little things that add up.</p>
        </div>
        <span className="auth-privacy"><LockKeyhole size={13} /> Private to your account. Always.</span>
      </section>
      <section className="auth-form-panel">
        <div className="auth-form-wrap">
          <div className="auth-mobile-brand"><span className="brand-mark"><span /></span><strong>kanakku<span className="brand-dot">.</span></strong></div>
          <p className="eyebrow">{mode === "login" ? "WELCOME BACK" : "A FRESH START"}</p>
          <h2>{mode === "login" ? "Sign in to your space." : "Create your account."}</h2>
          <p className="auth-subtitle">{mode === "login" ? "Your finances are right where you left them." : "Your personal money space, ready when you are."}</p>
          {googleEnabled && (
            <>
              <button
                type="button"
                className="button button-light auth-google"
                onClick={() => window.location.assign("/api/auth/google/start")}
              >
                <span className="auth-google-mark" aria-hidden="true">G</span>
                Continue with Google
              </button>
              <div className="auth-divider"><span>or continue with email</span></div>
            </>
          )}
          <form onSubmit={submit} className="auth-form">
            <label className="form-label">Email address
              <input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="you@example.com" required />
            </label>
            <label className="form-label">Password
              <input type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} value={password} onChange={(event) => setPassword(event.target.value)} minLength={mode === "register" ? 12 : 1} placeholder={mode === "register" ? "At least 12 characters" : "Your password"} required />
            </label>
            {error && <div className="auth-error" role="alert">{error}</div>}
            <button type="submit" className="button button-dark auth-submit" disabled={submitting}>
              {submitting ? "One moment…" : mode === "login" ? "Sign in" : "Create account"} {!submitting && <ArrowRight size={16} />}
            </button>
          </form>
          <p className="auth-toggle">
            {mode === "login" ? "New to Kanakku?" : "Already have an account?"}
            <button onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(""); }}>
              {mode === "login" ? "Create an account" : "Sign in"}
            </button>
          </p>
          <p className="auth-footnote"><LockKeyhole size={12} /> Your financial data is private to your account.</p>
        </div>
      </section>
    </main>
  );
}
