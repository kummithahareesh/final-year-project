"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Activity, ArrowRight, Database, FileSearch, ShieldCheck, Sparkles, UsersRound } from "lucide-react";
import { API } from "../api-base";

type Metrics = { users: number; analyses: number; datasets: number; training_jobs: number; models: number };

export default function AdminPortal() {
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [message, setMessage] = useState("Loading protected administrator metrics…");
  useEffect(() => { let active = true; Promise.all([fetch(`${API}/api/v1/auth/me`, { credentials: "include" }).then(r => r.json()), fetch(`${API}/api/v1/admin/metrics`, { credentials: "include" }).then(async r => { const data = await r.json(); if (!r.ok) throw new Error(data.detail?.message ?? "Administrator access is required"); return data as Metrics; })]).then(([auth, data]) => { if (!active) return; if (!auth.user?.roles?.includes("ADMIN")) { setMessage("This portal is restricted to administrators."); return; } setMetrics(data); setMessage(""); }).catch(error => { if (active) setMessage(error instanceof Error ? error.message : "Metrics could not be loaded"); }); return () => { active = false; }; }, []);
  const cards = [{ label: "Users", value: metrics?.users, icon: UsersRound }, { label: "Analyses", value: metrics?.analyses, icon: FileSearch }, { label: "Datasets", value: metrics?.datasets, icon: Database }, { label: "Model versions", value: metrics?.models, icon: Sparkles }, { label: "Training jobs", value: metrics?.training_jobs, icon: Activity }];
  return <main className="page-content"><section className="hero" style={{ minHeight: 220, gridTemplateColumns: "1fr auto" }}><div><div className="eyebrow">Protected workspace · ADMIN</div><h1 style={{ fontSize: "clamp(34px,4vw,48px)" }}>Admin <span className="accent">portal.</span></h1><p className="hero-copy">Review live system counts and manage model operations with backend-enforced permissions.</p></div><div className="hero-visual"><div className="hero-visual-inner" style={{ width: 145, height: 145 }}><ShieldCheck size={70}/></div></div></section>
    {message && <div className="status" role="status">{message}</div>}
    <div className="section-heading"><div><h2>System overview</h2><p>Values are loaded from the protected API; no sample metrics are shown.</p></div><span className="pill neutral">Live data</span></div>
    <section className="grid">{cards.map(({ label, value, icon: Icon }) => <article className="card stat-card" key={label}><div className="stat-top"><span>{label}</span><span className="stat-icon"><Icon size={18}/></span></div><div className="stat-value">{value ?? "—"}</div><div className="stat-note">Current MongoDB records</div></article>)}</section>
    <section className="grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(250px,1fr))" }}><article className="card"><div className="panel-title"><Database size={19}/> Dataset management</div><p className="muted">Validate labeled URL data before using it for model training.</p><Link className="button secondary" href="/datasets">Open datasets <ArrowRight size={15}/></Link></article><article className="card"><div className="panel-title"><Sparkles size={19}/> Training & registry</div><p className="muted">Start background URL training jobs, inspect held-out metrics, and review candidate models.</p><Link className="button secondary" href="/training">Open training center <ArrowRight size={15}/></Link></article><article className="card"><div className="panel-title"><ShieldCheck size={19}/> Access control</div><p className="muted">Admin permissions are assigned by the backend from the verified Google account email allowlist.</p></article></section>
  </main>;
}
