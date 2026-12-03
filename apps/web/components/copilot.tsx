"use client";

import { ArrowRight, BookOpenCheck, ChartNoAxesCombined, Network, Scale, Send, Sparkles } from "lucide-react";
import { WorkspaceLink as Link } from "@/components/workspace-link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { itemLink, shortId } from "@/lib/catalog";
import type { Citation, CopilotResult, Mode } from "@/lib/contracts";
import { provider, suggested } from "@/lib/provider";
import { liveProvider, type LiveRun } from "@/lib/live";
import { Evidence } from "./evidence";
import { Badge, Dialog, Heading, Panel } from "./ui";
import { useWorkspace } from "./workspace";

const modes = [
  { id: "grounded", name: "Grounded Q&A", icon: Sparkles },
  { id: "research", name: "Document research", icon: BookOpenCheck },
  { id: "financial", name: "Financial analysis", icon: ChartNoAxesCombined },
  { id: "compliance", name: "Policy comparison", icon: Scale },
  { id: "integrated", name: "Integrated workflow", icon: Network },
] as const;

function Result({ answer, cite }: { answer: CopilotResult; cite: (citation: Citation) => void }) {
  const { live } = useWorkspace();
  if (answer.kind === "abstained") return <div className="notice"><strong>Abstained</strong><p>{answer.reason}</p></div>;
  if (answer.kind === "citation") return <div className="stack">
    <div className="actions"><Badge status="completed">{live ? "Verified live claim" : "Verified recorded claim"}</Badge></div>
    <p><strong>{live ? "Verified value" : "Cedar reserve floor"}</strong> · {answer.citation.value}</p>
    <blockquote className="quote">{answer.citation.quote}</blockquote>
    <div className="actions">
      <button className="button" onClick={() => cite(answer.citation)}><BookOpenCheck size={16} />Source · Page {answer.citation.page}</button>
      {answer.workflow && <Link className="text-link" href={itemLink("/agents", answer.workflow.id)}>Inspect research trace</Link>}
    </div>
    {answer.additional?.map((item, index) => <section className="stack" key={`${item.reference}-${index}`}>
      <p><strong>Verified value</strong> · {item.value}</p><blockquote className="quote">{item.quote}</blockquote>
      <button className="button justify-self-start" onClick={() => cite(item)}>Source · Page {item.page}</button>
    </section>)}
  </div>;
  if (answer.kind === "financial") return <div className="stack"><Badge status="review_required" />
    <p><strong>{answer.customer.name}</strong> · {answer.customer.currency}</p><p>{answer.customer.report.summary}</p>
    <div className="scroll-table" tabIndex={0} aria-label="Recorded financial ratios"><table className="data-table">
      <thead><tr><th scope="col">Ratio</th><th scope="col">Recorded result</th></tr></thead>
      <tbody>{answer.customer.ratios.map((item) => <tr key={item.identity}><th scope="row">{item.name}</th>
        <td>{item.display === null ? "Unavailable" : `${item.display}${item.unit === "percent" ? "%" : "×"}`}</td></tr>)}</tbody>
    </table></div>
    <Link className="button justify-self-start" href={itemLink("/financial-risk", answer.customer.id)}>Open financial evidence <ArrowRight size={15} /></Link>
  </div>;
  if (answer.kind === "compliance") return <div className="stack"><Badge status={answer.scenario.status} />
    <p><strong>{answer.scenario.name}</strong> · {answer.scenario.asOf}</p><p>{answer.scenario.report.summary}</p>
    <Link className="button justify-self-start" href={itemLink("/compliance", answer.scenario.id)}>Open comparison <ArrowRight size={15} /></Link>
  </div>;
  return <div className="stack"><Badge status={answer.workflow.stage} />
    <p>{live ? "The workflow returned" : "Integrated analysis reached a human checkpoint after"} {answer.workflow.calls} {live ? "MCP tool calls." : "recorded MCP tool calls."}</p>
    <ul className="timeline">{answer.workflow.steps.filter((event) => event.tool).map((event) =>
      <li className="timeline-link" key={event.step}><code>{event.tool}</code><span className="label">{event.agent} · {shortId(event.execution ?? "")}</span>
        <Badge status={event.status} /></li>)}</ul>
    <Link className="button justify-self-start" href={`${itemLink("/agents", answer.workflow.id)}&review=1`}>Inspect checkpoint <ArrowRight size={15} /></Link>
  </div>;
}

type Conversation = { question: string; result: CopilotResult };

export function Copilot() {
  const params = useSearchParams();
  const { live, data: demo, modelConfigured, reload } = useWorkspace();
  const [mode, setMode] = useState<Mode>("grounded");
  const [question, setQuestion] = useState("");
  const [history, setHistory] = useState<Conversation[]>([]);
  const [citation, setCitation] = useState<Citation | null>(null);
  const [state, setState] = useState<"idle" | "loading" | "error">("idle");
  const [failure, setFailure] = useState("");
  const [progress, setProgress] = useState<LiveRun | null>(null);
  const [customer, setCustomer] = useState("");
  const [scenario, setScenario] = useState("");
  const submission = useRef<{ signature: string; key: string } | null>(null);
  const editor = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { if (params.get("start") === "1") editor.current?.focus(); }, [params]);
  const source = citation && demo.documents.find((item) => item.id === citation.document);
  const example = live && ["research", "integrated"].includes(mode) ? suggested.grounded : suggested[mode];

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const request = question.trim();
    if (!request || state === "loading") return;
    setState("loading");
    try {
      let result: CopilotResult;
      if (live) {
        const signature = JSON.stringify([mode, request, customer, scenario]);
        if (submission.current?.signature !== signature) {
          submission.current = { signature, key: crypto.randomUUID() };
        }
        result = await liveProvider(demo, {
          key: submission.current.key, customer: customer || undefined, scenario: scenario || undefined,
          progress: (run) => {
            setProgress(run);
            if (run.stage === "failed") submission.current = null;
          },
        }).resolve({ mode, question: request });
        await reload();
        submission.current = null;
      } else {
        result = await provider.resolve({ mode, question: request });
      }
      setHistory((previous) => [{ question: request, result }, ...previous]);
      setQuestion("");
      setState("idle");
    } catch (error) {
      setFailure((error as Error).message);
      setState("error");
    }
  }

  return <>
    <Heading title="AI Copilot" description={live ? "Run scoped banking analysis and inspect verified evidence." : "Explore recorded answers, evidence and banking analytical workflows."}
      actions={<Badge status={live ? "live" : "recorded_demo"} />} />
    <div className="stack copilot-workspace">
      <section className="panel stack">
        <div className="copilot-intro"><span className="marker"><Sparkles size={24} /></span>
          <div><h2>BankIntel AI assistant</h2><p className="muted">Choose a mode, then use its example to inspect a governed result.</p></div></div>
        <div className="mode-grid" aria-label="Analysis modes">{modes.map(({ id, name, icon: Icon }) =>
          <button type="button" className="mode-option" key={id} aria-pressed={mode === id} onClick={() => { setMode(id); setQuestion(""); }}>
            <Icon size={18} /><strong>{name}</strong></button>)}</div>
        <button className="button justify-self-start" onClick={() => { setQuestion(example); editor.current?.focus(); }}>
          Use example <ArrowRight size={15} /></button>
        <p className="label">{example}</p>
        <form className="composer stack" onSubmit={submit}>
          {live && (mode === "financial" || mode === "integrated") && <label><span className="label">Fictional customer</span>
            <select className="field" value={customer} onChange={(event) => setCustomer(event.target.value)}>
              <option value="">Scoped default</option>{demo.customers.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select></label>}
          {live && (mode === "compliance" || mode === "integrated") && <label><span className="label">Written-policy scenario</span>
            <select className="field" value={scenario} onChange={(event) => setScenario(event.target.value)}>
              <option value="">Scoped default</option>{demo.scenarios.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select></label>}
          <label><span className="label">Your question</span><textarea className="field" ref={editor} value={question}
            placeholder="Enter a supported question or use the example above" maxLength={500}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={(event) => {
              if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
                event.preventDefault(); event.currentTarget.form?.requestSubmit();
              }
            }} /></label>
          <div className="row-between"><small className="muted">{live ? "Live results use the local scoped API." : "Recorded results remain in this workspace."}</small>
            <button className="button primary" type="submit" disabled={!question.trim() || state === "loading" || (live && mode === "grounded" && !modelConfigured)}><Send size={15} />Send</button></div>
          {live && mode === "grounded" && !modelConfigured && <p className="notice">Grounded answering requires the verified local model.</p>}
          {state === "loading" && <p role="status">{live ? `Workflow ${progress?.stage ?? "submitting"} · ${progress?.calls ?? 0} tool calls` : "Opening recorded result…"}</p>}
          {state === "error" && <p className="notice" role="alert">{live ? failure : "The recorded result could not be opened."} Select Send to retry.</p>}
        </form>
      </section>
      {history.length > 0 && <Panel title="Conversation" description="Latest result first"
        action={<button className="button" onClick={() => setHistory([])}>Clear conversation</button>}>
        <div className="stack" aria-live="polite">{history.map((item, index) => <article className="history-item stack" key={history.length - index}>
          <h3>{item.question}</h3><Result answer={item.result} cite={setCitation} />
        </article>)}</div>
      </Panel>}
    </div>
    <Dialog title={source?.title ?? "Source evidence"} open={Boolean(citation && source)} close={() => setCitation(null)} drawer>
      {citation && source && <Evidence key={citation.reference} document={source} selectedPage={citation.page} />}
    </Dialog>
  </>;
}
