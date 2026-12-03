"use client";

import { ArrowRight, Scale, ShieldCheck } from "lucide-react";
import type { Terms } from "@/lib/contracts";
import { useWorkspace } from "@/components/workspace";
import { Details, ReportButton, ReviewNotice } from "./evidence";
import { useSelection } from "./selection";
import { Badge, Empty, Heading, Panel, label } from "./ui";

function Requirement({ title, terms }: { title: string; terms: Terms | null }) {
  return <Panel title={title} action={<Scale size={18} />}>
    {terms ? <div className="stack">
      <blockquote className="quote">{terms.action}</blockquote>
      <Details items={[
        ["Modality", label(terms.modality)], ["Applicability", terms.applicability],
        ["Threshold", terms.threshold], ["Review frequency", terms.frequency],
        ["Effective date", terms.effective], ["Deadline", terms.deadline], ["Authority", terms.authority],
        ["Qualifications", terms.exceptions.length ? terms.exceptions.join(" · ") : "None recorded"],
      ]} />
      <details><summary className="text-link cursor-pointer">Source and version references</summary>
        <Details items={[
          ["Version fingerprint", <code key="version">{terms.version}</code>],
          ["Synthetic source records", <ul className="m-0" key="source">{terms.evidence.map((item) => <li key={item}><code>{item}</code></li>)}</ul>],
        ]} /></details>
    </div> : <Empty title="Policy evidence unavailable" description="This scenario has no governed internal policy record to compare." />}
  </Panel>;
}

export function Compliance() {
  const { data: demo } = useWorkspace();
  const [selected, select] = useSelection("compliance-02");
  const scenario = demo.scenarios.find((item) => item.id === selected) ?? demo.scenarios[0];
  const counts = [
    ["Available scenarios", demo.scenarios.length],
    ["Potential gaps", demo.scenarios.filter((item) => item.status === "potential_gap").length],
    ["Aligned", demo.scenarios.filter((item) => item.status === "aligned").length],
    ["Conflicting", demo.scenarios.filter((item) => item.status === "conflicting_evidence").length],
  ] as const;
  return <>
    <Heading title="Compliance intelligence" description="Compare written obligations with policy terms and trace field-level findings."
      actions={scenario && <ReportButton report={scenario.report} />} />
    {scenario && <div className="stack">
      <div className="metrics">{counts.map(([name, count]) => <div className="metric" key={name}>
        <span className="label">{name}</span><span className="value">{count}</span>
      </div>)}</div>
      <Panel title="Policy comparison" action={<Badge status={scenario.status} />}>
        <div className="fields selection-bar">
          <label><span className="label">Synthetic comparison scenario</span><select className="field" value={scenario.id} onChange={(event) => select(event.target.value)}>
            {demo.scenarios.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}
          </select></label>
          <div className="actions"><Badge status="review_required" /><span className="label">As of {scenario.asOf}</span></div>
        </div>
      </Panel>
      <ReviewNotice>Written-policy comparison supports analyst review. Operational and legal compliance require separate assessment.</ReviewNotice>
      <div className="grid-2">
        <Requirement title="Regulatory obligation" terms={scenario.regulation} />
        <Requirement title="Internal policy" terms={scenario.policy} />
      </div>
      <Panel title="Field comparison" description="Deterministic findings for the selected obligation and policy." action={<ShieldCheck size={20} />}>
        {scenario.fields.length ? <div className="scroll-table" tabIndex={0} aria-label="Comparison findings">
          <table className="data-table"><thead><tr><th scope="col">Field</th><th scope="col">Finding</th><th scope="col">Rule outcome</th></tr></thead>
            <tbody>{scenario.fields.map((field) => <tr key={field.field}><th scope="row">{label(field.field)}</th>
              <td><Badge status={field.status} /></td><td><ArrowRight size={14} className="mr-1 inline" />{label(field.code)}</td></tr>)}</tbody></table>
        </div> : <Empty title="No field findings available" description="Inspect the analytical report for the comparison limitations." />}
      </Panel>
    </div>}
  </>;
}
