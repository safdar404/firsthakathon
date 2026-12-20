import { useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import { BookOpenCheck, FilePlus2, Headset, Inbox, LayoutList, Menu, ScrollText, X } from "lucide-react";
import { api } from "./lib/api";
import { RoleProvider, useRole, type Role } from "./lib/ui";
import Desk from "./pages/Desk";
import NewCheck from "./pages/NewCheck";
import SubmissionView from "./pages/SubmissionView";
import Queue from "./pages/Queue";
import Audit from "./pages/Audit";
import Rules from "./pages/Rules";
import HelpDesk from "./pages/HelpDesk";
import HelpWidget from "./components/HelpWidget";

const NAV = [
  { to: "/", label: "Applications", icon: LayoutList, end: true },
  { to: "/new", label: "New check", icon: FilePlus2 },
  { to: "/queue", label: "Officer queue", icon: Inbox },
  { to: "/helpdesk", label: "Help desk", icon: Headset },
  { to: "/audit", label: "Audit trail", icon: ScrollText },
  { to: "/rules", label: "Rule packs", icon: BookOpenCheck },
];

function Mark() {
  return (
    <svg viewBox="0 0 32 32" className="h-7 w-7" aria-hidden>
      <rect width="32" height="32" rx="5" fill="#0E3A26" />
      <path d="M8 24V8h16v16H8z" fill="none" stroke="#8FE3B8" strokeWidth="1.8" />
      <path d="M8 18h10V8" fill="none" stroke="#8FE3B8" strokeWidth="1.8" />
      <circle cx="22" cy="22" r="4.5" fill="#C8312B" />
    </svg>
  );
}

function Sidebar({ onNav }: { onNav?: () => void }) {
  const { role, setRole } = useRole();
  const [sys, setSys] = useState<{ llm_provider: string; llm_model: string; engine_version: string; supervisor_mode: string } | null>(null);
  useEffect(() => { api.health().then(setSys).catch(() => setSys(null)); }, []);
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2.5 px-5 py-5">
        <Mark />
        <div>
          <div className="display text-[16px] font-bold leading-none">Naqsha<span className="text-kashi">Check</span></div>
          <div className="mt-1 text-[11px] text-ink-faint">Plan pre-scrutiny for Pakistan</div>
        </div>
      </div>
      <nav className="mt-2 flex flex-col px-3" aria-label="Main">
        {NAV.map(({ to, label, icon: Icon, end }) => (
          <NavLink key={to} to={to} end={end} onClick={onNav}
            className={({ isActive }) => `flex items-center gap-3 rounded-[3px] px-3 py-2 text-sm ${isActive ? "bg-kashi/15 font-semibold text-kashi" : "text-ink-soft hover:bg-raised hover:text-ink"}`}>
            <Icon size={16} />{label}
          </NavLink>
        ))}
      </nav>
      <div className="mt-auto space-y-4 border-t border-rule px-5 py-4">
        <div>
          <label htmlFor="role" className="label">Viewing as</label>
          <select id="role" value={role} onChange={(e) => setRole(e.target.value as Role)} className="field py-1.5">
            <option value="applicant">Applicant or architect</option>
            <option value="officer">Authority officer</option>
            <option value="planner">Town planner (rules)</option>
          </select>
        </div>
        <dl className="space-y-1 text-[11px] text-ink-faint">
          <div className="flex justify-between"><dt>Verdict engine</dt><dd className="text-ink-soft">deterministic v{sys?.engine_version ?? "—"}</dd></div>
          <div className="flex justify-between"><dt>Language model</dt><dd className="text-ink-soft">{sys ? (sys.llm_provider === "none" ? "offline templates" : sys.llm_model) : "—"}</dd></div>
          <div className="flex justify-between"><dt>Supervisor</dt><dd className={sys?.supervisor_mode === "agentic" ? "font-semibold text-kashi" : "text-ink-soft"}>{sys ? (sys.supervisor_mode === "agentic" ? "agentic (tool use)" : "fixed workflow") : "—"}</dd></div>
        </dl>
      </div>
    </div>
  );
}

function Shell() {
  const [open, setOpen] = useState(false);
  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[248px_1fr]">
      <aside className="sticky top-0 hidden h-screen border-r border-rule bg-sheet lg:block"><Sidebar /></aside>
      <header className="flex items-center justify-between border-b border-rule bg-sheet px-4 py-3 lg:hidden">
        <div className="flex items-center gap-2"><Mark /><span className="display font-bold">Naqsha<span className="text-kashi">Check</span></span></div>
        <button onClick={() => setOpen(true)} className="btn-line px-2 py-1.5" aria-label="Open menu"><Menu size={18} /></button>
      </header>
      {open && (
        <div className="fixed inset-0 z-50 bg-ink/40 lg:hidden" onClick={() => setOpen(false)}>
          <aside className="h-full w-72 bg-sheet" onClick={(e) => e.stopPropagation()}>
            <button onClick={() => setOpen(false)} className="absolute right-3 top-3 btn-line px-2 py-1.5" aria-label="Close menu"><X size={18} /></button>
            <Sidebar onNav={() => setOpen(false)} />
          </aside>
        </div>
      )}
      <main className="min-w-0">
        <Routes>
          <Route path="/" element={<Desk />} />
          <Route path="/new" element={<NewCheck />} />
          <Route path="/submissions/:id" element={<SubmissionView />} />
          <Route path="/queue" element={<Queue />} />
          <Route path="/audit" element={<Audit />} />
          <Route path="/rules" element={<Rules />} />
          <Route path="/helpdesk" element={<HelpDesk />} />
        </Routes>
      </main>
      <HelpWidget />
    </div>
  );
}

export default function App() {
  return (
    <RoleProvider>
      <Shell />
    </RoleProvider>
  );
}
