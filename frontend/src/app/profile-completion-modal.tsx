"use client";

import { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, ShieldCheck } from "lucide-react";
import { API } from "./api-base";

type Account = { role?: string; roles?: string[] };

export function ProfileCompletionModal({ onComplete }: { onComplete: (user: Account) => void }) {
  const [step, setStep] = useState(1);
  const [form, setForm] = useState({ first_name: "", last_name: "", display_name: "", profession_type: "", age: "", college: "", course: "", job_title: "", company: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [nameAvailable, setNameAvailable] = useState<boolean | null>(null);
  const [nameSuggestions, setNameSuggestions] = useState<string[]>([]);
  const [checkingName, setCheckingName] = useState(false);
  const progress = step * 33.333;
  function update(key: keyof typeof form, value: string) { setForm(current => ({ ...current, [key]: value })); setError(""); }
  useEffect(() => {
    setCheckingName(false);
    const name = form.display_name.trim();
    const firstName = form.first_name.trim();
    const lastName = form.last_name.trim();
    setNameAvailable(null);
    setNameSuggestions([]);
    if (name.length < 2 || !firstName || !lastName) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setCheckingName(true);
      try {
        const params = new URLSearchParams({ name, first_name: firstName, last_name: lastName });
        const response = await fetch(`${API}/api/v1/auth/display-name-options?${params}`, { credentials: "include", signal: controller.signal });
        if (!response.ok) return;
        const options = await response.json();
        setNameAvailable(options.available);
        setNameSuggestions(options.suggestions ?? []);
      } catch { /* The profile submit endpoint remains the authoritative check. */ }
      finally { if (!controller.signal.aborted) setCheckingName(false); }
    }, 350);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [form.display_name, form.first_name, form.last_name]);
  function next() {
    if (step === 1) {
      if (!form.first_name.trim() || !form.last_name.trim() || form.display_name.trim().length < 2) { setError("Enter your first name, last name, and a display name with at least 2 characters."); return; }
      if (nameAvailable === false) { setError("That display name is already in use. Choose one of the available suggestions."); return; }
      setStep(2);
      return;
    }
    if (form.profession_type !== "student" && form.profession_type !== "working_professional") { setError("Choose Student or Working Professional."); return; }
    const age = Number(form.age);
    if (!Number.isInteger(age) || age < 13 || age > 120) { setError("Enter an age between 13 and 120."); return; }
    setStep(3);
  }
  async function save() {
    setBusy(true); setError("");
    try {
      const response = await fetch(`${API}/api/v1/auth/complete-profile`, { method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...form, age: Number(form.age) }) });
      const body = await response.json();
      if (!response.ok) {
        if (Array.isArray(body.detail?.suggestions)) { setNameSuggestions(body.detail.suggestions); setNameAvailable(false); setStep(1); }
        throw new Error(body.detail?.message ?? "Your profile could not be saved.");
      }
      onComplete(body.user);
    } catch (caught) { setError(caught instanceof Error ? caught.message : "Your profile could not be saved."); }
    finally { setBusy(false); }
  }
  return <div className="profile-modal-backdrop">
    <section className="profile-modal" role="dialog" aria-modal="true" aria-labelledby="profile-modal-title" aria-describedby="profile-modal-description">
      <div className="profile-modal-icon"><ShieldCheck size={25}/></div>
      <div className="eyebrow">PROFILE SETUP · STEP {step} OF 3</div>
      <h2 id="profile-modal-title">Complete Your Profile</h2>
      <p id="profile-modal-description">Tell us a little about yourself to personalize your PhishGuard AI experience.</p>
      <div className="profile-progress" role="progressbar" aria-label="Profile completion progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(progress)}><span style={{ width: `${progress}%` }}/></div>
      {step === 1 && <div className="profile-form-grid">
        <label className="profile-field">First name<input autoFocus autoComplete="given-name" maxLength={80} value={form.first_name} onChange={e => update("first_name", e.target.value)} aria-required="true"/></label>
        <label className="profile-field">Last name<input autoComplete="family-name" maxLength={80} value={form.last_name} onChange={e => update("last_name", e.target.value)} aria-required="true"/></label>
        <label className="profile-field profile-field-wide">Display name<input autoComplete="nickname" maxLength={80} value={form.display_name} onChange={e => update("display_name", e.target.value)} aria-required="true" aria-describedby="display-name-status"/>
          <small id="display-name-status" className={nameAvailable === false ? "display-name-status taken" : "display-name-status"} role="status">{checkingName ? "Checking availability…" : nameAvailable === true ? "This display name is available." : nameAvailable === false ? "Already in use. Pick an available suggestion:" : "Choose a unique name. Suggestions are based on your name."}</small>
          {nameSuggestions.length > 0 && <div className="display-name-suggestions" aria-label="Available display name suggestions">{nameSuggestions.map(suggestion => <button type="button" key={suggestion} onClick={() => { update("display_name", suggestion); setNameAvailable(true); setNameSuggestions([]); }}>{suggestion}</button>)}</div>}
        </label>
      </div>}
      {step === 2 && <div className="profile-form-grid">
        <label className="profile-field profile-field-wide">Profession type<select value={form.profession_type} onChange={e => update("profession_type", e.target.value)} aria-required="true"><option value="">Choose one</option><option value="student">Student</option><option value="working_professional">Working Professional</option></select></label>
        <label className="profile-field profile-field-wide">Age<input type="number" inputMode="numeric" min={13} max={120} step={1} value={form.age} onChange={e => update("age", e.target.value)} aria-required="true"/><small>Enter a whole number from 13 to 120.</small></label>
      </div>}
      {step === 3 && <div className="profile-form-grid">
        {form.profession_type === "student" ? <>
          <label className="profile-field profile-field-wide">College or university <span>(optional)</span><input maxLength={160} value={form.college} onChange={e => update("college", e.target.value)}/></label>
          <label className="profile-field profile-field-wide">Course or degree <span>(optional)</span><input maxLength={120} value={form.course} onChange={e => update("course", e.target.value)}/></label>
        </> : <>
          <label className="profile-field profile-field-wide">Job title <span>(optional)</span><input maxLength={120} value={form.job_title} onChange={e => update("job_title", e.target.value)}/></label>
          <label className="profile-field profile-field-wide">Company name <span>(optional)</span><input maxLength={160} value={form.company} onChange={e => update("company", e.target.value)}/></label>
        </>}
        <p className="profile-privacy-note">Your profile details stay within your account. You can update them later.</p>
      </div>}
      {error && <p className="login-error" role="alert">{error}</p>}
      <div className="profile-modal-actions">{step > 1 && <button type="button" className="button ghost" disabled={busy} onClick={() => { setStep(value => value - 1); setError(""); }}><ArrowLeft size={16}/>Back</button>}{step < 3 ? <button type="button" className="button" onClick={next}>Continue <ArrowRight size={16}/></button> : <button type="button" className="button" disabled={busy} onClick={() => void save()}>{busy ? "Saving securely…" : <>Save profile and continue <ArrowRight size={16}/></>}</button>}</div>
      <div className="login-auth-foot"><ShieldCheck size={15}/> Profile completion is required to enter your workspace</div>
    </section>
  </div>;
}
