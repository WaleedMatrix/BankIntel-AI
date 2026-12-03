"use client";

import { FileCheck2, ShieldAlert } from "lucide-react";
import { WorkspaceLink as Link } from "@/components/workspace-link";
import { useEffect, useState, type ReactNode } from "react";
import { itemLink } from "@/lib/catalog";
import type { Report, SourceDocument } from "@/lib/contracts";
import { inspect } from "@/lib/live";
import { useWorkspace } from "@/components/workspace";
import { Badge, Dialog, Empty, label } from "./ui";

export function Details({ items }: { items: [string, ReactNode][] }) {
  return <dl className="details-list">{items.map(([name, value]) => <div className="contents" key={name}>
    <dt>{name}</dt><dd>{value}</dd>
  </div>)}</dl>;
}

export function Evidence({ document: original, selectedPage }: { document: SourceDocument; selectedPage?: number }) {
  const { data: demo, live } = useWorkspace();
  const [selection, setSelection] = useState(selectedPage ?? original.pages[0]?.page ?? 1);
  const [loaded, setLoaded] = useState<{ page: number; document?: SourceDocument; error?: string }>();
  const [retry, setRetry] = useState(0);
  const document = loaded?.page === selection ? loaded.document ?? original : original;
  const blocks = document.pages.filter((item) => item.page === selection);
  const eligible = original.eligibility === "eligible";
  const pages = live && eligible
    ? Array.from({ length: original.count ?? 0 }, (_, index) => index + 1)
    : Array.from(new Set(document.pages.map((item) => item.page)));
  const versions = demo.documents.filter((item) => item.lineage === document.lineage && item.id !== document.id);
  useEffect(() => {
    if (!live || !eligible) return;
    let current = true;
    void inspect(original, selection).then((result) => {
      if (current) setLoaded({ page: selection, document: result });
    }, (error: Error) => {
      if (current) setLoaded({ page: selection, error: error.message });
    });
    return () => { current = false; };
  }, [original, selection, live, eligible, retry]);
  return <div className="stack">
    <div className="actions"><Badge status={document.eligibility} /><Badge status={document.classification} /><Badge status={document.status} /></div>
    <Details items={[
      ["Provenance", document.origin], ["Version", <code key="version">{document.version}</code>],
      ["Physical pages", document.count ?? "Unknown"], ["Effective date", document.effective],
      ["Source", <code key="source">{document.source}</code>],
    ]} />
    {versions.length > 0 && <div className="actions"><span className="label">Other versions</span>{versions.map((item) =>
      <Link className="button" href={itemLink("/documents", item.id)} key={item.id}>{item.title}</Link>)}</div>}
    {document.limitations.length > 0 && <div className="notice"><ul>{document.limitations.map((item) => <li key={item}>{label(item)}</li>)}</ul></div>}
    {pages.length ? <>
      <label><span className="label">Physical page</span><select aria-label="Physical page" className="field" value={selection}
        onChange={(event) => setSelection(Number(event.target.value))}>{pages.map((page) => <option key={page}>{page}</option>)}</select></label>
      {live && loaded?.page !== selection && <p role="status">Loading verified source page…</p>}
      {loaded?.page === selection && loaded.error && <p role="alert" className="notice">{loaded.error} <button className="list-button" onClick={() => setRetry(retry + 1)}>Retry page</button></p>}
      {live && loaded?.page === selection && loaded.document && !blocks.length && <p className="notice">No eligible blocks are available on this physical page.</p>}
      {blocks.map((block) => <section className="stack" key={block.reference}>
        <div className="row-between"><h3>{block.section || "Source excerpt"}</h3><Badge status={block.method} /></div>
        {block.excerpt && <blockquote className="quote">{block.excerpt}</blockquote>}
        {block.rows.length > 0 && <div className="scroll-table" tabIndex={0} aria-label="Extracted table rows">
          <table className="data-table">
            {block.headers > 0 && <thead>{block.rows.slice(0, block.headers).map((row, index) =>
              <tr key={index}>{row.map((value, column) => <th scope="col" key={column}>{value}</th>)}</tr>)}</thead>}
            <tbody>{block.rows.slice(block.headers).map((row, index) =>
              <tr key={index}>{row.map((value, column) => <td key={column}>{value}</td>)}</tr>)}</tbody>
          </table>
        </div>}
        {block.notes.length > 0 && <ul className="source-list">{block.notes.map((item, index) => <li key={index}>{item}</li>)}</ul>}
        <code className="muted">{block.reference}</code>
      </section>)}
    </> : <Empty title="Evidence preview unavailable" description={live ? "Only inventory metadata is available for this source." : "The recorded workspace contains inventory metadata for this source."} />}
  </div>;
}

export function ReportContents({ report }: { report: Report }) {
  return <div className="stack">
    <div className="actions"><Badge status={report.access} />{report.review && <Badge status="review_required" />}</div>
    <p>{report.summary}</p>
    {report.missing.length > 0 && <section><h3>Missing information</h3><ul className="source-list">{report.missing.map((item) => <li key={item}>{label(item)}</li>)}</ul></section>}
    {report.limitations.length > 0 && <section><h3>Analysis limitations</h3><ul className="source-list">{report.limitations.map((item) => <li key={item}>{label(item)}</li>)}</ul></section>}
    {Boolean(report.evidence?.length) && <details>
      <summary className="text-link cursor-pointer">Supporting evidence records</summary>
      <ul className="source-list">{report.evidence?.map((item) => <li key={item}><code>{item}</code></li>)}</ul>
    </details>}
    <Details items={[["Report fingerprint", <code key="id">{report.id}</code>]]} />
  </div>;
}

export function ReportButton({ report }: { report: Report }) {
  const [open, setOpen] = useState(false);
  return <>
    <button className="button" onClick={() => setOpen(true)}><FileCheck2 size={16} />View analytical report</button>
    <Dialog title="Analytical report" open={open} close={() => setOpen(false)} drawer>
      <ReportContents report={report} />
    </Dialog>
  </>;
}

export function ReviewNotice({ children }: { children: ReactNode }) {
  return <div className="notice flex items-start gap-2"><ShieldAlert size={17} className="mt-0.5" /><p>{children}</p></div>;
}
