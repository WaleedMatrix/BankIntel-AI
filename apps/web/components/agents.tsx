"use client";

import { ArrowRight, FileCheck2, Network, Play, RotateCcw, ShieldCheck, Workflow as WorkflowIcon } from "lucide-react";
import { WorkspaceLink as Link } from "@/components/workspace-link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { itemLink, workflowNames } from "@/lib/catalog";
import type { Workflow, WorkflowStep } from "@/lib/contracts";
import { useWorkspace } from "@/components/workspace";
import { Details, ReportContents, ReviewNotice } from "./evidence";
import { Badge, Dialog, Empty, Heading, Panel, label } from "./ui";
import { LiveAgents } from "./live-agents";

function duration(value: number) {
  return value >= 1000 ? `${(value / 1000).toFixed(2)} s` : `${Math.round(value)} ms`;
}

export function Event({ item }: { item: WorkflowStep }) {
  return <details className="trace-step">
    <summary>
      <span className="trace-summary"><span><strong>{item.tool ?? label(item.action)}</strong> <small className="muted">· {label(item.agent)} · Step {item.step}</small></span>
        <Badge status={item.status} /><span className="mono muted">{duration(item.duration)}</span></span>
    </summary>
    <Details items={[
      ["Started", item.started], ["Completed", item.completed],
      ["Execution ID", item.execution ? <code key="id">{item.execution}</code> : "Workflow event"],
      ["Recorded result", item.code ? label(item.code) : label(item.status)], ["Review flag", item.review ? "Required" : "Clear"],
    ]} />
  </details>;
}

export function Products({ workflow }: { workflow: Workflow }) {
  const { data: demo } = useWorkspace();
  return <div className="actions">
    {workflow.customer && <Link className="button" href={itemLink("/financial-risk", workflow.customer)}>Financial profile <ArrowRight size={14} /></Link>}
    {workflow.scenario && <Link className="button" href={itemLink("/compliance", workflow.scenario)}>Policy comparison <ArrowRight size={14} /></Link>}
    {demo.citation && workflow.agents.includes("research") && <Link className="button" href={itemLink("/documents", demo.citation.document)}>
      Research evidence <ArrowRight size={14} /></Link>}
  </div>;
}

export function Agents() {
  const { data: demo, live } = useWorkspace();
  const params = useSearchParams();
  const item = demo.workflows.find((entry) => entry.id === params.get("item")) ?? demo.workflows.find((entry) => entry.kind === "integrated");
  if (live) return <LiveAgents selected={item?.id ?? params.get("item")} />;
  return <AgentRecording key={`${item?.id}-${params.get("review")}`} item={item} openReview={params.get("review") === "1"} />;
}

function AgentRecording({ item, openReview }: { item?: Workflow; openReview: boolean }) {
  const { data: demo } = useWorkspace();
  const [review, setReview] = useState(openReview);
  const [decisions, setDecisions] = useState<Record<string, "approved" | "rejected">>({});
  const [cursor, setCursor] = useState<number | null>(null);
  const total = item?.steps.length ?? 0;
  useEffect(() => {
    if (cursor === null || cursor >= total) return;
    const timer = setTimeout(() => setCursor(cursor + 1), 260);
    return () => clearTimeout(timer);
  }, [cursor, total]);
  const decision = item && decisions[item.id];
  const visible = cursor === null ? item?.steps : item?.steps.slice(0, cursor);
  const last = cursor === null ? undefined : visible?.at(-1);
  const playing = cursor !== null && cursor < total;
  const available = ["research", "financial", "compliance"];
  const specialists = item ? [...item.agents, ...available.filter((agent) => !item.agents.includes(agent))] : [];
  const nodes = item ? [
    { name: "Supervisor", event: visible?.find((entry) => entry.action === "plan_workflow"), type: "Routing" },
    ...specialists.map((agent) => ({ name: label(agent), event: visible?.filter((entry) => entry.agent === agent).at(-1),
      type: item.agents.includes(agent) ? "Specialist" : "Skipped" })),
    ...(item.digest ? [
      { name: "Report assembly", event: visible?.filter((entry) => entry.tool === "create_analytical_report").at(-1), type: "Report" },
      { name: "Human review", event: visible?.filter((entry) => entry.action === "request_review").at(-1), type: "Checkpoint" },
    ] : []),
  ] : [];
  return <>
    <Heading title="Agent operations" description="Replay recorded orchestration, inspect MCP calls and review analytical drafts."
      actions={item && <button className="button primary" onClick={() => setCursor(0)} disabled={playing}><Play size={15} />Play recording</button>} />
    {item ? <div className="stack">
      <Panel title="Workflow recordings" description="Choose a run to inspect its route, trace and checkpoint." action={<Badge status="recorded_demo" />}>
        <div className="mode-grid">{demo.workflows.map((entry) =>
          <Link className="mode-option" aria-current={entry.id === item.id ? "true" : undefined} key={entry.id} href={itemLink("/agents", entry.id)} scroll={false}>
            <WorkflowIcon size={17} /><strong>{workflowNames[entry.kind]}</strong><small className="muted">{entry.calls} tool calls · {duration(entry.elapsed)}</small>
          </Link>)}</div>
      </Panel>
      <div className="overview-main">
        <Panel title="Execution route" description={item.objective} action={<Network size={20} />}>
          <div className="agent-map" aria-label="Recorded specialist order">
            {nodes.map(({ name, event, type }) => {
              const status = type === "Skipped" ? "skipped" : event?.status ?? "pending";
              return <div className="mode-option agent-node" key={name} data-active={playing && event !== undefined && last === event} data-state={status}>
                <span className="row-between"><span className="label">{type}</span>
                  {type === "Checkpoint" ? <FileCheck2 size={16} /> : <Network size={15} />}</span>
                <strong>{name}</strong><Badge status={status} />
              </div>;
            })}
            <div className="mode-option agent-node" data-state={item.outcome}><span className="label">Recording</span>
              <strong>Final outcome</strong><Badge status={playing ? "pending" : item.outcome} /></div>
          </div>
          <div className="mt-3"><Products workflow={item} /></div>
        </Panel>
        <Panel title="Run status" action={<Badge status={decision ?? item.stage} />}>
          <Details items={[
            ["Routing", label(item.route)], ["Actual recorded outcome", <Badge key="actual" status={item.outcome} />],
            ["Elapsed to checkpoint", duration(item.elapsed)], ["Run ID", <code key="id">{item.id}</code>],
          ]} />
          {item.digest && <button className="button mt-3" onClick={() => setReview(true)}><FileCheck2 size={16} />Open human review</button>}
        </Panel>
      </div>
      <Panel title="MCP and workflow trace" description={`${visible?.length ?? 0} of ${total} recorded events`}
        action={cursor !== null && <button className="button" onClick={() => setCursor(null)}><RotateCcw size={15} />Show full trace</button>}>
        {visible?.map((event, index) => <Event key={event.execution ?? `${event.step}-${event.action}-${index}`} item={event} />)}
        {playing && <p className="label mt-2" role="status">Replaying recorded events…</p>}
      </Panel>
    </div> : <Empty title="No workflow recordings" description="This snapshot contains no validated Task 502 workflow projections." />}
    <Dialog title="Human review checkpoint" open={Boolean(review && item?.digest)} close={() => setReview(false)} drawer>
      {item?.digest && <div className="stack">
        <div className="actions"><Badge status="recorded_demo" /><Badge status={decision ?? "review_required"} /></div>
        <ReviewNotice>Approval or rejection here changes this browser session only. Live checkpoints currently exist in the originating workflow process.</ReviewNotice>
        <Details items={[["Workflow", workflowNames[item.kind]], ["Draft fingerprint", <code key="digest">{item.digest}</code>],
          ["MCP tool calls", item.calls], ["Recorded reviewer outcome", label(item.outcome)]]} />
        {item.reports.map((report) => <div className="panel" key={report.id}><ReportContents report={report} /></div>)}
        <Products workflow={item} />
        {decision ? <div role="status" className="actions review-actions"><ShieldCheck size={18} /> Demo decision {decision}.
          <button className="button" onClick={() => setDecisions(Object.fromEntries(Object.entries(decisions).filter(([id]) => id !== item.id)))}>Reset demo decision</button>
        </div> : <div className="actions review-actions">
          <button className="button primary" onClick={() => setDecisions({ ...decisions, [item.id]: "approved" })}>Approve demo draft</button>
          <button className="button" onClick={() => setDecisions({ ...decisions, [item.id]: "rejected" })}>Reject demo draft</button>
        </div>}
      </div>}
    </Dialog>
  </>;
}
