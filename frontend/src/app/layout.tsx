import "./globals.css";
import React from "react";
import type { Metadata } from "next";
import { AppFrame } from "./app-frame";
export const metadata: Metadata = { title: "PhishGuard AI | Safer link decisions", description: "Static URL and screenshot risk assessment for suspicious websites." };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) { return <html lang="en" suppressHydrationWarning><body><AppFrame>{children}</AppFrame></body></html>; }
