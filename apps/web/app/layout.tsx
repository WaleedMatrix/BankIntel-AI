import type { Metadata } from "next";
import { GeistSans } from "geist/font/sans";
import { GeistMono } from "geist/font/mono";
import { WorkspaceProvider } from "@/components/workspace";
import { Shell } from "@/components/shell";
import "./globals.css";

const publicHost = process.env.VERCEL_ENV === "production"
  ? process.env.VERCEL_PROJECT_PRODUCTION_URL ?? process.env.VERCEL_URL
  : process.env.VERCEL_URL;
const description = "Explore verified citations, deterministic banking analysis, and human-reviewed AI workflows using synthetic data.";
const preview = { url: "/social-preview.png", width: 1200, height: 630, alt: "BankIntel AI recorded portfolio workstation" };

export const metadata: Metadata = {
  metadataBase: publicHost ? new URL(`https://${publicHost}`) : undefined,
  title: { default: "BankIntel AI", template: "%s | BankIntel AI" },
  description,
  openGraph: { title: "BankIntel AI", description, siteName: "BankIntel AI", type: "website", images: [preview] },
  twitter: { card: "summary_large_image", title: "BankIntel AI", description, images: [preview.url] },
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
