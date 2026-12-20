import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { api } from "../lib/api";
import { useRole, when } from "../lib/ui";
import { PageHeader } from "./Desk";

const STATUS: Record<string, { label: string; cls: string }> = {
  open: { label: "Open", cls: "bg-ochre-soft text-ochre border-ochre/30" },
  in_progress: { label: "In progress", cls: "bg-cyan-soft text-cyan border-cyan/30" },
  resolved: { label: "Resolved", cls: "bg-kashi-soft text-kashi border-kashi/30" },
};
const CATEGORY: Record<string, string> = { application: "Application or result", technical: "Technical", officer: "Officer or delay", fees: "Fees", other: "Other" };

export default function HelpDesk() {
  const { role, name, setName } = useRole();
  const [tickets, setTickets] = useState<any[]>([]);
  const [sel, setSel] = useState<any | null>(null);
  const [filter, setFilter] = useState("open");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");

  const load = () => api.tickets().then((t) => { setTickets(t); setSel((s: any) => (s ? t.find((x: any) => x.id === s.id) ?? null : t[0] ?? null)); });
  useEffect(() => { load(); const i = setInterval(load, 5000); return () => clearInterval(i); }, []);

  const shown = filter === "all" ? tickets : tickets.filter((t) => t.status === filter);
  const count = (s: string) => tickets.filter((t) => t.status === s).length;
  const update = async (status: string) => {
    setErr(""); setBusy(status);
    try { const t = await api.updateTicket(sel.id, { status, officer: name, note }); setSel(t); setNote(""); load(); } catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };

  return (
    <div>
      <PageHeader title="Help desk" lead="Complaints registered by visitors through Live help, by chat, voice or the form. Every update is written to the audit trail." />
      <div className="grid gap-6 px-6 py-6 lg:grid-cols-[minmax(0,1fr)_420px] lg:px-10">
        <section className="min-w-0">
          <div className="mb-3 flex flex-wrap gap-2 text-xs">
            {[["open", `Open (${count("open")})`], ["in_progress", `In progress (${count("in_progress")})`], ["resolved", `Resolved (${count("resolved")})`], ["all", `All (${tickets.length})`]].map(([k, l]) => (
              <button key={k} onClick={() => setFilter(k)} className={`rounded-[3px] px-2.5 py-1 font-semibold ${filter === k ? "bg-kashi text-film" : "text-ink-soft hover:bg-raised"}`}>{l}</button>
            ))}
          </div>
          <div className="panel divide-y divide-rule">
            {shown.length === 0 && <p className="p-5 text-sm text-ink-faint">No complaints here. Visitors can file one from the Live help button at the bottom right.</p>}
            {shown.map((t) => (
              <button key={t.id} onClick={() => setSel(t)} className={`block w-full px-4 py-3 text-left hover:bg-raised/60 ${sel?.id === t.id ? "bg-raised/70" : ""}`}>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-semibold">{t.id} · {t.name}</span>
                  <span className={`rounded-[2px] border px-1.5 py-0.5 text-[11px] font-semibold ${STATUS[t.status].cls}`}>{STATUS[t.status].label}</span>
                </div>
                <p className={`mt-1 line-clamp-2 text-xs text-ink-soft ${/[\u0600-\u06FF]/.test(t.description) ? "urdu" : ""}`}>{t.description}</p>
                <p className="mt-1 text-[11px] text-ink-faint">{CATEGORY[t.category]} · via {t.channel === "assistant" ? "AI assistant" : "form"} · {when(t.created_at)}</p>
              </button>
            ))}
          </div>
        </section>
        <aside>
          {sel && (
            <div className="panel p-5">
              <div className="flex items-center justify-between"><h2 className="text-lg font-bold">{sel.id}</h2><span className={`rounded-[2px] border px-1.5 py-0.5 text-xs font-semibold ${STATUS[sel.status].cls}`}>{STATUS[sel.status].label}</span></div>
              <dl className="mt-3 grid grid-cols-[110px_1fr] gap-y-1.5 text-sm">
                <dt className="text-ink-faint">Name</dt><dd>{sel.name}</dd>
                <dt className="text-ink-faint">Contact</dt><dd>{role === "officer" ? sel.contact : "Visible to officers"}</dd>
                <dt className="text-ink-faint">Type</dt><dd>{CATEGORY[sel.category]}</dd>
                <dt className="text-ink-faint">Application</dt><dd>{sel.application_id ? <Link className="text-cyan hover:underline" to={`/submissions/${sel.application_id}`}>{sel.application_id}</Link> : "—"}</dd>
                <dt className="text-ink-faint">Received</dt><dd>{new Date(sel.created_at).toLocaleString()} via {sel.channel === "assistant" ? "AI assistant" : "form"}</dd>
              </dl>
              <p className={`mt-4 whitespace-pre-line border-l-2 border-rule pl-3 text-sm ${/[\u0600-\u06FF]/.test(sel.description) ? "urdu" : ""}`}>{sel.description}</p>
              <h3 className="mt-5 text-sm font-semibold">History</h3>
              <ol className="mt-2 space-y-2 text-xs">
                {sel.history.map((h: any, i: number) => (
                  <li key={i} className="flex gap-2"><span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-kashi" /><span><span className="font-semibold">{STATUS[h.status].label}</span> · {h.by} · {new Date(h.at).toLocaleString()}{h.note ? <><br /><span className="text-ink-soft">{h.note}</span></> : null}</span></li>
                ))}
              </ol>
              {role === "officer" ? (
                <div className="mt-5 border-t border-rule pt-4">
                  <label className="label" htmlFor="hd-name">Officer name</label>
                  <input id="hd-name" className="field" value={name} onChange={(e) => setName(e.target.value)} />
                  <label className="label mt-3" htmlFor="hd-note">Note to the visitor</label>
                  <textarea id="hd-note" className="field min-h-[70px]" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Required when resolving" />
                  {err && <p className="mt-2 text-xs text-red">{err}</p>}
                  <div className="mt-3 flex flex-wrap gap-2">
                    {sel.status !== "in_progress" && sel.status !== "resolved" && <button className="btn-line" disabled={!!busy || name.trim().length < 3} onClick={() => update("in_progress")}>{busy === "in_progress" && <Loader2 size={14} className="animate-spin" />}Start working</button>}
                    {sel.status !== "resolved" && <button className="btn-ink" disabled={!!busy || name.trim().length < 3} onClick={() => update("resolved")}>{busy === "resolved" && <Loader2 size={14} className="animate-spin" />}Mark resolved</button>}
                    {sel.status === "resolved" && <button className="btn-line" disabled={!!busy || name.trim().length < 3} onClick={() => update("open")}>Reopen</button>}
                  </div>
                </div>
              ) : (
                <p className="mt-5 border-t border-rule pt-4 text-xs text-ink-faint">Switch “Viewing as” to Authority officer to work on complaints.</p>
              )}
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
