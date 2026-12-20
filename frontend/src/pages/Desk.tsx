import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Bot, Building2, Calculator, FilePlus2, Loader2, ShieldCheck, Sparkles, UserRound } from "lucide-react";
import { api, type Submission } from "../lib/api";
import { STATUS_LABEL, VerdictBadge, when } from "../lib/ui";
import Globe from "../components/Globe";

export function PageHeader({ title, lead, action }: { title: string; lead?: string; action?: React.ReactNode }) {
  return (
    <div className="girih flex flex-wrap items-end justify-between gap-4 border-b border-rule px-6 pb-6 pt-8 lg:px-10">
      <div className="max-w-2xl">
        <h1 className="text-[26px] leading-tight">{title}</h1>
        {lead && <p className="mt-2 text-sm text-ink-soft">{lead}</p>}
      </div>
      {action}
    </div>
  );
}

const ACTOR_ICON: Record<string, typeof Bot> = { agent: Bot, engine: Calculator, officer: ShieldCheck, planner: Building2, applicant: UserRound, system: Sparkles };
const ACTOR_TONE: Record<string, string> = {
  agent: "text-cyan", engine: "text-kashi", officer: "text-ink", planner: "text-cyan", applicant: "text-ink-soft", system: "text-ink-faint",
};
const pretty = (a: string) => a.replaceAll("_", " ").toLowerCase().replace(/^agent /, "").replace(/^./, (c) => c.toUpperCase());

export default function Desk() {
  const [subs, setSubs] = useState<Submission[] | null>(null);
  const [act, setAct] = useState<Awaited<ReturnType<typeof api.activity>> | null>(null);
  const [chain, setChain] = useState<{ valid: boolean; checked: number } | null>(null);
  const [seeding, setSeeding] = useState(false);
  const seen = useRef<Set<number>>(new Set());
  const first = useRef(true);
  const nav = useNavigate();

  const load = () => {
    api.submissions().then(setSubs).catch(() => setSubs([]));
    api.activity().then(setAct).catch(() => null);
    api.verify().then(setChain).catch(() => null);
  };
  useEffect(() => { load(); const t = setInterval(load, 3500); return () => clearInterval(t); }, []);
  useEffect(() => { if (act) { if (!first.current) return; act.events.forEach((e) => seen.current.add(e.seq)); first.current = false; } }, [act]);

  const seed = async () => { setSeeding(true); try { await api.seed(); load(); } finally { setSeeding(false); } };
  const count = (fn: (s: Submission) => boolean) => subs?.filter(fn).length ?? 0;
  const total = subs?.length ?? 0;
  const pct = (n: number) => (total ? (n / total) * 100 : 0);
  const nC = count((s) => s.verdict === "COMPLIANT"), nN = count((s) => s.verdict === "NON_COMPLIANT"), nR = count((s) => s.verdict === "NEEDS_OFFICER_REVIEW");

  return (
    <div>
      {/* hero: the activity globe */}
      <section className="girih relative overflow-hidden border-b border-rule">
        <div className="pointer-events-none absolute -right-40 -top-40 h-[640px] w-[640px] rounded-full" style={{ background: "radial-gradient(closest-side, rgba(47,208,138,.16), transparent)" }} />
        <div className="relative grid items-center gap-6 px-6 py-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,440px)] lg:px-10 lg:py-6">
          <div className="max-w-xl">
            <p className="text-sm font-semibold text-kashi">Building-plan pre-scrutiny for Pakistan</p>
            <h1 className="mt-3 text-[32px] leading-[1.1] sm:text-[40px]">Check a house plan against the bye‑laws in seconds.</h1>
            <p className="mt-4 text-base text-ink-soft">
              Seven AI agents read the drawing, measure it, verify the site on satellite imagery and explain every finding in English and Urdu.
              A deterministic engine gives the result. An authority officer signs off.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link to="/new" className="btn-ink px-5 py-2.5"><FilePlus2 size={17} />Check a plan</Link>
              <button className="btn-line px-5 py-2.5" onClick={seed} disabled={seeding}>
                {seeding ? <Loader2 size={17} className="animate-spin" /> : <Sparkles size={17} />}{total ? "Add demo applications" : "Load demo activity"}
              </button>
            </div>
            <dl className="mt-8 grid grid-cols-2 gap-x-8 gap-y-5 sm:grid-cols-4">
              <div><dt className="text-xs text-ink-faint">Applications</dt><dd className="display mt-1 whitespace-nowrap text-[28px] font-bold">{total}</dd></div>
              <div><dt className="text-xs text-ink-faint">Time to result</dt><dd className="display mt-1 whitespace-nowrap text-[28px] font-bold">{act?.avg_ms != null ? (act.avg_ms < 1000 ? `${act.avg_ms} ms` : `${(act.avg_ms / 1000).toFixed(1)} s`) : "—"}</dd></div>
              <div><dt className="text-xs text-ink-faint">Awaiting officer</dt><dd className="display mt-1 whitespace-nowrap text-[28px] font-bold">{count((s) => s.status === "awaiting_officer")}</dd></div>
              <div><dt className="text-xs text-ink-faint">Audit chain</dt><dd className={`mt-2 text-sm font-semibold ${chain?.valid === false ? "text-red" : "text-kashi"}`}>{chain ? (chain.valid ? `Intact · ${chain.checked} entries` : "Broken") : "—"}</dd></div>
            </dl>
            {total > 0 && (
              <div className="mt-6">
                <div className="flex h-2 overflow-hidden rounded-full bg-raised" aria-label="Results breakdown">
                  <div className="bg-kashi" style={{ width: `${pct(nC)}%` }} />
                  <div className="bg-red" style={{ width: `${pct(nN)}%` }} />
                  <div className="bg-ochre" style={{ width: `${pct(nR)}%` }} />
                </div>
                <div className="mt-2 flex flex-wrap gap-x-5 text-xs text-ink-soft">
                  <span><span className="font-semibold text-kashi">{nC}</span> compliant</span>
                  <span><span className="font-semibold text-red">{nN}</span> non-compliant</span>
                  <span><span className="font-semibold text-ochre">{nR}</span> officer review</span>
                </div>
              </div>
            )}
          </div>
          <div className="relative">
            <Globe points={act?.points ?? []} onOpen={(id) => nav(`/submissions/${id}`)} />
            <p className="mt-1 text-center text-xs text-ink-faint">
              {act?.points.length ? `${act.points.length} sites checked · click a pulse to open it · drag, scroll or use the buttons to explore` : "Each checked site will pulse here. Drag to turn, scroll to zoom, click to explore."}
            </p>
          </div>
        </div>
      </section>

      <div className="grid gap-6 px-6 py-6 lg:px-10 xl:grid-cols-[minmax(0,1fr)_360px]">
        <section className="min-w-0">
          <div className="mb-3 flex items-baseline justify-between">
            <h2 className="text-lg font-bold">Applications</h2>
            <Link to="/queue" className="text-xs font-semibold text-kashi hover:underline">Open officer queue</Link>
          </div>
          {subs && subs.length === 0 && (
            <div className="panel p-6 text-sm text-ink-soft">
              No applications yet. <Link to="/new" className="font-semibold text-kashi hover:underline">Check a plan</Link>, or load demo activity to fill the globe and queue.
            </div>
          )}
          {subs && subs.length > 0 && (
            <div className="panel overflow-x-auto">
              <table className="w-full min-w-[720px] text-sm">
                <thead>
                  <tr className="border-b border-rule text-left text-xs text-ink-faint">
                    <th className="px-4 py-2.5 font-medium">Application</th><th className="px-4 py-2.5 font-medium">Plot</th>
                    <th className="px-4 py-2.5 font-medium">Pre-scrutiny</th><th className="px-4 py-2.5 font-medium">Status</th><th className="px-4 py-2.5 font-medium">Updated</th>
                  </tr>
                </thead>
                <tbody>
                  {subs.slice(0, 14).map((s) => (
                    <tr key={s.id} onClick={() => nav(`/submissions/${s.id}`)} className="cursor-pointer border-b border-rule last:border-0 hover:bg-raised/60">
                      <td className="px-4 py-3">
                        <Link to={`/submissions/${s.id}`} className="font-semibold hover:text-kashi" onClick={(e) => e.stopPropagation()}>{s.id}</Link>
                        <div className="text-xs text-ink-faint">{s.applicant}{s.revision > 1 ? ` · revision ${s.revision}` : ""}</div>
                      </td>
                      <td className="px-4 py-3">{s.authority} · {s.declared_marla ?? "—"} marla<div className="text-xs text-ink-faint">{[s.scheme, s.plot_no].filter(Boolean).join(", ") || "—"}</div></td>
                      <td className="px-4 py-3"><VerdictBadge v={s.verdict} /></td>
                      <td className="px-4 py-3 text-ink-soft">{STATUS_LABEL[s.status]}</td>
                      <td className="px-4 py-3 text-ink-faint">{when(s.updated_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section>
          <div className="mb-3 flex items-baseline justify-between">
            <h2 className="text-lg font-bold">Live activity</h2>
            <span className="flex items-center gap-1.5 text-xs text-kashi"><span className="h-1.5 w-1.5 rounded-full bg-kashi pulse-dot" />live</span>
          </div>
          <ol className="panel divide-y divide-rule">
            {(act?.events ?? []).slice(0, 14).map((e) => {
              const Icon = ACTOR_ICON[e.actor_type] ?? Bot;
              const fresh = !seen.current.has(e.seq);
              if (fresh) seen.current.add(e.seq);
              return (
                <li key={e.seq} className={`flex gap-3 px-4 py-2.5 ${fresh ? "feed-in" : ""}`}>
                  <Icon size={15} className={`mt-0.5 shrink-0 ${ACTOR_TONE[e.actor_type] ?? ""}`} />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-baseline justify-between gap-2">
                      <span className="truncate text-sm font-medium">{pretty(e.action)}</span>
                      <span className="shrink-0 text-[11px] text-ink-faint">{new Date(e.ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>
                    </div>
                    <div className="truncate text-xs text-ink-faint">
                      {e.actor}{e.submission_id ? <> · <Link to={`/submissions/${e.submission_id}`} className="text-cyan hover:underline">{e.submission_id}</Link></> : null}
                    </div>
                  </div>
                </li>
              );
            })}
            {!act?.events.length && <li className="px-4 py-4 text-sm text-ink-faint">Agent steps, engine runs and officer decisions appear here as they happen.</li>}
          </ol>
        </section>
      </div>
    </div>
  );
}
