import Link from "next/link";
import { ArrowRight, BarChart3, Check, Eye, Image, Link2, Lightbulb, LockKeyhole, MessageCircle, Shield, ShieldCheck, ThumbsUp, UserRound } from "lucide-react";
import { HomeScanner } from "./home-scanner";
import { LandingActions } from "./landing-actions";

const reports = [
  { label: "Phishing", style: "danger", host: "secure-update-account.com", text: "Looks like a fake login page trying to steal credentials. Thank you for this tool!", time: "2 hours ago", name: "Anonymous User", likes: 12 },
  { label: "Suspicious", style: "warn", host: "paypall-secure.net", text: "The design looks similar to PayPal but the URL seems suspicious.", time: "5 hours ago", name: "CyberWatcher", likes: 8 },
  { label: "Safe", style: "safe", host: "www.google.com", text: "Legitimate website. Scan result is accurate.", time: "1 day ago", name: "TechLearner", likes: 15 },
];

export default function Home() {
  return <div className="landing-page">
    <header className="landing-header">
      <Link className="landing-brand" href="/" aria-label="PhishGuard AI home"><span className="landing-brand-mark"><Shield size={48}/><span><LockKeyhole size={13}/></span></span><b>PhishGuard <i>AI</i></b></Link>
      <nav aria-label="Main navigation"><Link className="selected" href="/">Home</Link><Link href="/analyze">Hybrid Testing</Link><Link href="/feedback">Feedback Forum</Link><Link href="/dashboard">Dashboard</Link><Link href="/profile">User Profile</Link></nav>
      <LandingActions />
    </header>
    <main className="landing-main">
      <section className="landing-left">
        <div className="landing-hero">
          <div className="landing-eyebrow">AI-POWERED WEB SECURITY</div>
          <h1>Make a safer call<br/><span>before you click.</span></h1>
          <p>Hybrid phishing risk assessment for suspicious URLs and website screenshots — detect deceptive pages before they compromise your data.</p>
          <HomeScanner />
          <div className="landing-features">
            <article className="landing-feature-card"><div className="signal-icons"><span><Link2/></span><b>+</b><span className="purple"><Image/></span></div><div><h2>Two independent signals</h2><p>We analyze both the website URL and visual content using advanced machine learning models to give you a more accurate risk assessment.</p></div><Link className="feature-arrow" href="/privacy" aria-label="Learn about analysis signals"><ArrowRight size={16}/></Link></article>
            <article className="landing-feature-card"><div className="privacy-icon"><ShieldCheck size={48}/></div><div><h2>Privacy by design</h2><p>Your data stays secure. We do not visit suspicious websites, and your uploads are processed safely with strict privacy controls.</p></div><span className="server-art" aria-hidden="true"><i/><i/><i/></span></article>
          </div>
        </div>
      </section>
      <aside className="landing-community">
        <div className="community-heading"><div><MessageCircle size={23}/><h2>Community feedback</h2></div><Link href="/feedback">View all feedback <ArrowRight size={15}/></Link></div>
        <p className="community-subtitle">See what our users have discovered and reported</p>
        <div className="landing-report-list">{reports.map(report => <article className="landing-report" key={report.host}>
          <div className="report-top"><span className={`report-badge ${report.style}`}>{report.label === "Phishing" ? <Shield size={14}/> : report.label === "Suspicious" ? <Eye size={14}/> : <Check size={14}/>} {report.label}</span><time>{report.time}</time></div>
          <strong className="report-host">{report.host}</strong><p>“{report.text}”</p>
          <div className="report-author"><span className="author-avatar"><UserRound size={16}/></span><span>{report.name}</span><span className="report-likes"><ThumbsUp size={15}/>{report.likes}</span></div>
        </article>)}</div>
        <div className="sample-note">Illustrative community examples · individual reports are not verified verdicts</div>
      </aside>
    </main>
    <section className="landing-value-strip" aria-label="PhishGuard capabilities"><article><BarChart3/><div><b>URL intelligence</b><span>Advanced feature analysis for suspicious patterns</span></div></article><article><Image/><div><b>Visual AI</b><span>Deep learning for website screenshot detection</span></div></article><article><Lightbulb/><div><b>Explainable results</b><span>Clear risk factors and visual explanations</span></div></article></section>
    <footer className="landing-footer"><Link className="landing-footer-brand" href="/"><span><Shield size={24}/></span><b>PhishGuard AI</b></Link><nav aria-label="Footer"><Link href="/privacy">Privacy</Link><Link href="/privacy">Documentation</Link><Link href="/feedback">Contact</Link><Link href="/privacy">Terms of Service</Link></nav><span>© 2025 PhishGuard AI. All rights reserved.</span></footer>
  </div>;
}
