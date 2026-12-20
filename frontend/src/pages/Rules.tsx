import { useEffect, useState } from "react";
import { Check, ExternalLink, Loader2, Sparkles, X } from "lucide-react";
import { api } from "../lib/api";
import { useRole, when } from "../lib/ui";
import { PageHeader } from "./Desk";

const SAMPLE_TEXT = `Regulation 2.2.3. For residential plots of 10 marla and above but less than 1 kanal, the maximum ground coverage shall be 65% of the plot area.
For plots of 10 marla, the rear space shall be 7 feet.
The height of a building on a 10 marla plot shall not exceed 48 feet (G+3).`;

const fmt = (r: any, v: number | undefined) => {
  if (v == null) return "—";
  if (r.metric === "far") return `1:${v}`;
  if (r.unit === "ratio") return `${Math.round(v * 1000) / 10}%`;
  if (r.unit === "ft") return `${v} ft`;
  if (r.unit === "sqft") return `${v} sq ft`;
  return String(v);
};

export default function Rules() {
  const { role, name, setName } = useRole();
  const [packs, setPacks] = useState<any[]>([]);
  const [drafts, setDrafts] = useState<any[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [engine, setEngine] = useState("");
  const [err, setErr] = useState("");
  const [edit, setEdit] = useState<Record<string, { bands: string[]; value: string }>>({});

  const load = () => { api.rulepacks().then(setPacks); api.drafts().then(setDrafts); };
  useEffect(load, []);
  const pack = packs[0];

  const extract = async () => {
    setBusy(true); setErr("");
    try { const r = await api.extract(text); setEngine(r.engine); load(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const act = async (d: any, ok: boolean) => {
    setErr("");
    const e = edit[d.id];
    try {
      if (ok) await api.approveDraft(d.id, { planner: name, band_ids: e?.bands ?? d.band_ids, value: e?.value ? parseFloat(e.value) : d.value });
      else await api.rejectDraft(d.id, { planner: name });
      load();
    } catch (x) { setErr((x as Error).message); }
  };

  return (
    <div>
      <PageHeader title="Rule packs" lead="The machine-checkable rules the engine runs. Each rule names its clause; changes are drafted by the Rule Extraction Agent and published only after a town planner verifies them." />
      {pack && (
        <div className="px-6 py-6 lg:px-10">
          <div className="flex flex-wrap items-baseline justify-between gap-3">
            <div>
              <h2 className="text-lg font-bold">{pack.title}</h2>
              <p className="text-sm text-ink-soft">{pack.regulation} · version {pack.version} · effective {pack.effective_date} · {pack.marla_sqft} sq ft per marla</p>
            </div>
            <p className="text-xs text-ink-faint">{pack.versions.length} version{pack.versions.length > 1 ? "s" : ""}, latest published {when(pack.versions[0].created_at)}</p>
          </div>
          <p className="mt-3 max-w-3xl border-l-2 border-ochre bg-ochre-soft/40 px-3 py-2 text-xs">Values without a check mark are demo placeholders for the hackathon. Replace them with figures from the gazetted LDA Building and Zoning Regulations 2019 (as amended) using the extraction flow below.</p>
          <div className="panel mt-4 overflow-x-auto">
            <table className="w-full min-w-[900px] text-sm">
              <thead><tr className="border-b border-rule text-left text-xs text-ink-faint">
                <th className="px-4 py-2.5 font-medium">Rule</th><th className="px-4 py-2.5 font-medium">Clause</th>
                {pack.bands.map((b: any) => <th key={b.id} className="px-4 py-2.5 font-medium">{b.label}</th>)}
              </tr></thead>
              <tbody>
                {pack.rules.map((r: any) => (
                  <tr key={r.id} className="border-b border-rule align-top last:border-0">
                    <td className="px-4 py-2.5"><div className="font-semibold">{r.title}</div><div className="text-[11px] text-ink-faint">{r.id} · {r.op === "<=" ? "at most" : "at least"}{r.applies_to ? ` · ${r.applies_to.join(", ")}` : ""}</div></td>
                    <td className="px-4 py-2.5 text-xs text-ink-soft">{r.clause}{r.source_url && <a href={r.source_url} target="_blank" rel="noreferrer" className="ml-1 inline-flex text-cyan" aria-label="Source"><ExternalLink size={11} /></a>}</td>
                    {pack.bands.map((b: any) => {
                      const v = r.limits[b.id];
                      const ver = r.verified || (r.verified_bands ?? []).includes(b.id);
                      return <td key={b.id} className="whitespace-nowrap px-4 py-2.5">{v == null ? <span className="text-ink-faint">n/a</span> : <span className={ver ? "font-semibold" : "text-ink-soft"}>{fmt(r, v)}{ver && <Check size={12} className="ml-1 inline text-stamp" aria-label="verified" />}</span>}</td>;
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="mt-10 grid gap-8 lg:grid-cols-2">
            <section>
              <h2 className="text-lg font-bold">Draft rules from regulation text</h2>
              <p className="mt-1 text-sm text-ink-soft">Paste a clause from the gazette. The Rule Extraction Agent drafts machine rules; nothing reaches the engine until a planner verifies it.</p>
              <textarea className="field mt-3 min-h-[150px]" value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste regulation text" />
              <div className="mt-3 flex flex-wrap gap-2">
                <button className="btn-ink" onClick={extract} disabled={busy || text.trim().length < 20}>{busy ? <Loader2 size={15} className="animate-spin" /> : <Sparkles size={15} />}Draft rules</button>
                <button className="btn-line" onClick={() => setText(SAMPLE_TEXT)}>Use sample clause</button>
              </div>
              {engine && <p className="mt-2 text-[11px] text-ink-faint">Drafted with {engine}</p>}
            </section>
            <section>
              <h2 className="text-lg font-bold">Drafts awaiting verification</h2>
              {role !== "planner" && <p className="mt-1 text-xs text-ink-soft">Switch “Viewing as” to Town planner to verify drafts.</p>}
              {role === "planner" && <div className="mt-3"><label className="label" htmlFor="pl">Planner name</label><input id="pl" className="field max-w-xs" value={name} onChange={(e) => setName(e.target.value)} /></div>}
              {err && <p className="mt-3 border-l-2 border-red bg-red-soft/60 px-3 py-2 text-xs text-red">{err}</p>}
              <ul className="mt-3 space-y-3">
                {drafts.length === 0 && <li className="text-sm text-ink-faint">No drafts yet.</li>}
                {drafts.map((d) => {
                  const e = edit[d.id] ?? { bands: d.band_ids ?? [], value: String(d.value) };
                  const set = (patch: Partial<typeof e>) => setEdit((s) => ({ ...s, [d.id]: { ...e, ...patch } }));
                  return (
                    <li key={d.id} className="panel p-3 text-sm">
                      <div className="flex items-baseline justify-between gap-2">
                        <span className="font-semibold">{d.metric.replaceAll("_", " ")} {d.op} {d.value}</span>
                        <span className={`text-xs font-semibold ${d.status === "approved" ? "text-stamp" : d.status === "rejected" ? "text-red" : "text-ochre"}`}>{d.status === "pending" ? "Awaiting planner" : d.status === "approved" ? `Published in v${d.pack_version}` : "Rejected"}</span>
                      </div>
                      <p className="mt-1 text-xs italic text-ink-soft">“{d.source_text}”</p>
                      {d.status === "pending" && role === "planner" && pack && (
                        <div className="mt-3 flex flex-wrap items-end gap-3">
                          <div><span className="label">Applies to</span>
                            <div className="flex flex-wrap gap-2">{pack.bands.map((b: any) => (
                              <label key={b.id} className="flex items-center gap-1 text-xs"><input type="checkbox" className="accent-[#1F4E8C]" checked={e.bands.includes(b.id)} onChange={(x) => set({ bands: x.target.checked ? [...e.bands, b.id] : e.bands.filter((y: string) => y !== b.id) })} />{b.label}</label>
                            ))}</div>
                          </div>
                          <div><label className="label">Value</label><input className="field w-24 py-1.5" value={e.value} onChange={(x) => set({ value: x.target.value })} /></div>
                          <button className="btn-stamp py-1.5" onClick={() => act(d, true)} disabled={name.trim().length < 3}><Check size={14} />Verify and publish</button>
                          <button className="btn-line py-1.5" onClick={() => act(d, false)} disabled={name.trim().length < 3}><X size={14} />Reject</button>
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            </section>
          </div>
        </div>
      )}
    </div>
  );
}
