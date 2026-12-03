"use client";

import { WorkspaceLink as Link } from "@/components/workspace-link";
import { Activity, ArrowDownRight, ArrowRight, ArrowUpRight, ChartNoAxesCombined, FileCheck2, Files, Network, Plus, Scale, ShieldCheck } from "lucide-react";
import { FinancialChart } from "@/components/financial-chart";
import { Badge, Heading, Panel } from "@/components/ui";
import { itemLink, workflowNames } from "@/lib/catalog";
import { useWorkspace } from "@/components/workspace";

export default function Overview() {
  const { data: demo, live } = useWorkspace();
  const metrics = [
    { name: "Evidence sources", value: demo.documents.length, hint: `${demo.documents.filter((item) => item.eligibility === "eligible").length} available for inspection`, icon: Files, href: "/documents" },
    { name: "Policy comparisons", value: demo.scenarios.length, hint: "Governed synthetic scenarios", icon: Scale, href: "/compliance" },
    { name: "Customer records", value: demo.customers.length, hint: "Fictional financial profiles", icon: ChartNoAxesCombined, href: "/financial-risk" },
    { name: live ? "Live workflows" : "Workflow recordings", value: demo.workflows.length, hint: `${demo.toolCount} registered banking tools`, icon: Network, href: "/agents" },
  ];
  const customer = demo.customers.find((item) => item.id === "customer-01") ?? demo.customers[0];
  const integrated = demo.workflows.find((item) => item.kind === "integrated" && (!live || item.stage === "review_required"));
  return <>
    <Heading title="Intelligence overview" description="Monitor evidence, analytical findings and review checkpoints."
      actions={<><Link className="button" href="/copilot">Explore Copilot</Link>
        <Link className="button primary" href="/copilot?start=1"><Plus size={16} />Start Analysis</Link></>} />
    <div className="stack">
      <div className="metrics" aria-label="Workspace totals">
        {metrics.map(({ name, value, hint, icon: Icon, href }) =>
          <Link className="metric overview-metric" key={name} href={href}>
            <span className="row-between"><span className="marker"><Icon size={17} /></span><ArrowUpRight size={14} /></span>
            <span className="value">{value}</span><h3>{name}</h3><small className="muted">{hint}</small>
          </Link>)}
      </div>
      <div className="overview-main">
        <Panel title="Balance sheet comparison" className="overview-balance" description={customer ? `${customer.name} · ${customer.currency}` : undefined}
          action={<Link className="text-link" href={customer ? itemLink("/financial-risk", customer.id) : "/financial-risk"}>Financial analysis <ArrowDownRight className="inline" size={13} /></Link>}>
          {customer && <FinancialChart customer={customer} />}
        </Panel>
        <div className="stack">
          {integrated && <section className="panel review-feature stack">
            <span className="row-between"><span className="marker"><FileCheck2 size={19} /></span><Badge status="review_required" /></span>
            <div><h2>Human review checkpoint</h2><p className="mt-1">Inspect the integrated report, tool results and draft fingerprint before opening review.</p></div>
            <Link className="button justify-self-start" href={`${itemLink("/agents", integrated.id)}&review=1`}>Inspect draft <ArrowRight size={15} /></Link>
          </section>}
          <Panel title="Policy findings" action={<Link className="text-link" href="/compliance">View comparisons</Link>}>
            <ul className="timeline">{demo.scenarios.filter((item) => item.status !== "aligned").slice(0, 3).map((item) =>
              <li key={item.id}><Link className="timeline-link" href={itemLink("/compliance", item.id)}>
                <span className="marker"><Scale size={16} /></span><div><h3>{item.name}</h3></div><Badge status={item.status} />
              </Link></li>)}</ul>
          </Panel>
        </div>
      </div>
      <div className="grid-2">
        <Panel title="Workflow activity" action={<Link href="/agents" className="text-link">Open operations</Link>}>
          <ul className="timeline">{demo.workflows.map((item) => <li key={item.id}><Link className="timeline-link" href={itemLink("/agents", item.id)}>
            <span className="marker"><Activity size={16} /></span><div><h3>{workflowNames[item.kind]}</h3>
              <small className="muted">{item.calls} tool calls · {new Date(item.at).toISOString().slice(0, 10)}</small></div>
            <Badge status={item.stage} />
          </Link></li>)}</ul>
        </Panel>
        <Panel title="Evidence controls" action={<ShieldCheck size={20} />}>
          <p className="notice">Recorded workspace · synthetic source excerpts and approved inventory metadata. Review decisions stay in this browser session.</p>
          <ul className="timeline mt-2">{demo.documents.slice(0, 3).map((doc) => <li key={doc.id}><Link className="timeline-link" href={itemLink("/documents", doc.id)}>
            <span className="marker"><Files size={16} /></span><div><h3>{doc.title}</h3><small className="muted">{doc.classification}</small></div>
            <Badge status={doc.eligibility} />
          </Link></li>)}</ul>
        </Panel>
      </div>
    </div>
  </>;
}
