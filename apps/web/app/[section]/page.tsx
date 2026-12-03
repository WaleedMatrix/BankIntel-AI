import { notFound } from "next/navigation";
import { Suspense } from "react";
import { Agents } from "@/components/agents";
import { Compliance } from "@/components/compliance";
import { Copilot } from "@/components/copilot";
import { Documents } from "@/components/documents";
import { Finances } from "@/components/finances";
import { sections } from "@/lib/catalog";
import Loading from "../loading";

const screens = {
  agents: Agents,
  compliance: Compliance,
  copilot: Copilot,
  documents: Documents,
  "financial-risk": Finances,
};

export function generateStaticParams() {
  return Object.keys(screens).map((section) => ({ section }));
}

export async function generateMetadata({ params }: { params: Promise<{ section: string }> }) {
  const { section } = await params;
  const entry = sections.find(({ id }) => id === section);
  return entry ? { title: entry.label } : {};
}

export default async function Section({ params }: { params: Promise<{ section: string }> }) {
  const { section } = await params;
  const Screen = screens[section as keyof typeof screens];
  if (!Object.hasOwn(screens, section) || !Screen) notFound();
  return <Suspense fallback={<Loading />}><Screen /></Suspense>;
}
