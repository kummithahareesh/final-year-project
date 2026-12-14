"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Activity, BarChart3, Database, FileSearch, Home, Link2, LogOut, MessageCircle, Settings, Shield, ShieldCheck, UserRound, Users, Cpu, ClipboardList } from "lucide-react";
import { ProfileCompletionModal } from "./profile-completion-modal";
import { API } from "./api-base";

type Account = { id: string; email: string; name: string; role: string; roles: string[]; profile_completed: boolean; must_change_password: boolean };
const userNav = [{ href: "/", label: "Home", icon: Home }, { href: "/analyze", label: "Hybrid Testing", icon: Link2 }, { href: "/feedback", label: "Feedback Forum", icon: MessageCircle }, { href: "/dashboard", label: "User Dashboard", icon: BarChart3 }, { href: "/profile", label: "User Profile", icon: UserRound }];
const adminNav = [{ href: "/admin", label: "Admin Dashboard", icon: ShieldCheck }, { href: "/admin#users", label: "User Management", icon: Users }, { href: "/admin#threats", label: "Threat Monitoring", icon: Activity }, { href: "/admin#history", label: "Scan History", icon: FileSearch }, { href: "/feedback", label: "Feedback Moderation", icon: MessageCircle }, { href: "/datasets", label: "Dataset Management", icon: Database }, { href: "/training", label: "Model Training", icon: Cpu }, { href: "/admin#evaluation", label: "Model Evaluation", icon: BarChart3 }, { href: "/admin#registry", label: "Model Registry", icon: ClipboardList }, { href: "/admin#audit", label: "Audit Logs", icon: FileSearch }, { href: "/admin#settings", label: "System Settings", icon: Settings }];

export function AppFrame({ children }: { children: ReactNode }) {
  const pathname = usePathname(); const router = useRouter();
  const [user, setUser] = useState<Account | null>(null); const [ready, setReady] = useState(false);
  const isPublic = pathname === "/" || pathname === "/login" || pathname === "/privacy";
  const isAdmin = user?.role === "admin";
  const refreshUser = useCallback(async () => {
    const response = await fetch(`${API}/api/v1/auth/me`, { credentials: "include", cache: "no-store" });
    if (!response.ok) throw new Error("session unavailable");
    const body = await response.json(); return (body.user ?? null) as Account | null;
  }, []);
  useEffect(() => {
    if (isPublic) { setReady(true); return; }
    let active = true;
    refreshUser().then(account => { if (!active) return; setUser(account); setReady(true); if (!account) router.replace("/login"); else if (account.must_change_password) router.replace("/login?password=change"); else if (account.role === "admin" && pathname !== "/admin" && pathname !== "/feedback" && pathname !== "/datasets" && pathname !== "/training") router.replace("/admin"); else if (account.role !== "admin" && ["/admin", "/datasets", "/training"].includes(pathname)) router.replace("/"); }).catch(() => { if (active) { setReady(true); setUser(null); router.replace("/login"); } });
    return () => { active = false; };
  }, [isPublic, pathname, refreshUser, router]);
  useEffect(() => {
    if (!user || isPublic) return;
    let active = true;
    const verify = () => { void refreshUser().then(account => { if (!active) return; if (!account) { setUser(null); router.replace("/login"); } else if (account.id !== user.id) { setUser(account); } }).catch(() => { if (active) { setUser(null); router.replace("/login"); } }); };
    const timer = window.setInterval(verify, 60_000);
    window.addEventListener("focus", verify);
    return () => { active = false; window.clearInterval(timer); window.removeEventListener("focus", verify); };
  }, [isPublic, refreshUser, router, user?.id]);
  async function logout() { await fetch(`${API}/api/v1/auth/logout`, { method: "POST", credentials: "include" }).catch(() => undefined); setUser(null); router.replace("/login"); }
  if (!ready && !isPublic) return <main className="session-gate" role="status"><Shield size={28}/> Verifying your secure session…</main>;
  if (isPublic) return <>{children}</>;
  if (!user || user.must_change_password) return <main className="session-gate" role="status"><Shield size={28}/> Redirecting to secure sign-in…</main>;
  if (!user.profile_completed) return <><main className="session-gate" aria-hidden="true"><Shield size={28}/> Completing your secure profile…</main><ProfileCompletionModal onComplete={account => { setUser(current => current ? { ...current, ...account, profile_completed: true } : current); router.replace(account.role === "admin" || account.roles?.includes("ADMIN") ? "/admin" : "/"); }}/></>;
  const links = isAdmin ? adminNav : userNav;
  return <div className="workspace-shell">
    <header className="workspace-topbar"><Link href={isAdmin ? "/admin" : "/"} className="workspace-brand"><span><ShieldCheck size={26}/></span><b>PhishGuard <em>AI</em></b></Link><nav aria-label="Primary navigation">{(isAdmin ? [{ href: "/admin", label: "Dashboard" }, { href: "/admin#users", label: "User Management" }, { href: "/datasets", label: "Dataset Management" }, { href: "/training", label: "Model Training" }, { href: "/feedback", label: "Feedback & Reports" }] : userNav.slice(0, 5)).map(item => <Link key={item.label} href={item.href} aria-current={pathname === item.href ? "page" : undefined}>{item.label}</Link>)}</nav><div className="workspace-account"><span title={user.email}>{isAdmin ? "Admin" : user.name}</span><button type="button" onClick={() => void logout()} aria-label="Sign out"><LogOut size={17}/><span>Sign out</span></button></div></header>
    <aside className="workspace-sidebar"><div className="workspace-label">{isAdmin ? "ADMINISTRATION" : "WORKSPACE"}</div><nav aria-label={isAdmin ? "Administrator navigation" : "Workspace navigation"}>{links.map(({ href, label, icon: Icon }) => <Link key={label} href={href} className={(pathname === href || (href.includes("#") && pathname === "/admin")) ? "active" : ""}><Icon size={18}/><span>{label}</span></Link>)}</nav><div className="workspace-sidebar-note"><ShieldCheck size={30}/><b>Stay safer online</b><p>Review evidence before you click.</p></div></aside>
    <main className="workspace-content">{children}</main>
  </div>;
}
