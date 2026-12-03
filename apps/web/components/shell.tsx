"use client";

import {
  ArrowDown, ArrowUp, ChevronRight, ChevronsLeft, ChevronsRight, Command, Database,
  FileText, Menu, Moon, Play, Search, Sun, UsersRound,
} from "lucide-react";
import { WorkspaceLink as Link } from "@/components/workspace-link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { itemLink, sections, workflowNames } from "@/lib/catalog";
import { staticHref, staticNavigation } from "@/lib/navigation";
import { useWorkspace } from "@/components/workspace";
import { Dialog, Empty } from "./ui";

function Brand() {
  return <Link className="brand" href="/" aria-label="BankIntel AI home">
    <span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>
    <span className="brand-name">BankIntel<span> AI</span></span>
  </Link>;
}

function Navigation({ path, close }: { path: string; close?: () => void }) {
  return <nav aria-label="Workspace">
    {["Workspace", "Intelligence", "Operations"].map((group) => <div className="nav-group" key={group}>
      <div className="nav-label">{group}</div>
      {sections.filter((section) => section.group === group).map(({ href, label, icon: Icon }) =>
        <Link key={href} href={href} className="nav-link" title={label} aria-label={label}
          aria-current={path === href ? "page" : undefined} onClick={close}>
          <Icon size={18} strokeWidth={1.8} /><span>{label}</span>
        </Link>)}
    </div>)}
  </nav>;
}

function CommandPalette({ open, close }: { open: boolean; close: () => void }) {
  const { data: demo } = useWorkspace();
  const [query, setQuery] = useState("");
  const [cursor, setCursor] = useState(0);
  const search = useRef<HTMLInputElement>(null);
  const router = useRouter();
  useEffect(() => { if (open) search.current?.focus(); }, [open]);

  const navigation = sections.map((item) => ({ ...item, note: item.group }));
  const action = { id: "start", href: "/copilot?start=1", label: "Start analysis", note: "Open the recorded composer", icon: Play };
  const workflows = demo.workflows.map((item) => ({ id: item.id, href: itemLink("/agents", item.id), label: workflowNames[item.kind], note: "Recorded workflow", icon: Database }));
  const records = [
    ...demo.customers.map((item) => ({ id: item.id, href: itemLink("/financial-risk", item.id), label: item.name, note: item.id, icon: UsersRound })),
    ...demo.documents.filter((item) => item.eligibility === "eligible").map((item) => ({ id: item.id, href: itemLink("/documents", item.id), label: item.title, note: "Eligible synthetic document", icon: FileText })),
  ];
  const terms = query.trim().toLowerCase();
  const matches = terms ? [action, ...navigation, ...records, ...workflows]
    .filter((item) => `${item.label} ${item.note}`.toLowerCase().includes(terms)) : [action, ...navigation, ...workflows];

  function dismiss() { setQuery(""); setCursor(0); close(); }
  function go(href: string) {
    dismiss();
    if (staticNavigation) window.location.assign(staticHref(href));
    else router.push(href);
  }

  return <Dialog open={open} close={dismiss} title="Search workspace">
    <label className="search-box command-input"><Search size={19} />
      <input ref={search} aria-label="Search workspace records" placeholder="Find a page, customer, document or workflow…" value={query}
        onChange={(event) => { setQuery(event.target.value); setCursor(0); }}
        onKeyDown={(event) => {
          if (!matches.length) return;
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            const next = (cursor + (event.key === "ArrowDown" ? 1 : -1) + matches.length) % matches.length;
            setCursor(next);
            document.getElementById(`command-${next}`)?.scrollIntoView({ block: "nearest" });
          }
          if (event.key === "Enter") { event.preventDefault(); go(matches[cursor].href); }
        }} />
    </label>
    <div className="command-results" aria-label="Search results">
      {matches.map(({ id, href, label, note, icon: Icon }, index) => <button key={id} id={`command-${index}`}
        type="button" className={`command-option ${cursor === index ? "selected" : ""}`} onClick={() => go(href)}>
        <Icon size={17} /><span>{label}</span><small>{note}</small>
      </button>)}
      {!matches.length && <Empty title="No matching records" description="Try a customer number, document title or workspace page." />}
    </div>
    <div className="command-footer"><span><ArrowUp size={13} /><ArrowDown size={13} /> Navigate</span><span><kbd>Enter</kbd> Open</span><span><kbd>Esc</kbd> Close</span></div>
  </Dialog>;
}

export function Shell({ children }: { children: ReactNode }) {
  const { live, identity, signOut } = useWorkspace();
  const path = usePathname().replace(/\/$/, "") || "/";
  const current = sections.find((item) => item.href === path) ?? sections[0];
  const [collapsed, setCollapsed] = useState(false);
  const [menu, setMenu] = useState(false);
  const [commands, setCommands] = useState(false);
  const [theme, setTheme] = useState<"light" | "dark">("light");
  useEffect(() => {
    const root = document.documentElement;
    const keyboard = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setCommands((previous) => !previous);
      }
    };
    const frame = requestAnimationFrame(() => setTheme(root.dataset.theme === "dark" ? "dark" : "light"));
    window.addEventListener("keydown", keyboard);
    return () => { cancelAnimationFrame(frame); window.removeEventListener("keydown", keyboard); };
  }, []);
  function toggleTheme() {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    setTheme(next);
    try { localStorage.setItem("bankintel-theme", next); } catch {}
  }
  return <div className="app-shell" data-collapsed={collapsed}>
    <a className="skip-link" href="#content">Skip to main content</a>
    <aside className="sidebar">
      <div className="sidebar-top"><Brand />
        <button className="icon-button collapse" aria-label={collapsed ? "Expand navigation" : "Collapse navigation"} onClick={() => setCollapsed(!collapsed)}>
          {collapsed ? <ChevronsRight size={17} /> : <ChevronsLeft size={17} />}
        </button>
      </div>
      <Navigation path={path} />
      <div className="sidebar-footer">
        <div className="sidebar-status"><span className="status-led" /><div><strong>{live ? "Live workspace" : "Recorded workspace"}</strong><small>{identity?.username ?? "Synthetic fixture data"}</small></div></div>
      </div>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <button className="icon-button mobile-only" aria-label="Open navigation" onClick={() => setMenu(true)}><Menu size={21} /></button>
        <nav className="crumbs" aria-label="Breadcrumb"><span>{current.group}</span><ChevronRight size={13} /><strong>{current.label}</strong></nav>
        <div className="top-actions">
          <div className="search-control">
            <button className="top-search" onClick={() => setCommands(true)} aria-label="Search workspace">
              <Search size={16} /><span>Search workspace</span>
            </button>
            <kbd aria-hidden="true"><Command size={11} /> K</kbd>
          </div>
          <span className="top-mode"><span className="status-led" /><span className="desktop-only">{live ? "Live ? Synthetic" : "Recorded demo"}</span><span className="mobile-only">{live ? "Live" : "Demo"}</span></span>
          {live && <button className="button" onClick={() => void signOut()}>Sign out</button>}
          <button className="icon-button theme-toggle" aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"} onClick={toggleTheme}>
            {theme === "dark" ? <Sun size={19} /> : <Moon size={18} />}
          </button>
        </div>
      </header>
      <main id="content">{children}</main>
    </div>
    <CommandPalette open={commands} close={() => setCommands(false)} />
    <Dialog open={menu} title="Workspace navigation" close={() => setMenu(false)} drawer>
      <div className="mobile-nav"><Navigation path={path} close={() => setMenu(false)} /></div>
    </Dialog>
  </div>;
}
