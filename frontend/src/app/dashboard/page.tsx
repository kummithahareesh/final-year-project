"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Activity, ArrowRight, CircleAlert, FileClock, FileSearch, Link2, MessageCircle, ScanLine, ShieldCheck, Sparkles } from "lucide-react";
import { API } from "../api-base";

type Analysis = { id: string; mode: string; status: string; label?: string | null; risk_score?: number | null; created_at: string; factors?: string[] };

export default function Dashboard() {
  const [state, setState] = useState<{ user?: { email: string; name?: string; roles?: string[] }; history: Analysis[]; total: number; mock?: boolean; google?: boolean; models?: { url: boolean; screenshot: boolean }; error?: string; loading: boolean }>({ history: [], total: 0, loading: true });
  async function refresh() {
    try {
      const [m, h, health] = await Promise.all([
        fetch(`${API}/api/v1/auth/me`, { credentials: "include" }).then(r => r.json()),
        fetch(`${API}/api/v1/analyses?limit=20`, { credentials: "include" }).then(r => r.json()),
        fetch(`${API}/health`).then(r => r.json()).catch(() => null),
      ]);
      if (!m.user) { window.location.replace("/login"); return; }
      setState({ user: m.user, history: h.items ?? [], total: h.total ?? 0, mock: m.mock_auth_enabled, google: m.google_auth_enabled, models: health?.models, loading: false });
    } catch { setState(current => ({ ...current, error: "API unavailable. Check that the backend and MongoDB are running.", loading: false })); }
  }
  useEffect(() => { const timer = window.setTimeout(() => { void refresh(); }, 0); return () => window.clearTimeout(timer); }, []);
  async function logout() { await fetch(`${API}/api/v1/auth/logout`, { method: "POST", credentials: "include" }); await refresh(); }
  const phishing = state.history.filter(row => row.label === "Likely phishing").length;
  const suspicious = state.history.filter(row => row.label === "Suspicious").length;
  const completed = state.history.filter(row => row.status === "completed").length;
  return <main className="page-content">
    <section className="hero" style={{ minHeight: 210, gridTemplateColumns: "1fr auto" }}><div><div className="eyebrow">Personal workspace</div><h1 style={{ fontSize: "clamp(34px,4vw,48px)" }}>Welcome back{state.user?.name ? `, ${state.user.name.split(" ")[0]}` : ""}.</h1><p className="hero-copy">Your analysis history and model availability, all in one place.</p></div><div className="hero-visual" aria-hidden="true"><div className="hero-visual-inner" style={{ width: 145, height: 145 }}><ShieldCheck size={70}/></div></div></section>
    {state.error && <p className="status error" role="alert">{state.error}</p>}
    {!state.user && <section className="card split" style={{ marginTop: 16 }}><div><h2 style={{ margin: "0 0 5px" }}>Sign in to your workspace</h2><p className="muted" style={{ margin: 0 }}>Access your private reports and saved analyses.</p></div><Link className="button" href="/login">Sign in <ArrowRight size={16}/></Link></section>}
    {state.user && <>
      <div className="section-heading"><div><h2>Overview</h2><p>Signed in as {state.user.email} · {state.user.roles?.join(", ") || "USER"}</p></div><button className="button ghost" onClick={() => void logout()}>Sign out</button></div>
      <section className="grid">
        <article className="card stat-card"><div className="stat-top"><span>Total analyses</span><span className="stat-icon"><FileSearch size={18}/></span></div><div className="stat-value">{state.total}</div><div className="stat-note">Saved in your account</div></article>
        <article className="card stat-card"><div className="stat-top"><span>Likely phishing</span><span className="stat-icon" style={{ color: "#ff8897" }}><CircleAlert size={18}/></span></div><div className="stat-value">{phishing}</div><div className="stat-note">Among the latest {state.history.length} results</div></article>
        <article className="card stat-card"><div className="stat-top"><span>Suspicious</span><span className="stat-icon" style={{ color: "#ffd16e" }}><Activity size={18}/></span></div><div className="stat-value">{suspicious}</div><div className="stat-note">Among the latest {state.history.length} results</div></article>
        <article className="card stat-card"><div className="stat-top"><span>Models available</span><span className="stat-icon"><Sparkles size={18}/></span></div><div className="stat-value">{state.models ? Number(state.models.url) + Number(state.models.screenshot) : "—"}/2</div><div className="stat-note">URL and screenshot model slots</div></article>
      </section>
      <div className="grid" style={{ gridTemplateColumns: "minmax(0,1.6fr) minmax(250px,.8fr)" }}>
        <section className="card"><div className="section-heading" style={{ marginTop: 0 }}><div><h2>Recent analyses</h2><p>Latest saved assessments · {completed} completed in this view</p></div><Link href="/analyze" className="pill neutral">New analysis <ArrowRight size={13}/></Link></div>
          {state.loading ? <p className="empty-state">Loading your workspace…</p> : state.history.length === 0 ? <div className="empty-state"><FileClock size={30}/><p>No analyses yet. Start with a URL, screenshot, or both.</p><Link className="button" href="/analyze">Create your first analysis</Link></div> : <div className="table-wrap"><table><thead><tr><th>Mode</th><th>Assessment</th><th>Risk score</th><th>Submitted</th></tr></thead><tbody>{state.history.map(row => <tr key={row.id}><td><span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>{row.mode === "url" ? <Link2 size={14}/> : row.mode === "screenshot" ? <ScanLine size={14}/> : <Sparkles size={14}/>} {row.mode}</span></td><td><span className={`pill ${row.label === "Likely phishing" ? "danger" : row.label === "Suspicious" ? "warn" : row.status === "unavailable" ? "neutral" : ""}`}>{row.label ?? "Model unavailable"}</span></td><td>{row.risk_score == null ? "—" : `${row.risk_score}/100`}</td><td>{new Date(row.created_at).toLocaleString()}</td></tr>)}</tbody></table></div>}
        </section>
        <aside className="card"><div className="panel-title"><ShieldCheck size={19}/> Quick actions</div><div style={{ display: "grid", gap: 10 }}><Link className="button secondary" href="/analyze"><Link2 size={17}/> Analyze a URL <ArrowRight size={15}/></Link><Link className="button secondary" href="/analyze"><ScanLine size={17}/> Upload a screenshot <ArrowRight size={15}/></Link><Link className="button secondary" href="/feedback"><MessageCircle size={17}/> Feedback forum <ArrowRight size={15}/></Link>{state.user?.roles?.includes("ADMIN") && <Link className="button secondary" href="/admin"><Sparkles size={17}/> Admin portal <ArrowRight size={15}/></Link>}</div><div className="status"><strong>Model readiness</strong><p style={{ marginBottom: 0 }}>URL: {state.models?.url ? "available" : "not activated"}<br/>Screenshot: {state.models?.screenshot ? "available" : "not activated"}</p></div><p className="muted" style={{ fontSize: 12 }}>Results depend on installed, evaluated model artifacts. No score is generated when a required model is missing.</p></aside>
      </div>
    </>}
  </main>;
}
