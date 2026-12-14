"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, MessageCircle, Star } from "lucide-react";
import { API } from "./api-base";
type Item = { id: string; rating: number; experience: string; reported_host?: string; created_at: string };

export function FeedbackPreview() {
  const [items, setItems] = useState<Item[]>([]);
  useEffect(() => { let active = true; fetch(`${API}/api/v1/feedback?limit=3`).then(r => r.json()).then(body => { if (active) setItems(body.items ?? []); }).catch(() => undefined); return () => { active = false; }; }, []);
  return <aside className="card community-card"><div className="split"><h2 className="panel-title"><MessageCircle size={19}/>Community feedback</h2><Link className="text-link" href="/feedback">View forum <ArrowRight size={13}/></Link></div><p className="muted" style={{ marginTop: -6, fontSize: 12 }}>Approved reports from the community</p>{items.length === 0 ? <div className="empty-state"><MessageCircle size={25}/><p>No public feedback yet.</p><Link className="button secondary" href="/feedback">Share your experience</Link></div> : <div className="community-list">{items.map(item => <article className="community-item" key={item.id}><div className="split"><span className="pill neutral">Community experience</span><time>{new Date(item.created_at).toLocaleDateString()}</time></div>{item.reported_host && <strong className="community-host">{item.reported_host}</strong>}<p>{item.experience}</p><div className="rating-stars" aria-label={`${item.rating} out of 5 stars`}>{Array.from({ length: 5 }, (_, index) => <Star size={13} key={index} fill={index < item.rating ? "currentColor" : "none"}/>)}</div></article>)}</div>}</aside>;
}
