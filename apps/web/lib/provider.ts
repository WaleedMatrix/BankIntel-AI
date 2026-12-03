import type { CopilotResult, DemoData, IntelligenceProvider, Mode } from "./contracts";
import snapshot from "./snapshot.json";

const recordedData = snapshot as DemoData;
export const suggested: Record<Mode, string> = {
  grounded: "What is the Cedar reserve floor?",
  research: "Inspect the Cedar reserve policy evidence.",
  financial: "Analyze the financial statements for Cedar Customer 01.",
  compliance: "Compare the fictional credit approval requirements.",
  integrated: "Open the recorded integrated banking analysis.",
};

const normalize = (text: string) => text.trim().toLowerCase().replace(/[?!.]+$/, "").replace(/\s+/g, " ");

export const provider: IntelligenceProvider = {
  mode: "recorded",
  data: recordedData,
  async resolve({ mode, question }): Promise<CopilotResult> {
    const equal = normalize(question) === normalize(suggested[mode]);
    if (mode === "grounded" || mode === "research") {
      const known = equal || normalize(question) === normalize(suggested.grounded);
      if (known && recordedData.citation) {
        return { kind: "citation", citation: recordedData.citation,
          workflow: mode === "research" ? recordedData.workflows.find((item) => item.kind === "research") : undefined };
      }
    }
    if (mode === "financial") {
      const identity = normalize(question).match(/^(?:analyze the financial statements for )?(?:fictional )?(?:cedar )?customer[- ](\d{2})$/)?.[1];
      const customer = identity && recordedData.customers.find((item) => item.id === `customer-${identity}`);
      if (customer) return { kind: "financial", customer };
    }
    if (mode === "compliance" && equal) {
      const scenario = recordedData.scenarios.find((item) => item.id === "compliance-02");
      if (scenario) return { kind: "compliance", scenario };
    }
    if (mode === "integrated" && equal) {
      const workflow = recordedData.workflows.find((item) => item.kind === "integrated");
      if (workflow) return { kind: "integrated", workflow };
    }
    return { kind: "abstained", reason: "This workspace has no recorded result for that request. Choose a suggested analysis or use an available customer identifier in Financial analysis." };
  },
};

export const demo = provider.data;
