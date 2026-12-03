/** Display-safe projections of the governed fixture and Task 502 records. */
export type Period = { id: string; label: string; end: string; statement: string; balances: Record<string, string> };
export type Operand = { role: string; field: string; value: string; currency: string; scale: string; period: string; statement: string; evidence: string };
export type Ratio = { id: string; name: string; status: string; display: string | null; prior: string | null; unit: string; code: string | null; identity: string; version: string; operands: Operand[]; numerator: string; denominator: string; limitation: string };
export type Indicator = { category: string; status: string; operator: string; threshold: string; value: string | null; unit: string; calculation: string | null };
export type Report = { id: string; summary: string; access: string; review: boolean; limitations: string[]; missing: string[]; evidence?: string[] };
export type Customer = { id: string; name: string; sector: string; type: string; currency: string; periods: Period[]; ratios: Ratio[]; indicators: Indicator[]; rule: string; report: Report };
export type Terms = { action: string; modality: string; applicability: string; threshold: string; frequency: string; effective: string; deadline: string; exceptions: string[]; authority: string; evidence: string[]; version: string };
export type Scenario = { id: string; name: string; status: string; condition: string; asOf: string; regulation: Terms; policy: Terms | null; fields: { field: string; status: string; code: string }[]; report: Report };
export type EvidencePage = { page: number; section: string; method: string; excerpt: string | null; rows: string[][]; headers: number; notes: string[]; reference: string };
export type SourceDocument = { id: string; title: string; kind: string; origin: string; classification: string; version: string; status: string; eligibility: string; count: number | null; source: string; pages: EvidencePage[]; limitations: string[]; lineage: string; effective: string };
export type WorkflowStep = { step: number; agent: string; action: string; tool: string | null; status: string; code: string | null; duration: number; started: string; completed: string; execution: string | null; review: boolean };
export type Workflow = { id: string; kind: "research" | "financial" | "compliance" | "integrated"; objective: string; route: string; agents: string[]; stage: string; outcome: string; elapsed: number; calls: number; at: string; steps: WorkflowStep[]; digest: string | null; reports: Report[]; customer: string | null; scenario: string | null };
export type Citation = { document: string; page: number; value: string; quote: string; reference: string };
export type DemoData = { schema: number; customers: Customer[]; scenarios: Scenario[]; documents: SourceDocument[]; workflows: Workflow[]; citation: Citation | null; toolCount: number };
export type Mode = "grounded" | "research" | "financial" | "compliance" | "integrated";
export type CopilotResult =
  | { kind: "citation"; citation: Citation; additional?: Citation[]; workflow?: Workflow }
  | { kind: "financial"; customer: Customer }
  | { kind: "compliance"; scenario: Scenario }
  | { kind: "integrated"; workflow: Workflow }
  | { kind: "abstained"; reason: string };

/** Live adapters must explicitly implement this boundary and preserve result provenance. */
export interface IntelligenceProvider {
  readonly mode: "recorded" | "live";
  readonly data: DemoData;
  resolve(request: { mode: Mode; question: string }): Promise<CopilotResult>;
}
