"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Activity, ArrowRight, Check, CloudUpload, FileImage, Globe, Link2, LockKeyhole, ScanLine, ShieldCheck, Sparkles } from "lucide-react";
import { API } from "../api-base";

type Mode = "hybrid" | "url" | "screenshot";
type Analysis = { id: string; mode: string; status: string; label?: string | null; risk_score?: number | null; factors?: string[]; model_versions?: Record<string, string>; url_result?: { status: string; phishing_probability?: number; risk_factors?: string[] }; screenshot_result?: { status: string; phishing_probability?: number }; created_at?: string };

export default function Analyze() {
  const pathname = usePathname();
  const router = useRouter();
  const [mode, setMode] = useState<Mode>(pathname.endsWith("/url") ? "url" : pathname.endsWith("/screenshot") ? "screenshot" : "hybrid");
  const [url, setUrl] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Analysis | null>(null);
  const [error, setError] = useState("");

  useEffect(() => { if (!file) { setPreview(""); return; } const objectUrl = URL.createObjectURL(file); setPreview(objectUrl); return () => URL.revokeObjectURL(objectUrl); }, [file]);
  useEffect(() => { const next = pathname.endsWith("/url") ? "url" : pathname.endsWith("/screenshot") ? "screenshot" : "hybrid"; setMode(next); if (next === "url") setFile(null); }, [pathname]);
  function selectMode(value: Mode) { setMode(value); if (value === "url") setFile(null); router.push(value === "hybrid" ? "/analyze" : `/analyze/${value}`); }

  async function submit(event: React.FormEvent) {
    event.preventDefault(); setBusy(true); setError(""); setResult(null);
    try {
      const auth = await fetch(`${API}/api/v1/auth/me`, { credentials: "include" }).then(response => response.json());
      if (!auth.user) throw new Error("Please sign in from the dashboard before starting an analysis.");
      if (mode !== "screenshot" && !url.trim()) throw new Error("Enter the website URL for this analysis mode.");
      if (mode !== "url" && !file) throw new Error("Choose a page screenshot for this analysis mode.");
      let response: Response;
      if (mode === "hybrid") { const data = new FormData(); data.append("url", url); data.append("file", file!); response = await fetch(`${API}/api/v1/analyses/hybrid`, { method: "POST", credentials: "include", body: data }); }
      else if (mode === "url") response = await fetch(`${API}/api/v1/analyses/url`, { method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url }) });
      else { const data = new FormData(); data.append("file", file!); response = await fetch(`${API}/api/v1/analyses/screenshot`, { method: "POST", credentials: "include", body: data }); }
      const body = await response.json(); if (!response.ok) throw new Error(body.detail?.message ?? "Analysis could not be completed"); setResult(body);
    } catch (caught) { setError(caught instanceof Error ? caught.message : "Analysis could not be completed"); }
    finally { setBusy(false); }
  }

  const modeItems: { value: Mode; label: string; note: string; icon: typeof Link2 }[] = [
    { value: "url", label: "URL only", note: "Static link signals", icon: Link2 },
    { value: "screenshot", label: "Screenshot only", note: "Captured page image", icon: FileImage },
    { value: "hybrid", label: "Hybrid analysis", note: "Both signals together", icon: Sparkles },
  ];
  return <main className="page-content">
    <div className="analysis-layout">
      <section>
        <div className="mode-scene" data-mode={mode} aria-live="polite"><div className="eyebrow">{mode === "hybrid" ? "Hybrid analysis" : mode === "url" ? "URL analysis" : "Screenshot analysis"}</div><h1>{mode === "hybrid" ? <>A clearer view of <span className="accent">website risk.</span></> : mode === "url" ? <>Check the link <span className="accent">before you click.</span></> : <>Read the page’s <span className="accent">visual signals.</span></>}</h1><p>{mode === "hybrid" ? "Assess the link and captured page together. Each model runs independently; missing models are clearly reported." : mode === "url" ? "Inspect URL structure using static features. Your submitted address is never opened or crawled." : "Analyze a saved screenshot without loading the website in a browser."}</p></div>
        <form className="card" onSubmit={submit}>
          <h2 className="panel-title"><ScanLine size={20}/> Input information</h2>
          <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(230px,1fr))" }}>
            <div className="field"><label htmlFor="url"><Globe size={15} style={{ display: "inline", marginRight: 7, color: "var(--cyan)" }}/>Website URL {mode === "screenshot" ? "(optional)" : ""}</label><input id="url" type="url" placeholder="https://example.com" value={url} onChange={event => setUrl(event.target.value)} disabled={mode === "screenshot"}/><small className="muted">Only static URL features are evaluated. This app never opens the URL.</small></div>
            {mode !== "url" && <div className="field"><label htmlFor="shot"><FileImage size={15} style={{ display: "inline", marginRight: 7, color: "var(--cyan)" }}/>Website screenshot</label><label className="upload-zone" htmlFor="shot"><CloudUpload size={26}/><strong>{file ? file.name : "Drop an image here or browse"}</strong><span>PNG, JPG, JPEG, WEBP · max 50 MB</span>{preview && <img className="preview-image" src={preview} alt="Selected website screenshot preview"/>}<input id="shot" type="file" accept="image/png,image/jpeg,image/webp" onChange={event => setFile(event.target.files?.[0] ?? null)}/></label>{file && <button type="button" className="button ghost" style={{ marginTop: 8 }} onClick={() => setFile(null)}>Remove screenshot</button>}</div>}
          </div>
          <div className="field"><span className="field-label">Analysis mode</span><div className="mode-grid">{modeItems.map(({ value, label, note, icon: Icon }) => <label className="mode-option" key={value}><input type="radio" name="mode" value={value} checked={mode === value} onChange={() => selectMode(value)}/><Icon size={22}/><span><strong>{label}</strong><small>{note}</small></span></label>)}</div></div>
          <button className="button" disabled={busy}>{busy ? <><Activity size={17}/> Analyzing…</> : <><ScanLine size={17}/> Start {mode === "hybrid" ? "hybrid " : ""}analysis <ArrowRight size={16}/></>}</button>
          <div className="muted" style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 13, fontSize: 11 }}><LockKeyhole size={13}/> Your input is untrusted. Do not include passwords or sensitive information.</div>
        </form>
        {error && <p className="status error" role="alert">{error}</p>}
        {result && <section className="card" aria-live="polite" style={{ marginTop: 16 }}><div className="split"><h2 className="panel-title"><ShieldCheck size={20}/>Assessment result</h2><span className={`pill ${result.label === "Likely phishing" ? "danger" : result.label === "Suspicious" ? "warn" : "neutral"}`}>{result.label ?? "No classification"}</span></div><p className="muted">Status: {result.status} · {result.risk_score == null ? "No score available" : `Risk score ${result.risk_score}/100`}</p>{result.status !== "completed" && <p className="status">A model needed for this analysis is unavailable. No prediction was generated.</p>}{result.factors?.map(item => <p className="muted" key={item}>• {item}</p>)}{result.url_result && <p className="muted">URL model: {result.url_result.status}{result.url_result.phishing_probability != null && ` · ${(result.url_result.phishing_probability * 100).toFixed(1)}% phishing probability`}</p>}{result.screenshot_result && <p className="muted">Screenshot model: {result.screenshot_result.status}{result.screenshot_result.phishing_probability != null && ` · ${(result.screenshot_result.phishing_probability * 100).toFixed(1)}% phishing probability`}</p>}<p className="muted">Model versions: {Object.entries(result.model_versions ?? {}).map(([key, version]) => `${key} ${version}`).join(" · ") || "No active model"}</p><Link className="button secondary" href="/dashboard">View analysis history <ArrowRight size={15}/></Link></section>}
      </section>
      <aside className="aside-help"><article className="card info-panel"><h3><Activity size={18}/>How it works</h3><ol className="step-list"><li><span className="step-number">1</span>Enter the website URL</li><li><span className="step-number">2</span>Upload a screenshot if available</li><li><span className="step-number">3</span>Models assess inputs independently</li><li><span className="step-number">4</span>Review available risk signals</li></ol></article><article className="card info-panel"><h3><Sparkles size={18}/>Tips for useful results</h3><ul className="check-list"><li><span className="check-mark"><Check size={13}/></span>Use a clear, full-page screenshot</li><li><span className="check-mark"><Check size={13}/></span>Include the URL exactly as received</li><li><span className="check-mark"><Check size={13}/></span>Do not assume the image and URL match</li><li><span className="check-mark"><Check size={13}/></span>Never share passwords in screenshots</li></ul></article><article className="card info-panel"><h3><ShieldCheck size={18}/>Safety note</h3><p className="muted" style={{ fontSize: 12 }}>This is a risk assessment, not a guarantee. When in doubt, navigate to a service through a trusted bookmark or official app.</p></article></aside>
    </div>
  </main>;
}
