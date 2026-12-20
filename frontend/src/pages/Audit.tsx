import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Link2, Loader2, ShieldCheck, ShieldX } from "lucide-react";
import { api } from "../lib/api";
import { when } from "../lib/ui";
import { PageHeader } from "./Desk";

const ACTOR_TONE: Record<string, string> = {
  officer: "bg-kashi text-film",
  planner: "bg-cyan text-white",
  engine: "border border-ink text-ink",
  agent: "bg-cyan-soft text-cyan",
  applicant: "bg-film text-ink-soft",
  system: "bg-film text-ink-faint",
};

export default function Audit() {
  const [rows, setRows] = useState<any[]>([]);
  const [check, setCheck] = useState<{ valid: boolean; checked: number; head?: string; broken_at_seq?: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState("all");

  useEffect(() => { api.audit().then(setRows).catch(() => setRows([])); }, []);
  const verify = async () => { setBusy(true); try { setCheck(await api.verify()); } finally { setBusy(false); } };
  const shown = filter === "all" ? rows : rows.filter((r) => r.actor_type === filter);

  return (
    <div>
      <PageHeader
        title="Audit trail"
        lead="Every agent step, engine run, rule change and officer decision, in order. Each entry's hash includes the previous one, so any edit to history breaks the chain."
        action={<button className="btn-ink" onClick={verify} disabled={busy}>{busy ? <Loader2 size={16} className="animate-spin" /> : <Link2 size={16} />}Verify the chain</button>}
      />
      <div className="px-6 py-6 lg:px-10">
        {check && (
          <div className={`mb-5 flex items-start gap-3 border-l-2 p-3 text-sm ${check.valid ? "border-stamp bg-stamp-soft/50" : "border-red bg-red-soft/50"}`}>
            {check.valid ? <ShieldCheck className="text-stamp" size={18} /> : <ShieldX className="text-red" size={18} />}
            <div>
              <p className="font-semibold">{check.valid ? `Chain intact: ${check.checked} entries verified` : `Chain broken at entry ${check.broken_at_seq}`}</p>
              {check.head && <p className="mt-0.5 break-all text-xs text-ink-soft">Head hash {check.head}</p>}
            </div>
          </div>
        )}
        <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
          {["all", "officer", "planner", "engine", "agent", "applicant"].map((f) => (
            <button key={f} onClick={() => setFilter(f)} className={`rounded-[2px] px-2 py-1 font-semibold capitalize ${filter === f ? "bg-kashi text-film" : "text-ink-soft hover:bg-film"}`}>{f === "all" ? "Everything" : `${f}s`}</button>
          ))}
        </div>
        <div className="panel overflow-x-auto">
          <table className="w-full min-w-[860px] text-sm">
            <thead><tr className="border-b border-rule text-left text-xs text-ink-faint">
              <th className="px-4 py-2.5 font-medium">#</th><th className="px-4 py-2.5 font-medium">Time</th><th className="px-4 py-2.5 font-medium">Actor</th>
              <th className="px-4 py-2.5 font-medium">Action</th><th className="px-4 py-2.5 font-medium">Application</th><th className="px-4 py-2.5 font-medium">Hash · previous</th>
            </tr></thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.seq} className="border-b border-rule align-top last:border-0">
                  <td className="px-4 py-2.5 text-ink-faint">{r.seq}</td>
                  <td className="whitespace-nowrap px-4 py-2.5 text-ink-soft">{when(r.ts)}</td>
                  <td className="px-4 py-2.5"><span className={`mr-2 rounded-[2px] px-1.5 py-0.5 text-[11px] ${ACTOR_TONE[r.actor_type] ?? "bg-raised"}`}>{r.actor_type}</span>{r.actor}</td>
                  <td className="px-4 py-2.5">
                    <div className="font-medium">{r.action.replaceAll("_", " ").toLowerCase().replace(/^./, (c: string) => c.toUpperCase())}</div>
                    {r.payload?.remarks && <div className="text-xs text-ink-soft">“{r.payload.remarks}”</div>}
                    {r.payload?.detail && <div className="max-w-md text-xs text-ink-soft">{r.payload.detail}</div>}
                    {r.payload?.verdict && <div className="text-xs text-ink-soft">Verdict {r.payload.verdict.replaceAll("_", " ").toLowerCase()}</div>}
                  </td>
                  <td className="px-4 py-2.5">{r.submission_id ? <Link className="text-cyan hover:underline" to={`/submissions/${r.submission_id}`}>{r.submission_id}</Link> : <span className="text-ink-faint">—</span>}</td>
                  <td className="px-4 py-2.5 text-[11px] text-ink-faint" title={`${r.hash}\nprev ${r.prev_hash}`}>{r.hash.slice(0, 12)}<br />{r.prev_hash.slice(0, 12)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
