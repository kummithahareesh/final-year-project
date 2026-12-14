"use client";

import { useEffect, useRef, useState } from "react";
import { Activity, ArrowRight, Check, CloudUpload, Image, Link2, Network, Search, ShieldAlert, X } from "lucide-react";
import { API } from "./api-base";

type Mode = "url" | "screenshot" | "hybrid";
type Result = { id?: string; status: string; label?: string; risk_score?: number; factors?: string[]; model_versions?: Record<string,string> };

export function HomeScanner() {
  const [mode, setMode] = useState<Mode>("url");
  const [url, setUrl] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  useEffect(() => { if (!file) { setPreview(""); return; } const objectUrl = URL.createObjectURL(file); setPreview(objectUrl); return () => URL.revokeObjectURL(objectUrl); }, [file]);
  function selectFile(candidate?: File) {
    setError(""); setResult(null);
    if (!candidate) return;
    if (!candidate.type.match(/^image\/(png|jpeg|webp)$/)) { setError("Choose a PNG, JPG, JPEG, or WEBP image."); return; }
    if (candidate.size > 10 * 1024 * 1024) { setError("Screenshots must be 10 MB or smaller."); return; }
    setFile(candidate);
  }
  async function analyze(analysisMode: Mode) {
    setError(""); setResult(null);
    if (analysisMode !== "screenshot" && !url.trim()) { setError("Enter a website URL to analyze."); return; }
    if (analysisMode !== "url" && !file) { setError("Upload a screenshot for this analysis mode."); return; }
    setBusy(true);
    try {
      const auth = await fetch(`${API}/api/v1/auth/me`, { credentials: "include" }).then(r => r.json());
      if (!auth.user) { window.location.assign("/login?next=%2Fanalyze"); return; }
      let response: Response;
      if (analysisMode === "url") response = await fetch(`${API}/api/v1/analyses/url`, { method:"POST", credentials:"include", headers:{"Content-Type":"application/json"}, body:JSON.stringify({url}) });
      else { const data = new FormData(); if (analysisMode === "hybrid") data.append("url", url); data.append("file", file!); response = await fetch(`${API}/api/v1/analyses/${analysisMode}`, { method:"POST", credentials:"include", body:data }); }
      const body = await response.json(); if (!response.ok) throw new Error(body.detail?.message ?? "Analysis could not be completed."); setResult(body);
    } catch (caught) { setError(caught instanceof Error ? caught.message : "Analysis could not be completed."); }
    finally { setBusy(false); }
  }
  function submit(event: React.FormEvent) { event.preventDefault(); void analyze(mode); }
  const modes: { id: Mode; text: string; icon: typeof Link2 }[] = [{id:"url",text:"URL Analysis",icon:Link2},{id:"screenshot",text:"Screenshot Analysis",icon:Image},{id:"hybrid",text:"Hybrid Analysis",icon:Network}];
  return <form className={`home-scanner mode-${mode}`} onSubmit={submit}>
    <div className="scanner-tabs" role="tablist" aria-label="Analysis mode">{modes.map(({id,text,icon:Icon}) => <button type="button" role="tab" aria-selected={mode===id} className={mode===id?"active":""} key={id} onClick={()=>{setMode(id);setError("");setResult(null);}}><Icon size={21}/>{text}</button>)}</div>
    {mode !== "screenshot" && <div className="home-url-row"><div className="home-url-field"><Link2 size={21}/><input value={url} onChange={e=>setUrl(e.target.value)} type="url" aria-label="Website URL" placeholder="Paste a website URL to scan safely" autoComplete="url"/></div><button className="home-scan-button" type="submit" disabled={busy || mode !== "url"}>{busy ? <><Activity size={16}/> Analyzing…</> : <>Scan URL <ArrowRight size={17}/></>}</button></div>}
    {mode === "screenshot" && <div className="home-url-row"><div className="scanner-screenshot-only"><Image size={21}/><span>Analyze a captured website screenshot</span></div></div>}
    {mode !== "screenshot" && <div className="home-or"><span/>OR<span/></div>}
    <div className="home-upload" role="button" tabIndex={0} onClick={()=>inputRef.current?.click()} onKeyDown={e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();inputRef.current?.click();}}} onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();selectFile(e.dataTransfer.files[0]);}} aria-label="Upload website screenshot">
      {preview ? <><img src={preview} alt="Selected screenshot preview"/><div className="upload-picked"><Check size={16}/><span>{file?.name}</span><button type="button" aria-label="Remove screenshot" onClick={e=>{e.stopPropagation();setFile(null);}}><X size={16}/></button></div></> : <><CloudUpload size={30}/><div><strong>Upload website screenshot</strong><span>Drag and drop an image file here, or <button type="button" onClick={e=>{e.stopPropagation();inputRef.current?.click();}}>browse files</button></span><small>Supports: PNG, JPG, JPEG, WEBP (Max 10MB)</small></div>{mode === "screenshot" && <button className="upload-analyze" type="button" onClick={e=>{e.stopPropagation();void inputRef.current?.click();}}>Choose Screenshot <ArrowRight size={15}/></button>}</>}
      <input ref={inputRef} type="file" accept="image/png,image/jpeg,image/webp" onChange={e=>selectFile(e.target.files?.[0])}/>
      {mode === "url" && !preview && <button className="upload-analyze" type="button" onClick={e=>{e.stopPropagation();void inputRef.current?.click();}}>Analyze Screenshot <ArrowRight size={15}/></button>}
      {mode === "url" && preview && <button className="upload-analyze" type="button" disabled={busy} onClick={e=>{e.stopPropagation();void analyze("screenshot");}}>{busy ? "Analyzing…" : <>Analyze Screenshot <ArrowRight size={15}/></>}</button>}
    </div>
    {mode !== "url" && <div className="home-submit-row"><button className="home-scan-button" type="submit" disabled={busy || (mode === "screenshot" ? !file : !url || !file)}>{busy ? <><Activity size={16}/> Analyzing…</> : <>{mode === "screenshot" ? <>Analyze Screenshot <ArrowRight size={17}/></> : <>Start Hybrid Analysis <ArrowRight size={17}/></>}</>}</button></div>}
    <p className="home-safe-note"><ShieldAlert size={13}/> Your inputs are untrusted. Never include passwords or sensitive information.</p>
    {error && <p className="home-analysis-message" role="alert">{error}</p>}
    {result && <div className="home-analysis-result" role="status"><strong>{result.label ?? "No classification"}</strong><span>{result.status === "completed" && result.risk_score != null ? `Risk score ${result.risk_score}/100` : "A required model is unavailable; no prediction was generated."}</span>{result.factors?.map(f=><small key={f}>{f}</small>)}</div>}
  </form>;
}
