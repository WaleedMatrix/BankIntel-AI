import {
  ChartNoAxesCombined, Files, LayoutDashboard, Network, Scale, Sparkles,
} from "lucide-react";

export const sections = [
  { id: "overview", href: "/", label: "Overview", group: "Workspace", icon: LayoutDashboard },
  { id: "copilot", href: "/copilot", label: "AI Copilot", group: "Workspace", icon: Sparkles },
  { id: "documents", href: "/documents", label: "Documents", group: "Intelligence", icon: Files },
  { id: "compliance", href: "/compliance", label: "Compliance", group: "Intelligence", icon: Scale },
  { id: "financial-risk", href: "/financial-risk", label: "Financial Risk", group: "Intelligence", icon: ChartNoAxesCombined },
  { id: "agents", href: "/agents", label: "Agent Operations", group: "Operations", icon: Network },
] as const;

export const workflowNames = {
  research: "Evidence research",
  financial: "Financial analysis",
  compliance: "Policy comparison",
  integrated: "Integrated banking analysis",
} as const;

export function itemLink(path: string, id: string): string {
  return `${path}?item=${encodeURIComponent(id)}`;
}

export function shortId(id: string): string {
  return id.length > 16 ? id.slice(0, 12) : id;
}

export function humanize(value: string): string {
  const words = value.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function formatAmount(value: string | undefined, currency: string): string {
  if (value == null) return "Unavailable";
  const [whole, fraction] = value.split(".");
  return `${currency} ${whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",")}${fraction ? `.${fraction}` : ""}`;
}
