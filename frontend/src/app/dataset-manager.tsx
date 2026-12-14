"use client";

import React, { useEffect, useState } from "react";
import { ArrowDownToLine, Database, FileUp, RefreshCw, ScanSearch } from "lucide-react";
import { API } from "./api-base";


export function DatasetManager({ onChanged }: { onChanged?: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [items, setItems] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [report, setReport] = useState<any>(null);
  const [datasetType, setDatasetType] = useState("url");
  const [urlColumn, setUrlColumn] = useState("url");
  const [labelColumn, setLabelColumn] = useState("label");
  const [phishingLabel, setPhishingLabel] = useState("phishing");
  const [legitimateLabel, setLegitimateLabel] = useState("legitimate");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function refresh() {
    const response = await fetch(`${API}/api/v1/datasets`, { credentials: "include" });
    const body = await response.json();
    if (!response.ok) throw new Error(body.detail?.message ?? "Could not load training datasets");
    setItems(body.items ?? []); onChanged?.();
  }
  useEffect(() => { let active = true; fetch(`${API}/api/v1/datasets`, { credentials: "include" }).then(async response => { const body = await response.json(); if (!response.ok) throw new Error(body.detail?.message ?? "Admin access required to manage training data"); if (active) setItems(body.items ?? []); }).catch(error => { if (active) setMessage(error instanceof Error ? error.message : "Datasets could not be loaded"); }); return () => { active = false; }; }, []);

  async function upload(event: React.FormEvent) {
    event.preventDefault(); if (!file) return; setBusy(true); setMessage("");
    try { const data = new FormData(); data.append("file", file); data.append("name", name); data.append("dataset_type", datasetType); const response = await fetch(`${API}/api/v1/datasets/upload`, { method: "POST", credentials: "include", body: data }); const body = await response.json(); if (!response.ok) throw new Error(body.detail?.message ?? "Upload failed"); setMessage("Dataset stored. Inspect it to create a validation preview."); setFile(null); await refresh(); }
    catch (error) { setMessage(error instanceof Error ? error.message : "Upload failed"); }
    finally { setBusy(false); }
  }
  async function inspect(id: string) {
    setBusy(true); setSelectedId(id); setMessage("");
    try { const response = await fetch(`${API}/api/v1/datasets/${id}/preview`, { credentials: "include" }); const body = await response.json(); if (!response.ok) throw new Error(body.detail?.message ?? "Inspection failed"); setReport(body); setName(body.name); }
    catch (error) { setMessage(error instanceof Error ? error.message : "Inspection failed"); }
    finally { setBusy(false); }
  }
  async function validateMapping(event: React.FormEvent) {
    event.preventDefault(); setBusy(true); setMessage("");
    try { const response = await fetch(`${API}/api/v1/datasets/${selectedId}/validate`, { method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ dataset_type: "url", name, url_column: urlColumn, label_column: labelColumn, phishing_label: phishingLabel, legitimate_label: legitimateLabel }) }); const body = await response.json(); if (!response.ok) throw new Error(body.detail?.message ?? "Mapping validation failed"); setReport((current: any) => ({ ...current, validation: body.validation })); setMessage(`Ready for URL training: ${body.validation.valid_url_rows} valid rows across ${body.validation.distinct_registered_domains} registered domains.`); await refresh(); }
    catch (error) { setMessage(error instanceof Error ? error.message : "Mapping validation failed"); }
    finally { setBusy(false); }
  }

  return <section className="card dataset-panel"><div className="section-heading" style={{ marginTop: 0 }}><div><h2><Database size={18} style={{ display: "inline", marginRight: 8, color: "var(--cyan)" }}/>Training data</h2><p>Upload and validate labeled data for administrator-run model training.</p></div><button className="button ghost" onClick={() => void refresh().catch(error => setMessage(error.message))}><RefreshCw size={15}/>Refresh</button></div>
    <details className="dataset-upload"><summary><FileUp size={17}/>Upload a dataset</summary><form onSubmit={upload} className="dataset-upload-grid"><div className="field"><label htmlFor="dataset-name">Dataset name</label><input id="dataset-name" value={name} onChange={event => setName(event.target.value)} placeholder="Verified URL dataset"/></div><div className="field"><label htmlFor="dataset-type">Dataset type</label><select id="dataset-type" value={datasetType} onChange={event => setDatasetType(event.target.value)}><option value="url">URL classification</option><option value="screenshot">Screenshot classification</option><option value="hybrid">Matched hybrid evaluation</option></select></div><div className="field"><label htmlFor="dataset-file">CSV, XLSX, JSON, JSONL, or ZIP</label><input id="dataset-file" type="file" accept=".csv,.xlsx,.json,.jsonl,.zip" onChange={event => setFile(event.target.files?.[0] ?? null)}/></div><button className="button" disabled={busy || !file}>{busy ? "Uploading…" : "Upload dataset"}</button></form></details>
    {message && <p className="status" role="status">{message}</p>}
    {items.length === 0 ? <p className="muted">No uploaded datasets yet.</p> : <div className="table-wrap"><table><thead><tr><th>Dataset</th><th>Format</th><th>Size</th><th>Status</th><th>Preview</th></tr></thead><tbody>{items.map(item => <tr key={item.id}><td>{item.name}</td><td>{item.format.toUpperCase()}</td><td>{(item.size / 1024).toFixed(0)} KB</td><td><span className={`pill ${item.status === "approved" ? "" : "neutral"}`}>{item.status}</span></td><td><button className="button ghost" disabled={busy} onClick={() => void inspect(item.id)}><ScanSearch size={14}/>Inspect</button></td></tr>)}</tbody></table></div>}
    {report && <article className="status"><div className="split"><strong>Preview · {report.name}</strong><span>{report.validation.row_count ?? report.validation.file_count} rows/files</span></div><pre className="dataset-preview">{JSON.stringify(report.validation, null, 2)}</pre>{report.dataset_type === "url" && report.validation.columns && <form className="mapping-grid" onSubmit={validateMapping}><div className="field"><label htmlFor="url-col">URL column</label><select id="url-col" value={urlColumn} onChange={event => setUrlColumn(event.target.value)}>{report.validation.columns.map((column: string) => <option key={column}>{column}</option>)}</select></div><div className="field"><label htmlFor="label-col">Label column</label><select id="label-col" value={labelColumn} onChange={event => setLabelColumn(event.target.value)}>{report.validation.columns.map((column: string) => <option key={column}>{column}</option>)}</select></div><div className="field"><label htmlFor="phish-label">Exact phishing label</label><input id="phish-label" value={phishingLabel} onChange={event => setPhishingLabel(event.target.value)}/></div><div className="field"><label htmlFor="legit-label">Exact legitimate label</label><input id="legit-label" value={legitimateLabel} onChange={event => setLegitimateLabel(event.target.value)}/></div><button className="button" disabled={busy || !selectedId}>Validate mapping <ArrowDownToLine size={15}/></button></form>}</article>}
  </section>;
}
