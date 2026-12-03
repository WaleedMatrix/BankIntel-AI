import type { Metadata } from "next";
import { GeistSans } from "geist/font/sans";
import { GeistMono } from "geist/font/mono";
import { WorkspaceProvider } from "@/components/workspace";
import { Shell } from "@/components/shell";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "BankIntel AI", template: "%s | BankIntel AI" },
  description: "An evidence-backed financial intelligence workstation.",
};

const initialTheme = "try{const t=localStorage.getItem('bankintel-theme');if(t==='dark'||(t==='system'&&matchMedia('(prefers-color-scheme: dark)').matches))document.documentElement.dataset.theme='dark'}catch{}";

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" suppressHydrationWarning className={`${GeistSans.variable} ${GeistMono.variable}`}>
      <head><script dangerouslySetInnerHTML={{ __html: initialTheme }} /></head>
      <body><WorkspaceProvider live={Boolean(process.env.BANKINTEL_LIVE_API_PORT)}><Shell>{children}</Shell></WorkspaceProvider></body>
    </html>
  );
}
