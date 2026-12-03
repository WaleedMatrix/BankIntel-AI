"use client";

import { ChartNoAxesCombined, ListFilter, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { formatAmount } from "@/lib/catalog";
import type { Ratio } from "@/lib/contracts";
import { useWorkspace } from "@/components/workspace";
import { Details, ReportButton, ReviewNotice } from "./evidence";
import { FinancialChart } from "./financial-chart";
import { useSelection } from "./selection";
import { Badge, Dialog, Empty, Heading, Panel, label } from "./ui";

const balances = ["total_assets", "total_liabilities", "total_equity", "revenue", "net_income", "operating_cash_flow"];

function ratioValue(value: string | null, unit: string) {
  if (value === null) return "Unavailable";
  return `${value}${unit === "percent" ? "%" : unit === "multiple" ? "×" : " pp"}`;
}

function RatioDetails({ ratio }: { ratio: Ratio }) {
  return <div className="stack">
    <div className="actions"><Badge status={ratio.status} /><strong>{ratioValue(ratio.display, ratio.unit)}</strong></div>
    <Details items={[
      ["Numerator", ratio.numerator], ["Denominator", ratio.denominator], ["Formula version", ratio.version],
      ["Prior period", ratioValue(ratio.prior, ratio.unit)],
      ["Calculation code", ratio.code ? label(ratio.code) : "No issue reported"],
      ["Calculation ID", <code key="id">{ratio.identity}</code>],
    ]} />
    <p className="notice">{ratio.limitation}</p>
    <h3>Attributed statement inputs</h3>
    {ratio.operands.length ? ratio.operands.map((operand, index) => <section className="panel" key={index}>
      <h3>{label(operand.role)} · {label(operand.field)}</h3>
      <Details items={[
        ["Original operand", `${formatAmount(operand.value, operand.currency)} · ${operand.scale}`],
        ["Period", operand.period], ["Statement version", <code key="s">{operand.statement}</code>],
        ["Synthetic evidence", <code key="e">{operand.evidence}</code>],
      ]} />
    </section>) : <Empty title="Operands unavailable" description="No verified operands are recorded for this calculation." />}
  </div>;
}

export function Finances() {
  const { data: demo } = useWorkspace();
  const [selected, select] = useSelection("customer-01");
  const [search, setSearch] = useState("");
  const [ratio, setRatio] = useState<Ratio | null>(null);
  const customer = demo.customers.find((item) => item.id === selected) ?? demo.customers[0];
  const matches = demo.customers.filter((item) => `${item.name} ${item.id}`.toLowerCase().includes(search.trim().toLowerCase()));
  return <>
    <Heading title="Financial risk intelligence" description="Inspect versioned statements, deterministic ratios and review indicators."
      actions={customer && <ReportButton report={customer.report} />} />
    {customer && <div className="stack">
      <Panel title="Customer profile" action={<Badge status="internal">Internal · Synthetic</Badge>}>
        <div className="fields selection-bar">
          <label><span className="label">Find a customer</span><input className="field" inputMode="search" value={search}
            placeholder="Search by name or identifier" onChange={(event) => setSearch(event.target.value)} /></label>
          <label><span className="label">Fictional customer</span><select className="field" value={customer.id} onChange={(event) => select(event.target.value)}>
            {!matches.some((item) => item.id === customer.id) && <option value={customer.id}>{customer.name}</option>}
            {matches.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}</select></label>
          <div className="actions"><span className="label">{label(customer.type)} · {label(customer.sector)}</span><Badge status={customer.currency} /></div>
        </div>
        <p className="label">{customer.id} · {customer.periods.map((period) => period.label).join(" and ")}
          {search && ` · ${matches.length} matching customers`}</p>
      </Panel>
      <div className="grid-2">
        <Panel title="Balance sheet comparison" description={`Two recorded reporting periods · ${customer.currency}`} action={<ChartNoAxesCombined size={20} />}>
          <FinancialChart key={customer.id} customer={customer} />
        </Panel>
        <Panel title="Statement summary" description="Amounts in reporting currency">
          <div className="scroll-table statement-table" tabIndex={0} aria-label="Comparative statements">
            <table className="data-table">
              <thead><tr><th scope="col">Line item</th>{customer.periods.map((period) => <th scope="col" key={period.id}>{period.label}</th>)}</tr></thead>
              <tbody>{balances.map((field) => <tr key={field}><th scope="row">{label(field)}</th>{customer.periods.map((period) =>
                <td key={period.id}>{formatAmount(period.balances[field], customer.currency)}</td>)}</tr>)}</tbody>
            </table>
          </div>
        </Panel>
      </div>
      <Panel title="Ratio analysis" description="Select a calculation to inspect its formula, evidence and limitations." action={<ListFilter size={19} />}>
        <div className="ratio-grid">{customer.ratios.map((item) => <button className="metric ratio-tile" key={item.id} onClick={() => setRatio(item)}>
          <span className="label">{item.name}</span><span className="value">{ratioValue(item.display, item.unit)}</span>
          <small className="muted">{customer.periods.at(-1)?.label} · Prior {ratioValue(item.prior, item.unit)}</small><Badge status={item.status} />
        </button>)}</div>
      </Panel>
      <Panel title="Risk indicators" description={`Synthetic ruleset ${customer.rule}`} action={<ShieldCheck size={20} />}>
        <div className="scroll-table" tabIndex={0} aria-label="Financial risk indicators">
          <table className="data-table"><thead><tr><th scope="col">Indicator</th><th scope="col">Result</th><th scope="col">Rule trigger</th><th scope="col">Status</th></tr></thead>
            <tbody>{customer.indicators.map((item, index) => <tr key={`${customer.id}:${item.category}:${item.calculation ?? index}`}><th scope="row">{label(item.category.replaceAll("-", " "))}</th>
              <td>{ratioValue(item.value, item.unit)}</td><td>{item.operator} {ratioValue(item.threshold, item.unit)}</td><td><Badge status={item.status} /></td></tr>)}</tbody>
          </table>
        </div>
      </Panel>
      <ReviewNotice>Financial indicators apply to fictional records and support analyst review. A human is responsible for any consequential banking decision.</ReviewNotice>
    </div>}
    <Dialog title={ratio?.name ?? "Ratio details"} open={Boolean(ratio)} close={() => setRatio(null)} drawer>
      {ratio && <RatioDetails ratio={ratio} />}
    </Dialog>
  </>;
}
