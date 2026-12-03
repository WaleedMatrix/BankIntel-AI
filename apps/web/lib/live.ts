import type { Citation, DemoData, IntelligenceProvider, Mode, SourceDocument, Workflow } from "./contracts";

export type Identity = { username: "analyst" | "reviewer"; reviewer: boolean };
export type Challenge = { run_id: string; version: number; draft_digest: string; checkpoint_id: string; interrupt_id: string };
export type LiveRun = Workflow & {
  challenge: Challenge | null;
  receipt: { reviewer: string; decided_at: string; reason: string | null; decision: "approve" | "reject" } | null;
  issue: string | null;
  limitations: string[];
  answer: {
    status: string; reason: string | null;
    claims: { value: string; citation: {
      version_id: string; run_id: string; quote: string;
      reference: { page: { page_number: number }; block_index: number };
      span: { start: number; end: number } | null;
    } }[];
  } | null;
};
export type LiveData = Omit<DemoData, "workflows"> & { workflows: LiveRun[]; modelConfigured: boolean };

const failureText: Record<string, string> = {
  sign_in_required: "Sign in with a local analyst or reviewer credential.",
  model_unavailable: "The verified local model is unavailable. Check the backend model configuration.",
  workflow_unavailable: "The run is unavailable to this session. A backend restart clears in-memory checkpoints.",
  review_stale_or_invalid: "The checkpoint has changed or this decision was already submitted. Refresh the run.",
  review_not_authorized: "Sign in as an authorized reviewer to submit a decision.",
  workflow_queue_full: "The local workflow queue is full. Wait for an active analysis to finish.",
  workflow_busy: "An active workflow holds the execution slot. Retry shortly.",
  workflow_execution_failed: "The local MCP workflow failed. Check the backend and verified model configuration before retrying.",
  workflow_deadline_exceeded: "The workflow reached its execution deadline. Inspect its trace before retrying.",
};

export class LiveError extends Error {
  constructor(readonly code: string, readonly status: number) {
    super(failureText[code] ?? code.replaceAll("_", " "));
  }
}

export async function api<T>(endpoint: string, method = "GET", body?: unknown): Promise<T> {
  let result: Response;
  try {
    result = await fetch(`/api/v1/live/${endpoint}`, {
      method, credentials: "same-origin", cache: "no-store",
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(20_000),
    });
  } catch {
    throw new LiveError("Local API unavailable. Check the backend and retry.", 503);
  }
  if (!result.ok) {
    const payload = await result.json().catch(() => null);
    const code = typeof payload?.detail === "string" ? payload.detail : "Local API unavailable. Check the backend and retry.";
    throw new LiveError(code, result.status);
  }
  return result.status === 204 ? undefined as T : await result.json() as T;
}

export function launch(mode: Mode, objective: string, key: string, customer?: string, scenario?: string) {
  return api<LiveRun>("workflows", "POST", { mode, objective, key, customer, scenario });
}

export function citationsOf(run: LiveRun): Citation[] {
  return (run.answer?.claims ?? []).map((claim) => {
    const ref = claim.citation;
    const span = ref.span ? ` · characters ${ref.span.start}–${ref.span.end}` : "";
    return {
      document: `${ref.version_id}:${ref.run_id}`, page: ref.reference.page.page_number,
      value: claim.value, quote: ref.quote,
      reference: `${ref.run_id} · block ${ref.reference.block_index}${span}`,
    };
  });
}

export function liveProvider(data: DemoData, options: {
  key: string;
  customer?: string;
  scenario?: string;
  progress: (run: LiveRun) => void;
}): IntelligenceProvider {
  return {
    mode: "live",
    data,
    async resolve({ mode, question }) {
      let run = await launch(mode, question, options.key, options.customer, options.scenario);
      options.progress(run);
      const deadline = Date.now() + 660_000;
      while (run.stage === "queued" || run.stage === "running") {
        if (Date.now() >= deadline) throw new Error("Polling timed out. Inspect the run in Agent Operations.");
        await new Promise((resolve) => setTimeout(resolve, 900));
        run = await api<LiveRun>(`workflows/${run.id}`);
        options.progress(run);
      }
      if (run.stage === "failed") {
        throw new LiveError(run.issue ?? "workflow_execution_failed", 503);
      }
      if (mode === "research" || mode === "grounded") {
        const [citation, ...additional] = citationsOf(run);
        return citation ? { kind: "citation", citation, additional, workflow: run } : {
          kind: "abstained",
          reason: run.answer?.reason?.replaceAll("_", " ") ??
            "No verified answer was released. Inspect the workflow for its limitations.",
        };
      }
      return { kind: "integrated", workflow: run };
    },
  };
}

type Page = {
  page_number: number; quality_flags: string[]; omitted_untrusted_tables: number;
  scope: { review_required: boolean };
  blocks: { block_index: number; block: {
    section_path: string[]; method: string; text: string | null;
    table: { rows: string[][]; header_rows: number; footnotes: string[] } | null;
  } }[];
};

export async function inspect(document: SourceDocument, page: number): Promise<SourceDocument> {
  const result = await api<Page>(`documents/${document.version}/${document.source}/pages/${page}`);
  return {
    ...document,
    pages: result.blocks.map(({ block_index, block }) => ({
      page: result.page_number, section: block.section_path.join(" / "), method: block.method,
      excerpt: block.text, rows: block.table?.rows ?? [], headers: block.table?.header_rows ?? 0,
      notes: block.table?.footnotes ?? [], reference: `${document.source} · block ${block_index}`,
    })),
    limitations: [...new Set([
      ...document.limitations, ...result.quality_flags,
      ...(result.scope.review_required ? ["Extraction evidence required review"] : []),
      ...(result.omitted_untrusted_tables > 0 ? ["Uncertain table structure withheld"] : []),
    ])],
  };
}
