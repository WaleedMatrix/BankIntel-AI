"use client";

import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { formatAmount, humanize } from "@/lib/catalog";
import type { Customer } from "@/lib/contracts";

const series = [
  { key: "total_assets", color: "#2c9b88" },
  { key: "total_liabilities", color: "#587ab3" },
  { key: "total_equity", color: "#ac87c8" },
];

export function FinancialChart({ customer }: { customer: Customer }) {
  const data = customer.periods.map((period) => ({
    period: period.label,
    ...Object.fromEntries(series.map(({ key }) => [key, period.balances[key] == null ? null : Number(period.balances[key])])),
  }));
  return <div className="stack">
    <div className="chart-key">{series.map(({ key, color }) =>
      <span key={key}><i style={{ background: color }} />{humanize(key)}</span>)}</div>
    <figure className="chart" aria-label={`Balance sheet comparison in ${customer.currency}`}>
      <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 500, height: 235 }}>
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 2, left: 0 }} barGap={6} barSize={30} accessibilityLayer>
          <CartesianGrid stroke="var(--line)" vertical={false} strokeDasharray="4 4" />
          <XAxis dataKey="period" stroke="var(--muted)" fontSize={13} tickLine={false} axisLine={false} />
          <YAxis stroke="var(--muted)" fontSize={12} tickLine={false} axisLine={false} width={57}
            tickFormatter={(value: number) => Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(value)} />
          <Tooltip cursor={{ fill: "var(--subtle)" }} content={({ active, label }) => {
            const period = customer.periods.find((item) => item.label === label);
            return active && period ? <div className="chart-tooltip"><strong>{period.label}</strong>{series.map(({ key }) =>
              <p key={key}>{humanize(key)} · {formatAmount(period.balances[key], customer.currency)}</p>)}</div> : null;
          }} />
          {series.map(({ key, color }) => <Bar key={key} dataKey={key} name={humanize(key)} fill={color}
            radius={[4, 4, 0, 0]} isAnimationActive={false} />)}
        </BarChart>
      </ResponsiveContainer>
    </figure>
    <details>
      <summary className="text-link cursor-pointer">View exact chart values</summary>
      <div className="scroll-table" tabIndex={0} aria-label="Exact chart values">
        <table className="data-table">
          <thead><tr><th scope="col">Balance</th>{customer.periods.map((period) => <th key={period.id} scope="col">{period.label}</th>)}</tr></thead>
          <tbody>{series.map(({ key }) => <tr key={key}><th scope="row">{humanize(key)}</th>{customer.periods.map((period) =>
            <td key={period.id}>{formatAmount(period.balances[key], customer.currency)}</td>)}</tr>)}</tbody>
        </table>
      </div>
    </details>
  </div>;
}
