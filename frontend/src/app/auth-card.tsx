"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Script from "next/script";
import { ArrowRight, Eye, EyeOff, Fingerprint, LockKeyhole, Mail, UserRound } from "lucide-react";
import { API } from "./api-base";

const FRONTEND_GOOGLE_CLIENT_ID = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID ?? "";
type Mode = "login" | "register" | "forgot" | "reset" | "initial-password";
type Account = { role?: string; roles?: string[]; profile_completed?: boolean; must_change_password?: boolean };

declare global {
  interface Window {
    google?: { accounts: { id: { initialize: (options: { client_id: string; callback: (response: { credential?: string }) => void }) => void; renderButton: (element: HTMLElement, options: Record<string, string | number>) => void } } };
  }
}

function GoogleIdentityButton({ clientId, onCredential }: { clientId: string; onCredential: (token: string) => void }) {
  const host = useRef<HTMLDivElement>(null);
  const render = useCallback(() => {
    if (!host.current || !window.google?.accounts.id) return;
    host.current.replaceChildren();
    window.google.accounts.id.initialize({ client_id: clientId, callback: response => { if (response.credential) onCredential(response.credential); } });
    window.google.accounts.id.renderButton(host.current, { type: "standard", theme: "outline", size: "large", text: "continue_with", shape: "rectangular", width: 390, logo_alignment: "left" });
  }, [clientId, onCredential]);
  return <><Script src="https://accounts.google.com/gsi/client" strategy="afterInteractive" onReady={render}/><div ref={host} className="google-identity-host"/></>;
}

function roleDestination(user?: Account) { return user?.role === "admin" || user?.roles?.includes("ADMIN") ? "/admin" : "/"; }

export function AuthCard() {
  const [mode, setMode] = useState<Mode>("login");
  const [state, setState] = useState({ loading: true, signedIn: false, mock: false, google: false, googleClientId: "", submitting: false, error: "", message: "" });
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [resetToken, setResetToken] = useState("");
  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 8000);
    const token = new URLSearchParams(window.location.hash.replace(/^#/, "")).get("reset");
    if (token) { setResetToken(token); setMode("reset"); }
    fetch(`${API}/api/v1/auth/me`, { credentials: "include", cache: "no-store", signal: controller.signal }).then(response => {
      if (!response.ok) throw new Error("The sign-in service is unavailable.");
      return response.json();
    }).then(body => {
      if (!active) return;
      const user = body.user as Account | null;
      setState(current => ({ ...current, loading: false, signedIn: Boolean(user), mock: false, google: Boolean(body.google_auth_enabled && (FRONTEND_GOOGLE_CLIENT_ID || body.google_client_id)), googleClientId: FRONTEND_GOOGLE_CLIENT_ID || body.google_client_id || "" }));
      if (user?.must_change_password) setMode("initial-password");
      else if (user && !user.profile_completed) window.location.replace(roleDestination(user));
      else if (user) window.location.replace(roleDestination(user));
    }).catch(() => { if (active) setState(current => ({ ...current, loading: false, error: "Could not connect to the sign-in service. Check that the API is running, then retry." })); }).finally(() => window.clearTimeout(timeout));
    return () => { active = false; window.clearTimeout(timeout); controller.abort(); };
  }, []);

  function switchMode(value: Mode) { setMode(value); setState(current => ({ ...current, error: "", message: "" })); }
  function goToApplication(user?: Account) { window.location.assign(roleDestination(user)); }

  const googleCredential = useCallback(async (credential: string) => {
    setState(current => ({ ...current, submitting: true, error: "", message: "" }));
    try {
      const response = await fetch(`${API}/api/v1/auth/google`, { method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ credential }) });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail?.message ?? "Google sign-in could not be verified.");
      if (body.user?.must_change_password) { setMode("initial-password"); setPassword(""); setState(current => ({ ...current, submitting: false, signedIn: true, error: "" })); return; }
      goToApplication(body.user);
    } catch (error) { setState(current => ({ ...current, submitting: false, error: error instanceof Error ? error.message : "Google sign-in failed." })); }
  }, []);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (mode === "register" && password !== confirmPassword) { setState(current => ({ ...current, error: "Password and Confirm Password must match." })); return; }
    setState(current => ({ ...current, submitting: true, error: "", message: "" }));
    let endpoint = "";
    let payload: Record<string, string> = {};
    if (mode === "login") { endpoint = "/api/v1/auth/password/login"; payload = { email, password }; }
    if (mode === "register") { endpoint = "/api/v1/auth/register"; payload = { email, name, password, confirm_password: confirmPassword }; }
    if (mode === "forgot") { endpoint = "/api/v1/auth/password/forgot"; payload = { email }; }
    if (mode === "reset") { endpoint = "/api/v1/auth/password/reset"; payload = { token: resetToken, password }; }
    if (mode === "initial-password") { endpoint = "/api/v1/auth/change-initial-password"; payload = { current_password: password, new_password: newPassword }; }
    try {
      const response = await fetch(`${API}${endpoint}`, { method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail?.message ?? "Authentication could not be completed.");
      if (mode === "forgot") { setState(current => ({ ...current, submitting: false, message: body.message ?? "If an account can be reset, an email will be sent." })); return; }
      if (mode === "reset") { setState(current => ({ ...current, submitting: false, message: body.message ?? "Password reset. Sign in with your new password." })); setMode("login"); setPassword(""); window.history.replaceState({}, "", "/login"); return; }
      if (mode === "register") { setPassword(""); setConfirmPassword(""); setMode("login"); setState(current => ({ ...current, submitting: false, message: body.message ?? "Account created successfully. Sign in to continue." })); return; }
      if (mode === "initial-password") { goToApplication(body.user); return; }
      if (body.user?.must_change_password) { setMode("initial-password"); setNewPassword(""); setState(current => ({ ...current, submitting: false, signedIn: true })); return; }
      if (body.user) { goToApplication(body.user); return; }
      setState(current => ({ ...current, submitting: false, error: "The server did not establish a session." }));
    } catch (error) { setState(current => ({ ...current, submitting: false, error: error instanceof Error ? error.message : "Authentication failed." })); }
  }

  const title = mode === "register" ? "Create your account" : mode === "forgot" ? "Reset your password" : mode === "reset" ? "Choose a new password" : mode === "initial-password" ? "Change your initial password" : state.signedIn ? "You’re signed in." : "Sign in to PhishGuard AI";
  const description = mode === "register" ? "Create a secure account to continue to your workspace." : mode === "forgot" ? "We’ll send a one-time reset link if email recovery is configured." : mode === "reset" ? "Choose a new password for your PhishGuard account." : mode === "initial-password" ? "For your security, replace the administrator setup password before continuing." : state.signedIn ? "Your secure account is ready." : "Access your account to analyze websites, view your history, and stay protected.";
  return <section className="auth-card login-auth-card" aria-labelledby="login-title">
    <h2 id="login-title">{title.replace(" AI", "")} {(mode === "login" || mode === "initial-password") && <span>AI</span>}</h2>
    <p className="auth-description">{description}</p>
    {state.loading ? <div className="login-message" role="status">Checking your secure session…</div> : state.signedIn && mode !== "initial-password" ? <a className="login-submit" href={roleDestination()}>Open workspace <ArrowRight size={17}/></a> : <>
      {mode === "login" && <>
        {state.google && state.googleClientId ? <GoogleIdentityButton clientId={state.googleClientId} onCredential={googleCredential}/> : <div className="login-google-unavailable">Google sign-in is not configured. Set the same web client ID in the frontend and backend environment.</div>}
        <button type="button" className="login-email-switch" onClick={()=>document.getElementById("login-email")?.focus()}><Mail size={19}/>Sign in with Email <ArrowRight size={17}/></button>
        <div className="login-divider"><span/>OR<span/></div>
      </>}
      <form className="login-form" onSubmit={submit}>
        {mode === "register" && <label className="login-field"><span>Full name</span><span className="login-input"><UserRound size={18}/><input required autoComplete="name" maxLength={120} value={name} onChange={event=>setName(event.target.value)} placeholder="Your name"/></span></label>}
        {(mode === "login" || mode === "register" || mode === "forgot") && <label className="login-field"><span>Email address</span><span className="login-input"><Mail size={18}/><input id="login-email" required type="email" autoComplete="email" maxLength={254} value={email} onChange={event=>setEmail(event.target.value)} placeholder="Enter your email"/></span></label>}
        {mode !== "forgot" && mode !== "initial-password" && <label className="login-field"><span>{mode === "reset" ? "New password" : "Password"}</span><span className="login-input"><LockKeyhole size={18}/><input required type={showPassword ? "text" : "password"} autoComplete={mode === "register" || mode === "reset" ? "new-password" : "current-password"} minLength={mode === "login" ? 1 : mode === "register" ? 7 : 12} maxLength={128} value={password} onChange={event=>setPassword(event.target.value)} placeholder={mode === "login" ? "Enter your password" : mode === "register" ? "At least 7 characters" : "At least 12 characters"}/><button type="button" className="password-toggle" onClick={()=>setShowPassword(value=>!value)} aria-label={showPassword ? "Hide password" : "Show password"}>{showPassword ? <EyeOff size={18}/> : <Eye size={18}/>}</button></span></label>}
        {mode === "register" && <label className="login-field"><span>Confirm password</span><span className="login-input"><LockKeyhole size={18}/><input required type={showPassword ? "text" : "password"} autoComplete="new-password" minLength={7} maxLength={128} value={confirmPassword} onChange={event=>setConfirmPassword(event.target.value)} placeholder="Enter your password again"/></span></label>}
        {mode === "initial-password" && <>
          <label className="login-field"><span>Initial password</span><span className="login-input"><LockKeyhole size={18}/><input required type={showPassword ? "text" : "password"} autoComplete="current-password" value={password} onChange={event=>setPassword(event.target.value)} placeholder="Enter the one-time setup password"/></span></label>
          <label className="login-field"><span>New password</span><span className="login-input"><LockKeyhole size={18}/><input required type="password" autoComplete="new-password" minLength={12} maxLength={128} value={newPassword} onChange={event=>setNewPassword(event.target.value)} placeholder="At least 12 characters"/></span></label>
        </>}
        {mode === "login" && <button type="button" className="forgot-link" onClick={()=>switchMode("forgot")}>Forgot password?</button>}
        <button className="login-submit" disabled={state.submitting}>{state.submitting ? "Please wait…" : mode === "login" ? <>Log in <ArrowRight size={18}/></> : mode === "register" ? <>Create account <ArrowRight size={18}/></> : mode === "forgot" ? <>Send reset link <ArrowRight size={18}/></> : mode === "reset" ? <>Reset password <ArrowRight size={18}/></> : <>Update password <ArrowRight size={18}/></>}</button>
      </form>
      {state.error && <p className="login-error" role="alert">{state.error}</p>}{state.message && <p className="login-message" role="status">{state.message}</p>}
      {mode === "login" && <p className="login-switch">Don’t have an account? <button type="button" onClick={()=>switchMode("register")}>Sign up</button></p>}
      {mode !== "login" && mode !== "initial-password" && <p className="login-switch"><button type="button" onClick={()=>switchMode("login")}>Back to sign in</button></p>}
    </>}
    <div className="login-auth-foot"><Fingerprint size={15}/> Protected with secure server-managed sessions</div>
  </section>;
}
