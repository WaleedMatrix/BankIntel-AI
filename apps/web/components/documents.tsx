"use client";

import { FileText, Search } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { useWorkspace } from "@/components/workspace";
import { Details, Evidence } from "./evidence";
import { Badge, Dialog, Empty, Heading, Panel } from "./ui";

export function Documents() {
  const params = useSearchParams();
  return <Catalog key={params.get("item") ?? "catalog"} initial={params.get("item")} />;
}

function Catalog({ initial }: { initial: string | null }) {
  const { data: demo, live } = useWorkspace();
  const [selected, select] = useState(initial);
  const [query, setQuery] = useState("");
  const [access, setAccess] = useState("");
  const [status, setStatus] = useState("");
  const [kind, setKind] = useState("");
  const [processing, setProcessing] = useState("");
  const [sort, setSort] = useState("collection");
  const rows = demo.documents.filter((doc) => (!access || doc.classification === access) &&
    (!kind || doc.kind === kind) && (!processing || doc.status === processing) &&
    (!status || doc.eligibility === status) && `${doc.title} ${doc.origin} ${doc.kind}`.toLowerCase().includes(query.trim().toLowerCase()));
  if (sort === "title") rows.sort((left, right) => left.title.localeCompare(right.title));
  if (sort === "pages") rows.sort((left, right) => (right.count ?? -1) - (left.count ?? -1));
  const document = demo.documents.find((doc) => doc.id === selected);
  return <>
    <Heading title="Document intelligence" description="Inspect evidence eligibility, physical pages and source provenance." />
    <div className="stack">
      <Panel title="Evidence catalog" description={`${demo.documents.length} ${live ? "scoped" : "recorded"} sources`}>
        <div className="fields mb-4">
          <label className="search-box grow"><Search size={17} /><input aria-label="Search documents" placeholder="Search titles, origins or types" value={query}
            onChange={(event) => setQuery(event.target.value)} /></label>
          <select className="field" aria-label="Classification" value={access} onChange={(event) => setAccess(event.target.value)}>
            <option value="">All classifications</option>{Array.from(new Set(demo.documents.map((doc) => doc.classification))).map((value) => <option key={value}>{value}</option>)}
          </select>
          <select className="field" aria-label="Eligibility" value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="">All eligibility states</option><option value="eligible">Eligible</option><option value="withheld">Withheld</option>
          </select>
          <select className="field" aria-label="Document type" value={kind} onChange={(event) => setKind(event.target.value)}>
            <option value="">All types</option>{Array.from(new Set(demo.documents.map((doc) => doc.kind))).map((value) => <option key={value}>{value}</option>)}
          </select>
          <select className="field" aria-label="Extraction status" value={processing} onChange={(event) => setProcessing(event.target.value)}>
            <option value="">All extraction states</option>{Array.from(new Set(demo.documents.map((doc) => doc.status))).map((value) =>
              <option value={value} key={value}>{value.replaceAll("_", " ")}</option>)}
          </select>
          <select className="field" aria-label="Sort documents" value={sort} onChange={(event) => setSort(event.target.value)}>
            <option value="collection">Collection order</option><option value="title">Title A to Z</option><option value="pages">Most pages</option>
          </select>
        </div>
        <p className="label mb-2" role="status">{rows.length} sources shown</p>
        {rows.length ? <div className="scroll-table" tabIndex={0} aria-label="Document catalog table">
          <table className="data-table"><thead><tr><th scope="col">Document</th><th scope="col">Type</th><th scope="col">Classification</th>
            <th scope="col">Extraction</th><th scope="col">Eligibility</th><th scope="col">Pages</th></tr></thead>
            <tbody>{rows.map((doc) => <tr key={doc.id}><td>
              <button className="list-button flex items-start gap-2" onClick={() => select(doc.id)}><FileText size={17} className="mt-0.5" />{doc.title}</button>
              <small className="muted">{doc.origin} · <code title={doc.version}>{doc.version.slice(0, 12)}</code></small>
            </td><td>{doc.kind}</td><td>{doc.classification}</td><td><Badge status={doc.status} /></td>
              <td><Badge status={doc.eligibility} /></td><td>{doc.count ?? "Unknown"}</td></tr>)}</tbody>
          </table>
        </div> : <Empty title="No matching sources" description="Change the search term or reset the catalog filters."
          action={<button className="button mt-2" onClick={() => { setQuery(""); setAccess(""); setStatus(""); setKind(""); setProcessing(""); }}>Reset filters</button>} />}
      </Panel>
      <Panel title="Evidence access" description={live ? "Live catalog policy" : "Recorded catalog policy"}>
        <Details items={[["Synthetic previews", "Available for eligible fixture evidence."], ["Public inventory", "Source metadata only. Document bytes and evidence excerpts are excluded."]]} />
      </Panel>
    </div>
    <Dialog title={document?.title ?? "Document details"} open={Boolean(document)} close={() => select(null)} drawer>
      {document && <Evidence key={document.id} document={document} />}
    </Dialog>
  </>;
}
