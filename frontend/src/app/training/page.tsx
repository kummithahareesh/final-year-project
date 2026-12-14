"use client";

import React, { useEffect, useState } from "react";
import { DatasetManager } from "../dataset-manager";
import { API } from "../api-base";


export default function TrainingCenter() {
  const [datasets, setDatasets] = useState<any[]>([]);
  const [jobs, setJobs] = useState<any[]>([]);
  const [models, setModels] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [detail, setDetail] = useState<any>(null);
  const [config, setConfig] = useState({ n_estimators: 300, max_depth: 6, learning_rate: 0.05, random_seed: 42 });
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      const [d, j, m] = await Promise.all([
        fetch(`${API}/api/v1/datasets`, { credentials: "include" }).then(r => r.json()),
        fetch(`${API}/api/v1/training/jobs`, { credentials: "include" }).then(r => r.json()),
        fetch(`${API}/api/v1/models`, { credentials: "include" }).then(r => r.json()),
      ]);
      if (d.detail || j.detail || m.detail) throw new Error(j.detail?.message ?? "Administrator permission is required");
      setDatasets(d.items ?? []);
      setJobs(j.items ?? []);
      setModels(m.items ?? []);
      if (!selectedId) setSelectedId((d.items ?? []).find((item: any) => item.dataset_type === "url" && item.status === "approved")?.id ?? "");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Training data could not be loaded");
    }
  }

  useEffect(() => { const timer = window.setTimeout(() => { void load(); }, 0); return () => window.clearTimeout(timer); }, []);
  useEffect(() => {
    if (!jobs.some(job => job.status === "queued" || job.status === "running")) return;
    const timer = window.setInterval(() => { void load(); }, 2500);
    return () => window.clearInterval(timer);
  }, [jobs]);

  async function startTraining(event: React.FormEvent) {
    event.preventDefault(); setBusy(true); setMessage("");
    try {
      const response = await fetch(`${API}/api/v1/training/jobs`, { method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ dataset_id: selectedId, ...config }) });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail?.message ?? "Training job could not be queued");
      setMessage(`Queued job ${body.id}. The worker will update this page from saved job state.`);
      await load();
    } catch (error) { setMessage(error instanceof Error ? error.message : "Training request failed"); }
    finally { setBusy(false); }
  }

  async function showDetail(id: string) {
    const response = await fetch(`${API}/api/v1/training/jobs/${id}`, { credentials: "include" });
    const body = await response.json();
    if (!response.ok) { setMessage(body.detail?.message ?? "Could not load job details"); return; }
    setDetail(body);
  }

  async function jobAction(id: string, action: "cancel" | "activate" | "rollback") {
    setBusy(true);
    try {
      const response = await fetch(`${API}/api/v1/${action === "cancel" ? "training/jobs" : "models"}/${id}/${action}`, { method: "POST", credentials: "include" });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail?.message ?? `Could not ${action} item`);
      setMessage(`${action === "cancel" ? "Cancellation requested" : `Model ${action}d`}: ${id}`);
      await load();
    } catch (error) { setMessage(error instanceof Error ? error.message : "Action failed"); }
    finally { setBusy(false); }
  }

  const approved = datasets.filter(dataset => dataset.dataset_type === "url" && dataset.status === "approved");
  return <main className="page-content">
    <section className="panel-shell">
      <div className="eyebrow">Administrator tools</div><h1>URL model training center</h1>
      <p className="muted">Training runs in the separate MongoDB-polling worker. Data is split by registered domain into train, validation, and held-out test sets. A completed model stays a candidate until an administrator activates it.</p>
      <DatasetManager onChanged={() => void load()} />
      <form className="card" onSubmit={startTraining}>
        <div className="field"><label htmlFor="train-set">Approved URL dataset</label><select id="train-set" value={selectedId} onChange={event => setSelectedId(event.target.value)}><option value="">Choose a validated dataset</option>{approved.map(dataset => <option key={dataset.id} value={dataset.id}>{dataset.name} · {dataset.format}</option>)}</select>{approved.length === 0 && <p className="muted">No approved URL dataset. Use the Training data panel above to upload a CSV and confirm its columns and labels.</p>}</div>
        <div className="grid">
          <div className="field"><label htmlFor="estimators">Trees (50–2000)</label><input id="estimators" type="number" min="50" max="2000" value={config.n_estimators} onChange={event => setConfig({ ...config, n_estimators: Number(event.target.value) })}/></div>
          <div className="field"><label htmlFor="depth">Maximum depth (2–14)</label><input id="depth" type="number" min="2" max="14" value={config.max_depth} onChange={event => setConfig({ ...config, max_depth: Number(event.target.value) })}/></div>
          <div className="field"><label htmlFor="rate">Learning rate (0.001–0.5)</label><input id="rate" type="number" min="0.001" max="0.5" step="0.005" value={config.learning_rate} onChange={event => setConfig({ ...config, learning_rate: Number(event.target.value) })}/></div>
          <div className="field"><label htmlFor="seed">Random seed</label><input id="seed" type="number" min="0" max="2147483647" value={config.random_seed} onChange={event => setConfig({ ...config, random_seed: Number(event.target.value) })}/></div>
        </div>
        <button className="button" disabled={busy || !selectedId}>Start URL training</button>
      </form>
      {message && <p role="status" className="status">{message}</p>}
      <h2>Training jobs</h2>
      {jobs.map(job => <article className="card" key={job.id}><div className="split"><div><strong>{job.job_type} · {job.status}</strong><p className="muted">Dataset {job.dataset_id} · {new Date(job.created_at).toLocaleString()}</p><p className="muted">Worker-reported progress: {Math.round((job.progress ?? 0) * 100)}%</p></div><div className="actions"><button className="button secondary" onClick={() => void showDetail(job.id)}>Logs and metrics</button>{["queued", "running"].includes(job.status) && <button className="button secondary" disabled={busy} onClick={() => void jobAction(job.id, "cancel")}>Cancel</button>}</div></div>{job.metrics && <pre className="status">{JSON.stringify(job.metrics, null, 2)}</pre>}</article>)}
      {detail && <article className="card"><h3>Job detail · {detail.status}</h3><pre className="status">{JSON.stringify(detail, null, 2)}</pre></article>}
      <h2>Model registry</h2>
      <p className="muted">Review measured held-out metrics before activation. Rollback activates a previously archived URL model.</p>
      {models.map(model => <article className="card" key={model.id}><div className="split"><div><strong>{model.model_type} · {model.status}</strong><p className="muted">Dataset {model.dataset_id}</p></div><div className="actions">{model.status === "candidate" && <button className="button" disabled={busy} onClick={() => void jobAction(model.id, "activate")}>Activate</button>}{model.status === "archived" && <button className="button secondary" disabled={busy} onClick={() => void jobAction(model.id, "rollback")}>Rollback</button>}</div></div><pre className="status">{JSON.stringify(model.metrics, null, 2)}</pre></article>)}
    </section>
  </main>;
}
