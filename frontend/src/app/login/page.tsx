import Link from "next/link";
import { Activity, ArrowRight, BarChart3, Home, Image, Link2, MessageCircle, Search, Shield, ShieldCheck, UserRound } from "lucide-react";
import { AuthCard } from "../auth-card";

const nav = [
  { href: "/", label: "Home", icon: Home },
  { href: "/analyze", label: "Hybrid Testing", icon: Link2 },
  { href: "/feedback", label: "Feedback Forum", icon: MessageCircle },
  { href: "/dashboard", label: "Dashboard", icon: BarChart3 },
  { href: "/profile", label: "User Profile", icon: UserRound },
];

export default function LoginPage() {
  return <div className="login-screen">
    <header className="login-topbar">
      <Link href="/" className="login-brand"><span className="login-brand-shield"><Shield size={45}/><i>●</i></span><span><b>PhishGuard <em>AI</em></b><small>AI-POWERED WEB SECURITY</small></span></Link>
      <nav aria-label="Main navigation">{nav.map(({href,label})=><Link href={href} key={label}>{label}</Link>)}</nav>
      <div className="login-top-actions"><Link href="/feedback" aria-label="Search"><Search size={22}/></Link><Link className="login-top-button" href="/login"><UserRound size={19}/> Sign in</Link></div>
    </header>
    <aside className="login-sidebar"><nav aria-label="Workspace navigation">{nav.map(({href,label,icon:Icon},index)=><Link href={href} key={label} className={index===0?"active":""}><Icon size={23}/><span>{label}</span></Link>)}</nav><div className="login-sidebar-art"><div className="login-globe" aria-hidden="true"/><div className="login-sidebar-shield"><ShieldCheck size={112}/></div><strong>Together for<br/>a safer internet</strong><span/><p>Security starts with informed users.</p></div></aside>
    <main className="login-workspace">
      <div className="login-art-backdrop" aria-hidden="true"/>
      <section className="login-main-grid">
        <div className="login-intro"><div className="login-intro-line"/><p className="login-welcome">Welcome to</p><h1>PhishGuard <span>AI</span></h1><p className="login-intro-copy">Hybrid phishing risk assessment for suspicious URLs and website screenshots.</p>
          <ul className="login-benefits"><li><span><Link2 size={28}/></span><p>Detect malicious websites<br/>before you click</p></li><li><span><Image size={28}/></span><p>Analyze website screenshots<br/>using visual AI</p></li><li><span><ShieldCheck size={28}/></span><p>Stay safe with AI-powered<br/>threat detection</p></li></ul>
        </div>
        <AuthCard />
        <section className="login-bottom-cards"><article className="login-bottom-card"><div className="login-signal-art"><span><Link2/></span><b>+</b><span><Image/></span></div><div><h2>Two independent signals</h2><p>We analyze URL patterns and website screenshots to provide a more informed risk assessment.</p></div></article><article className="login-bottom-card"><div className="login-privacy-art"><ShieldCheck size={58}/></div><div><h2>Privacy by design</h2><p>We do not visit suspicious websites. Your submissions are processed with privacy controls.</p></div><Link href="/privacy" aria-label="Read privacy details"><ArrowRight size={18}/></Link></article></section>
      </section>
      <div className="login-art-panels" aria-hidden="true"><span>https://</span><span><Activity size={20}/></span><span><Image size={24}/></span></div>
    </main>
  </div>;
}
