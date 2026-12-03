"use client";

import { WorkspaceLink as Link } from "@/components/workspace-link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { itemLink, workflowNames } from "@/lib/catalog";
import { api, citationsOf, launch, type LiveRun } from "@/lib/live";
import type { Mode } from "@/lib/contracts";
import { Event, Products } from "./agents";
import { Details, ReportContents, ReviewNotice } from "./evidence";
import { Badge, Dialog, Empty, Heading, Panel, label } from "./ui";
import { useWorkspace } from "./workspace";

export function LiveAgents({ selected }: { selected: string | null }) {
  const { data, identity, reload } = useWorkspace();
  const runId = selected ?? data.workflows.at(-1)?.id ?? null;
  const [run, setRun] = useState<LiveRun | null>(null);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [review, setReview] = useState(false);
  const [reason, setReason] = useState("");
  const [retryKey, setRetryKey] = useState(0);
  const submission = useRef<{ signature: string; key: string } | null>(null);
  const current = run?.id === runId ? run : null;

  useEffect(() => {
    if (!runId) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const incoming = await api<LiveRun>(`workflows/${encodeURIComponent(runId ?? "")}`);
        if (!active) return;
        setRun(incoming);
        setError("");
        if (incoming.stage === "queued" || incoming.stage === "running") timer = setTimeout(poll, 750);
      } catch (failure) {
        if (active) setError((failure as Error).message);
      }
    }
    void poll();
    return () => { active = false; clearTimeout(timer); };
  }, [runId, retryKey]);

  async function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    const fields = new FormData(event.currentTarget);
    setPending(true);
    setError("");
    try {
      const mode = fields.get("mode") as Mode;
      const objective = String(fields.get("objective"));
      const customer = String(fields.get("customer") || "") || undefined;
      const scenario = String(fields.get("scenario") || "") || undefined;
      const signature = JSON.stringify([mode, objective, customer, scenario]);
      if (submission.current?.signature !== signature) submission.current = { signature, key: crypto.randomUUID() };
      const started = await launch(mode, objective, submission.current.key, customer, scenario);
      submission.current = null;
      setRun(started);
      await reload();
      window.history.replaceState(null, "", itemLink("/agents", started.id));
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setPending(false);
    }
  }

  async function decide(decision: "approve" | "reject") {
    if (!current?.challenge || pending) return;
    setPending(true);
    setError("");
    try {
      const result = await api<LiveRun>(`workflows/${current.id}/review`, "POST", {
        ...current.challenge, decision, reason: reason.trim() || null,
      });
      setRun(result);
      await reload();
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setPending(false);
    }
  }

  const citations = current ? citationsOf(current) : [];
  return <>
    <Heading title="Agent operations" description="Run scoped specialists, follow MCP execution, and inspect the human checkpoint."
      actions={<Badge status="live">Live synthetic</Badge>} />
    <div className="stack">
      <Panel title="Start a workflow" description="Use explicit selections from the operator’s scope.">
        <form className="stack" onSubmit={start}>
          <label><span className="label">Objective</span><input className="field" name="objective" maxLength={512} required
            defaultValue="What is the Cedar reserve floor?" /></label>
          <div className="fields">
            <label><span className="label">Workflow type</span><select className="field" name="mode" defaultValue="integrated">
              <option value="integrated">Integrated analysis</option><option value="research">Evidence research</option>
              <option value="financial">Financial analysis</option><option value="compliance">Policy comparison</option>
            </select></label>
            <label><span className="label">Customer</span><select className="field" name="customer">
              <option value="">Scoped default</option>{data.customers.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select></label>
            <label><span className="label">Policy scenario</span><select className="field" name="scenario">
              <option value="">Scoped default</option>{data.scenarios.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select></label>
          </div>
          <button className="button primary justify-self-start" type="submit" disabled={pending}>{pending ? "Submitting…" : "Run workflow"}</button>
        </form>
      </Panel>
      {error && <p className="notice" role="alert">{error} <button className="list-button" onClick={() => setRetryKey(retryKey + 1)}>Refresh run</button></p>}
      <Panel title="Workflow runs">
        {data.workflows.length ? <div className="mode-grid">{data.workflows.map((item) =>
          <Link className="mode-option" href={itemLink("/agents", item.id)} key={item.id}
            aria-current={item.id === runId ? "true" : undefined}><strong>{workflowNames[item.kind]}</strong>
            <small className="muted">{new Date(item.at).toLocaleTimeString()}</small></Link>)}</div>
          : <Empty title="No live workflows yet" description="Run a scoped request to see its execution here." />}
      </Panel>
      {current && <>
        <Panel title="Execution status" action={<Badge status={current.stage} />}>
          <p role="status">{current.stage === "running" || current.stage === "queued" ? `Workflow ${current.stage} · ${current.calls} calls so far` :
            `${label(current.stage)} · ${current.calls} tool calls`}</p>
          <Details items={[["Run ID", <code key="run">{current.id}</code>], ["Route", label(current.route)],
            ["Specialists", current.agents.map(label).join(" → ") || "Pending"],
            ["Limitations", [...(current.issue ? [current.issue] : []), ...current.limitations].map(label).join(" · ") || "None recorded"]]} />
          <div className="mt-3"><Products workflow={current} /></div>
          <div className="actions">{citations.map((citation, index) => <Link key={`${citation.reference}-${index}`} className="text-link" href={itemLink("/documents", citation.document)}>Inspect cited source · Page {citation.page}</Link>)}</div>
          {current.digest && <button className="button mt-3" onClick={() => setReview(true)}>{current.receipt ? "Open reviewed report" : "Open human review"}</button>}
        </Panel>
        <Panel title="MCP and workflow trace">
          {current.steps.map((event, index) => <Event key={event.execution ?? index} item={event} />)}
        </Panel>
      </>}
    </div>
    <Dialog title={current?.receipt ? "Reviewed report" : "Human review checkpoint"} open={Boolean(review && current?.digest)} close={() => setReview(false)} drawer>
      {current?.digest && <div className="stack">
        <Badge status={current.stage} />
        <Details items={[["Draft fingerprint", <code key="draft">{current.digest}</code>],
          ["Decision", current.receipt ? `${label(current.stage)} by ${current.receipt.reviewer}` : "Awaiting reviewer"],
          ["Reason", current.receipt?.reason ?? "None recorded"]]} />
        {current.reports.map((report) => <section className="panel" key={report.id}><ReportContents report={report} /></section>)}
        {citations.map((citation, index) => <Link key={`${citation.reference}-${index}`} className="text-link" href={itemLink("/documents", citation.document)}>Review cited source · Page {citation.page}</Link>)}
        {current.challenge ? <>
          <label><span className="label">Review reason (required for rejection)</span><textarea className="field" value={reason} maxLength={240}
            onChange={(event) => setReason(event.target.value)} /></label>
          {error && <p role="alert">{error}</p>}
          <div className="actions review-actions">
            <button className="button primary" disabled={pending} onClick={() => void decide("approve")}>Approve draft</button>
            <button className="button" disabled={pending || !reason.trim()} onClick={() => void decide("reject")}>Reject draft</button>
          </div>
        </> : !current.receipt && <ReviewNotice>Sign in as an authorized reviewer to submit a decision. {identity?.username} can inspect this draft.</ReviewNotice>}
      </div>}
    </Dialog>
  </>;
}
