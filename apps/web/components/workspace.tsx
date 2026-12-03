"use client";

import { createContext, useCallback, useContext, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { api, LiveError, type Identity, type LiveData } from "@/lib/live";
import { demo } from "@/lib/provider";
import type { DemoData } from "@/lib/contracts";
import { Empty, Heading, Panel } from "./ui";

type Workspace = {
  live: boolean; data: DemoData; identity: Identity | null; connected: boolean;
  modelConfigured: boolean; reload: () => Promise<void>; signOut: () => Promise<void>;
};

const empty: DemoData = { schema: 1, customers: [], scenarios: [], documents: [], workflows: [], citation: null, toolCount: 0 };
const WorkspaceContext = createContext<Workspace>({
  live: false, data: demo, identity: null, connected: true, modelConfigured: false,
  reload: async () => {}, signOut: async () => {},
});

export function useWorkspace() {
  return useContext(WorkspaceContext);
}

export function WorkspaceProvider({ live, children }: { live: boolean; children: ReactNode }) {
  const [identity, setIdentity] = useState<Identity | null>(null);
  const [data, setData] = useState<LiveData | null>(null);
  const [error, setError] = useState("");
  const [checking, setChecking] = useState(true);
  const [signingIn, setSigningIn] = useState(false);

  const reload = useCallback(async () => {
    try {
      const incoming = await api<LiveData>("workspace");
      setData(incoming);
      setError("");
    } catch (failure) {
      setData(null);
      if (failure instanceof LiveError && failure.status === 401) setIdentity(null);
      setError((failure as Error).message);
    }
  }, []);

  const check = useCallback(async () => {
    setChecking(true);
    try {
      const operator = await api<Identity>("session");
      setIdentity(operator);
      await reload();
    } catch (failure) {
      setIdentity(null);
      setData(null);
      setError(failure instanceof LiveError && failure.status === 401 ? "" : (failure as Error).message);
    } finally {
      setChecking(false);
    }
  }, [reload]);

  useEffect(() => {
    if (!live) return;
    const timer = setTimeout(() => { void check(); }, 0);
    return () => clearTimeout(timer);
  }, [live, check]);

  async function signOut() {
    try {
      await api("session", "DELETE");
      setIdentity(null);
      setData(null);
      setError("");
    } catch (failure) {
      setError((failure as Error).message);
    }
  }

  const connected = !live || Boolean(identity && data);
  return <WorkspaceContext.Provider value={{
    live, data: live ? data ?? empty : demo, identity, connected, modelConfigured: Boolean(data?.modelConfigured), reload, signOut,
  }}>
    {connected ? children : liveAccess()}
  </WorkspaceContext.Provider>;

  function liveAccess() {
    async function signIn(event: FormEvent<HTMLFormElement>) {
      event.preventDefault();
      if (signingIn) return;
      const form = event.currentTarget;
      const input = new FormData(form);
      setSigningIn(true);
      setError("");
      try {
        const result = await api<Identity>("session", "POST", {
          username: input.get("username"), passphrase: input.get("passphrase"),
        });
        setIdentity(result);
        await reload();
      } catch (failure) {
        setError((failure as Error).message);
      } finally {
        form.reset();
        setSigningIn(false);
      }
    }

    return <main className="main-content">
      <Heading title="Live intelligence" description="Local access to the governed synthetic workspace." />
      {checking ? <p role="status">Checking the local API…</p> : identity ? <Empty title="Workspace unavailable"
        description={error} action={<button className="button mt-2" onClick={() => void check()}>Retry connection</button>} />
        : <Panel title="Sign in" className="max-w-md">
          <form className="stack" onSubmit={signIn}>
            <label><span className="label">Local account</span><select className="field" name="username"><option>analyst</option><option>reviewer</option></select></label>
            <label><span className="label">Passphrase</span><input className="field" type="password" name="passphrase"
              autoComplete="current-password" required maxLength={256} /></label>
            {error && <p className="notice" role="alert">{error}</p>}
            <button className="button primary" type="submit" disabled={signingIn}>{signingIn ? "Signing in…" : "Sign in"}</button>
          </form>
        </Panel>}
    </main>;
  }
}
