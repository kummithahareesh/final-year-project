"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRight, Search } from "lucide-react";
import { API } from "./api-base";

type Account = { role?: string; roles?: string[] };

export function LandingActions() {
  const [account, setAccount] = useState<Account | null>(null);
  const [checked, setChecked] = useState(false);

  useEffect(() => {
    let active = true;
    fetch(`${API}/api/v1/auth/me`, { credentials: "include", cache: "no-store" })
      .then(response => response.ok ? response.json() : null)
      .then(body => {
        if (!active) return;
        setAccount(body?.user ?? null);
        setChecked(true);
      })
      .catch(() => { if (active) setChecked(true); });
    return () => { active = false; };
  }, []);

  const isAdmin = account?.role === "admin" || account?.roles?.includes("ADMIN");
  return <div className="landing-actions">
    <Link className="landing-search" href="/feedback" aria-label="Search feedback"><Search size={21}/></Link>
    {checked && (account
      ? <Link className="landing-getstarted" href={isAdmin ? "/admin" : "/dashboard"}>{isAdmin ? "Admin portal" : "Dashboard"} <ArrowRight size={18}/></Link>
      : <><Link className="landing-signin" href="/login">Sign in</Link><Link className="landing-getstarted" href="/login">Get Started <ArrowRight size={18}/></Link></>)}
  </div>;
}
