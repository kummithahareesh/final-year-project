"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowRight, Check, MessageCircle, Search, Send, ShieldCheck, Star, ThumbsUp } from "lucide-react";
import { API } from "../api-base";

type Feedback = { id: string; rating: number; experience: string; reported_host?: string; created_at: string; status?: string; likes_count?: number };

export default function FeedbackPage() {
  const [user, setUser] = useState<{ roles?: string[] } | null>(null);
  const [items, setItems] = useState<Feedback[]>([]);
  const [likedIds, setLikedIds] = useState<Set<string>>(() => new Set());
  const [queue, setQueue] = useState<Feedback[]>([]);
  const [rating, setRating] = useState(0);
  const [experience, setExperience] = useState("");
  const [url, setUrl] = useState("");
  const [query, setQuery] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const loadPublic = useCallback(async (search = "") => {
    const params = new URLSearchParams({ limit: "20", q: search });
    const response = await fetch(`${API}/api/v1/feedback?${params}`);
    const body = await response.json();
    if (!response.ok) throw new Error(body.detail?.message ?? "Feedback could not be loaded");
    setItems(body.items ?? []);
  }, []);
  const loadQueue = useCallback(async () => {
    const response = await fetch(`${API}/api/v1/admin/moderation/feedback`, { credentials: "include" });
    if (!response.ok) return;
    const body = await response.json(); setQueue(body.items ?? []);
  }, []);
  useEffect(() => { let active = true; Promise.all([fetch(`${API}/api/v1/auth/me`, { credentials: "include" }).then(r => r.json()), loadPublic(), loadQueue()]).then(([auth]) => { if (active) setUser(auth.user ?? null); }).catch(error => { if (active) setMessage(error instanceof Error ? error.message : "Forum is unavailable"); }); return () => { active = false; }; }, [loadPublic, loadQueue]);

  async function submit(event: React.FormEvent) {
    event.preventDefault(); setBusy(true); setMessage("");
    try {
      const response = await fetch(`${API}/api/v1/feedback`, { method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ rating, experience, reported_url: url || null }) });
      const body = await response.json(); if (!response.ok) throw new Error(body.detail?.message ?? "Feedback could not be submitted");
      setMessage("Thanks for sharing. Your feedback is pending moderator review before public display."); setRating(0); setExperience(""); setUrl("");
    } catch (error) { setMessage(error instanceof Error ? error.message : "Feedback could not be submitted"); }
    finally { setBusy(false); }
  }
  async function moderate(id: string, status: "approved" | "rejected") {
    setBusy(true); setMessage("");
    try { const response = await fetch(`${API}/api/v1/admin/moderation/feedback/${id}`, { method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status }) }); const body = await response.json(); if (!response.ok) throw new Error(body.detail?.message ?? "Moderation failed"); await Promise.all([loadQueue(), loadPublic(query)]); setMessage(`Feedback ${status}.`); }
    catch (error) { setMessage(error instanceof Error ? error.message : "Moderation failed"); }
    finally { setBusy(false); }
  }
  async function toggleLike(id: string) {
    if (!user) { setMessage("Sign in to react to community feedback."); return; }
    const wasLiked = likedIds.has(id);
    try {
      const response = await fetch(`${API}/api/v1/feedback/${id}/like`, { method: wasLiked ? "DELETE" : "POST", credentials: "include" });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail?.message ?? "Your reaction could not be saved");
      setLikedIds(current => { const next = new Set(current); wasLiked ? next.delete(id) : next.add(id); return next; });
      setItems(current => current.map(item => item.id === id ? { ...item, likes_count: body.likes_count } : item));
      setMessage("");
    } catch (error) { setMessage(error instanceof Error ? error.message : "Your reaction could not be saved"); }
  }
  const isAdmin = user?.roles?.includes("ADMIN");
  return <main className="page-content">
    <div className="analysis-layout"><section><div className="mode-scene" data-mode="hybrid"><div className="eyebrow">Community feedback</div><h1>Share your <span className="accent">experience.</span></h1><p>Tell the community what you encountered. Feedback is reviewed before public display.</p></div>
      <section className="card"><h2 className="panel-title"><MessageCircle size={20}/>Report a website experience</h2>{user ? <form onSubmit={submit}><div className="field"><label htmlFor="feedback-url">Website URL <span className="muted">(optional)</span></label><input id="feedback-url" type="url" value={url} onChange={event => setUrl(event.target.value)} placeholder="https://example.com"/></div><div className="field"><label htmlFor="feedback-text">Your experience</label><textarea id="feedback-text" required minLength={10} maxLength={1000} value={experience} onChange={event => setExperience(event.target.value)} placeholder="Describe what happened or how the analysis helped. Do not include passwords, account numbers, or personal data."/><small className="muted">{experience.length}/1000 characters</small></div><div className="field"><span className="field-label">Rate your experience</span><div className="rating-picker" role="radiogroup" aria-label="Rate your experience">{[1,2,3,4,5].map(value => <button type="button" key={value} className={rating >= value ? "selected" : ""} onClick={() => setRating(value)} role="radio" aria-checked={rating === value} aria-label={`${value} star${value > 1 ? "s" : ""}`}><Star size={19} fill={rating >= value ? "currentColor" : "none"}/></button>)}</div></div><button className="button" disabled={busy || rating === 0}><Send size={16}/>{busy ? "Submitting…" : "Submit feedback"}<ArrowRight size={15}/></button></form> : <div className="status">Sign in to share feedback. <Link className="text-link" href="/login">Sign in <ArrowRight size={13}/></Link></div>}</section>
      <div className="section-heading"><div><h2>Community experiences</h2><p>Only approved reports appear here.</p></div></div><form className="search-row" onSubmit={event => { event.preventDefault(); void loadPublic(query).catch(error => setMessage(error.message)); }}><input aria-label="Search approved feedback" value={query} onChange={event => setQuery(event.target.value)} placeholder="Search community feedback"/><button className="button secondary"><Search size={16}/>Search</button></form>
      {items.length === 0 ? <div className="card empty-state"><MessageCircle size={30}/><p>No approved reports match this search yet.</p></div> : <div className="community-list">{items.map(item => <article className="card community-item" key={item.id}><div className="split"><span className="pill neutral"><ThumbsUp size={12}/> Community report</span><time>{new Date(item.created_at).toLocaleString()}</time></div>{item.reported_host && <strong className="community-host">{item.reported_host}</strong>}<p>{item.experience}</p><div className="split"><div className="rating-stars" aria-label={`${item.rating} out of 5 stars`}>{Array.from({ length: 5 }, (_, index) => <Star size={14} key={index} fill={index < item.rating ? "currentColor" : "none"}/>)}</div><button type="button" className="feedback-like" aria-pressed={likedIds.has(item.id)} onClick={() => void toggleLike(item.id)}><ThumbsUp size={14}/>{item.likes_count ?? 0}</button></div></article>)}</div>}
      {message && <p className="status" role="status">{message}</p>}
    </section>
    <aside className="aside-help"><article className="card info-panel"><h3><ShieldCheck size={18}/>Community safety</h3><ul className="check-list"><li><span className="check-mark"><Check size={13}/></span>Submissions are reviewed before appearing publicly</li><li><span className="check-mark"><Check size={13}/></span>Only the website hostname may be shown</li><li><span className="check-mark"><Check size={13}/></span>Never post private or account information</li></ul></article><article className="card info-panel"><h3><AlertTriangle size={18}/>Share carefully</h3><p className="muted" style={{ fontSize: 12 }}>A community report is an individual experience, not a verified security verdict. Do not visit suspicious sites to confirm a report.</p></article>{isAdmin && <article className="card info-panel feedback-admin"><h3><ShieldCheck size={18}/>Moderation queue <span className="pill warn">{queue.length} pending</span></h3>{queue.length === 0 ? <p className="muted">Queue is clear.</p> : queue.map(item => <div className="queue-item" key={item.id}><span className="pill neutral">{item.rating}/5 stars</span>{item.reported_host && <strong className="community-host">{item.reported_host}</strong>}<p className="muted" style={{ fontSize: 12 }}>{item.experience}</p><div className="queue-actions"><button className="button" disabled={busy} onClick={() => void moderate(item.id, "approved")}>Approve</button><button className="button ghost" disabled={busy} onClick={() => void moderate(item.id, "rejected")}>Reject</button></div></div>)}</article>}</aside></div>
  </main>;
}
