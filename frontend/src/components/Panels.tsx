import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bot, BrainCircuit, Calculator, Check, ClipboardCopy, Download, ExternalLink, FileSearch, FileText, LayoutGrid, Loader2, MapPin, MessageSquareText, Route, Ruler, ScanLine, Send, ShieldCheck, Sparkles, Wand2, X } from "lucide-react";
import { api, type AgentEvent, type Finding, type Submission } from "../lib/api";
import { FINDING, VERDICT, useRole } from "../lib/ui";

/* ---------------------------------------------------------------- agent timeline */
const AGENT_ICON: Record<string, typeof Bot> = {
  "Intake Agent": FileSearch,
  "Drawing Reader Agent": ScanLine,
  "Geometry Agent": Ruler,
  "Compliance Engine": Calculator,
  "Remediation Agent": Wand2,
  "Explainer Agent": Sparkles,
  "Routing Agent": Route,
  "Location Agent": MapPin,
  "Design-Fix Agent": LayoutGrid,
  "Supervisor Agent": BrainCircuit,
};
const KIND: Record<string, string> = {
  deterministic: "Deterministic",
  llm: "LLM",
  planner: "Planner",
  parser: "Parser",
  rules: "Rules",
  geo: "Geo",
};

export function SupervisorMode({ sub }: { sub: Submission }) {
  const sv = sub.data.supervisor;
  if (!sv) return null;
  const agentic = sv.mode === "agentic";
  return (
    <div className={`mb-4 border-l-2 px-3 py-2 text-xs ${agentic ? "border-kashi bg-kashi-soft/40" : "border-rule bg-raised/40"}`}>
      <div className="flex items-center gap-2 font-semibold">
        <BrainCircuit size={14} className={agentic ? "text-kashi" : "text-ink-faint"} />
        {agentic ? `Agentic: Claude (${sv.model}) chose each step` : "Fixed workflow"}
        {agentic && sv.turns ? <span className="font-normal text-ink-faint">· {sv.turns} turns</span> : null}
      </div>
      <p className="mt-0.5 text-ink-soft">
        {agentic
          ? sv.safety_net.length
            ? `Guardrails ran ${sv.safety_net.length} step(s) the agent skipped: ${sv.safety_net.join(", ")}.`
            : "Every mandatory step was called by the agent; guardrails had nothing to add."
          : sv.fallback_reason
            ? `Claude was unreachable, so the fixed workflow ran (${sv.fallback_reason.slice(0, 80)}).`
            : "Add an Anthropic API key to let the Supervisor Agent plan the steps itself."}
      </p>
    </div>
  );
}

export function AgentTimeline({ events, live, reveal }: { events: AgentEvent[]; live: boolean; reveal: boolean }) {
  const [shown, setShown] = useState(reveal ? 0 : events.length);
  useEffect(() => {
    if (!reveal) { setShown(events.length); return; }
    if (shown >= events.length) return;
    const t = setTimeout(() => setShown((s) => s + 1), 380);
    return () => clearTimeout(t);
  }, [shown, events.length, reveal]);
  const list = events.slice(0, shown);
  return (
    <ol className="relative">
      {list.map((e, i) => {
        const Icon = AGENT_ICON[e.agent] ?? Bot;
        const running = e.status === "running";
        const engine = e.agent === "Compliance Engine";
        if (e.title === "Decides the next step") {
          return (
            <li key={i} className="relative flex gap-3 pb-4 last:pb-0">
              {i < list.length - 1 && <span className="absolute left-[15px] top-8 h-[calc(100%-28px)] w-px bg-rule" />}
              <span className="relative z-10 flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-kashi/60 bg-kashi-soft text-kashi"><BrainCircuit size={15} /></span>
              <p className="min-w-0 pt-1.5 text-xs italic leading-relaxed text-kashi">“{e.detail}”</p>
            </li>
          );
        }
        return (
          <li key={i} className="relative flex gap-3 pb-5 last:pb-0">
            {i < list.length - 1 && <span className="absolute left-[15px] top-8 h-[calc(100%-28px)] w-px bg-rule" />}
            <span className={`relative z-10 flex h-8 w-8 shrink-0 items-center justify-center rounded-full border ${engine ? "border-ink bg-kashi text-film" : e.status === "error" ? "border-red bg-red-soft text-red" : "border-rule bg-film text-kashi"}`}>
              {running ? <Loader2 size={15} className="animate-spin" /> : <Icon size={15} />}
            </span>
            <div className="min-w-0 pt-0.5">
              <div className="flex flex-wrap items-baseline gap-x-2">
                <span className="text-sm font-semibold">{e.agent}</span>
                <span className={`rounded-[2px] px-1.5 text-[11px] ${engine ? "bg-kashi text-film" : e.kind === "llm" ? "bg-cyan-soft text-cyan" : "bg-raised text-ink-soft"}`}>{KIND[e.kind] ?? e.kind}</span>
                {e.ms != null && <span className="text-[11px] text-ink-faint">{e.ms} ms</span>}
                {e.status === "skipped" && <span className="text-[11px] text-ochre">skipped</span>}
              </div>
              <p className="text-xs text-ink-soft">{e.title}</p>
              {e.detail && <p className="mt-1 text-xs leading-relaxed text-ink">{e.detail}</p>}
              {e.called_by && e.called_by.startsWith("Supervisor Agent (") && <p className="mt-0.5 text-[11px] text-ink-faint">called by the Supervisor Agent</p>}
            </div>
          </li>
        );
      })}
      {(live || shown < events.length) && (
        <li className="flex items-center gap-2 pl-1 text-xs text-ink-faint"><span className="h-1.5 w-1.5 rounded-full bg-cyan pulse-dot" />Supervisor agent is working</li>
      )}
    </ol>
  );
}

/* ---------------------------------------------------------------- findings */
export function FindingsList({ findings, fixes, numbers, selected, onSelect }: {
  findings: Finding[];
  fixes: Submission["data"]["fixes"];
  numbers: Record<string, number>;
  selected: string | null;
  onSelect: (id: string | null) => void;
}) {
  const [showPass, setShowPass] = useState(false);
  const issues = findings.filter((f) => f.status !== "PASS");
  const passes = findings.filter((f) => f.status === "PASS");
  return (
    <div>
      {issues.length === 0 && <p className="border-l-2 border-stamp bg-stamp-soft/50 px-3 py-2 text-sm text-stamp">Every rule checked passes. The application goes to the officer's fast lane for sign-off.</p>}
      <ul className="divide-y divide-rule">
        {issues.map((f) => {
          const m = FINDING[f.status];
          const fx = fixes?.[f.rule_id];
          const sel = selected === f.rule_id;
          return (
            <li key={f.rule_id}>
              <button onClick={() => onSelect(sel ? null : f.rule_id)} className={`w-full py-3 text-left ${sel ? "bg-raised" : "hover:bg-raised/60"} -mx-1 px-1`} aria-pressed={sel}>
                <div className="flex items-start gap-3">
                  <span className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold text-white ${m.mark}`}>{numbers[f.rule_id] ?? "·"}</span>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-baseline justify-between gap-2">
                      <span className="text-sm font-semibold leading-snug">{f.title}</span>
                      <span className={`shrink-0 text-xs font-semibold ${m.cls}`}>{m.label}</span>
                    </div>
                    <div className="mt-0.5 text-xs text-ink-faint">{f.clause}</div>
                    <div className="mt-2 grid grid-cols-2 gap-px border border-rule bg-rule text-xs">
                      <div className="bg-sheet px-2 py-1.5"><div className="text-ink-faint">Measured</div><div className={`font-semibold ${m.cls}`}>{f.measured_display}</div></div>
                      <div className="bg-sheet px-2 py-1.5"><div className="text-ink-faint">Allowed</div><div className="font-semibold">{f.allowed_display}</div></div>
                    </div>
                    {fx && (
                      <p className={`mt-2 border-l-2 pl-2 text-xs leading-relaxed ${fx.type === "geometric" ? "border-stamp text-ink" : fx.type === "review" ? "border-ochre text-ink" : "border-cyan text-ink"}`}>
                        <span className="font-semibold">{fx.type === "review" ? "Officer check: " : "Fix: "}</span>{fx.text}
                      </p>
                    )}
                    {!f.verified && <p className="mt-1.5 text-[11px] text-ochre">Demo limit, to be verified against the gazetted regulation.</p>}
                  </div>
                </div>
              </button>
            </li>
          );
        })}
      </ul>
      {passes.length > 0 && (
        <div className="mt-3 border-t border-rule pt-3">
          <button className="text-xs font-semibold text-cyan hover:underline" onClick={() => setShowPass((s) => !s)}>
            {showPass ? "Hide" : "Show"} {passes.length} passing checks
          </button>
          {showPass && (
            <ul className="mt-2 space-y-1">
              {passes.map((f) => (
                <li key={f.rule_id} className="flex items-baseline justify-between gap-3 text-xs">
                  <span className="flex items-center gap-1.5"><Check size={12} className="text-stamp" />{f.title}</span>
                  <span className="shrink-0 text-ink-soft">{f.measured_display} <span className="text-ink-faint">({f.allowed_display})</span></span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- explanation */
export function ExplainPanel({ sub }: { sub: Submission }) {
  const ex = sub.data.explanation;
  const [lang, setLang] = useState<"en" | "ur">("en");
  if (!ex) return <p className="text-sm text-ink-faint">The Explainer Agent writes this after the check finishes.</p>;
  const block = ex[lang];
  return (
    <div>
      <div className="mb-3 flex items-center gap-1" role="group" aria-label="Language">
        <button onClick={() => setLang("en")} className={`rounded-[2px] px-2 py-1 text-xs font-semibold ${lang === "en" ? "bg-kashi text-film" : "text-ink-soft hover:bg-film"}`}>English</button>
        <button onClick={() => setLang("ur")} className={`rounded-[2px] px-2 py-1 text-xs font-semibold ${lang === "ur" ? "bg-kashi text-film" : "text-ink-soft hover:bg-film"}`}>اردو</button>
        <span className="ml-auto text-[11px] text-ink-faint">Written by {ex.engine === "template" ? "offline templates" : ex.engine}; verdict unchanged</span>
      </div>
      <div className={lang === "ur" ? "urdu text-[15px]" : ""}>
        <p className={`text-sm font-medium ${lang === "ur" ? "text-[16px]" : ""}`}>{block.summary}</p>
        {block.points.length > 0 && (
          <ul className={`mt-3 space-y-2 text-sm ${lang === "ur" ? "list-none" : "list-disc pl-4"}`}>
            {block.points.map((p, i) => <li key={i}>{p}</li>)}
          </ul>
        )}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- rules assistant */
export function AskPanel({ sub }: { sub: Submission }) {
  const [q, setQ] = useState("");
  const [lang, setLang] = useState<"en" | "ur">("en");
  const [log, setLog] = useState<{ q: string; a: string; cites: { rule_id: string; clause: string }[]; lang: string; engine: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const ask = async (text: string) => {
    if (!text.trim()) return;
    setBusy(true);
    try {
      const r = await api.chat(sub.id, text, lang);
      setLog((l) => [...l, { q: text, a: r.answer, cites: r.citations, lang, engine: r.engine }]);
      setQ("");
    } catch (e) {
      setLog((l) => [...l, { q: text, a: `The assistant could not answer: ${(e as Error).message}`, cites: [], lang: "en", engine: "error" }]);
    } finally {
      setBusy(false);
    }
  };
  const suggestions = lang === "en" ? ["How much rear space is required?", "What is the coverage limit for my plot?", "Why does my bedroom fail?"] : ["پیچھے کتنی جگہ چھوڑنی ہے؟", "کوریج کی حد کیا ہے؟"];
  return (
    <div className="flex flex-col gap-3">
      <p className="text-xs text-ink-soft">Answers come only from the loaded rule pack and this plan's measurements, with the clause cited.</p>
      <div className="space-y-3">
        {log.map((m, i) => (
          <div key={i} className="space-y-1.5">
            <p className={`ml-8 rounded-[4px] bg-raised px-3 py-2 text-sm text-ink ${m.lang === "ur" ? "urdu" : ""}`}>{m.q}</p>
            <div className="mr-8 border border-rule bg-film/50 px-3 py-2">
              <p className={`whitespace-pre-line text-sm ${m.lang === "ur" ? "urdu" : ""}`}>{m.a}</p>
              {m.cites.length > 0 && <p className="mt-1.5 text-[11px] text-ink-faint">Sources: {m.cites.map((c) => `${c.rule_id} (${c.clause})`).join("; ")}</p>}
            </div>
          </div>
        ))}
      </div>
      {log.length === 0 && (
        <div className="flex flex-wrap gap-2">
          {suggestions.map((s) => (
            <button key={s} onClick={() => ask(s)} className={`rounded-[2px] border border-rule px-2 py-1 text-xs text-ink-soft hover:border-cyan hover:text-cyan ${lang === "ur" ? "urdu" : ""}`}>{s}</button>
          ))}
        </div>
      )}
      <form onSubmit={(e) => { e.preventDefault(); ask(q); }} className="flex items-center gap-2">
        <select value={lang} onChange={(e) => setLang(e.target.value as "en" | "ur")} className="field w-auto py-2 text-xs" aria-label="Answer language">
          <option value="en">EN</option>
          <option value="ur">اردو</option>
        </select>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={lang === "en" ? "Ask about a rule or a finding" : "اپنا سوال لکھیں"} className={`field ${lang === "ur" ? "urdu" : ""}`} />
        <button className="btn-ink px-3" disabled={busy} aria-label="Ask">{busy ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} />}</button>
      </form>
    </div>
  );
}

/* ---------------------------------------------------------------- fix card */
export function FixCard({ sub }: { sub: Submission }) {
  const nav = useNavigate();
  const [busy, setBusy] = useState(false);
  const v = sub.data.fix_validation;
  if (!sub.data.fixed_plan || !v) return null;
  const m = sub.data.measurements;
  const a = v.measurements_after;
  const rows: [string, string, string][] = [
    ["Ground coverage", `${(m.coverage_ratio * 100).toFixed(1)}%`, `${(a.coverage_ratio * 100).toFixed(1)}%`],
    ["Rear open space", `${m.rear_setback.toFixed(1)} ft`, `${a.rear_setback.toFixed(1)} ft`],
    ["Ground floor area", `${Math.round(m.gf_area_sqft).toLocaleString()} sq ft`, `${Math.round(a.gf_area_sqft).toLocaleString()} sq ft`],
  ];
  const apply = async () => {
    setBusy(true);
    try {
      const r = await api.applyFix(sub.id);
      nav(`/submissions/${r.id}`, { state: { fresh: true } });
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="border border-stamp/40 bg-stamp-soft/40 p-4">
      <div className="flex items-start gap-3">
        <Wand2 size={18} className="mt-0.5 shrink-0 text-stamp" />
        <div className="flex-1">
          <h3 className="text-sm font-semibold">A corrected layout passes the engine</h3>
          <p className="mt-1 text-xs text-ink-soft">
            The Remediation Agent found the smallest change and the Compliance Engine re-checked it: {VERDICT[v.verdict_after].label.toLowerCase()}, {v.new_failures.length} new failures.
          </p>
          <table className="mt-3 w-full text-xs">
            <thead><tr className="text-left text-ink-faint"><th className="pb-1 font-normal" /><th className="pb-1 font-normal">Now</th><th className="pb-1 font-normal">After fix</th></tr></thead>
            <tbody>
              {rows.map(([k, b, c]) => (
                <tr key={k} className="border-t border-stamp/20"><td className="py-1.5 text-ink-soft">{k}</td><td className="py-1.5">{b}</td><td className="py-1.5 font-semibold text-stamp">{c}</td></tr>
              ))}
            </tbody>
          </table>
          <div className="mt-3 flex flex-wrap gap-2">
            <button className="btn-stamp" onClick={apply} disabled={busy}>{busy ? <Loader2 size={15} className="animate-spin" /> : <Wand2 size={15} />}Apply fix and re-check</button>
            <a className="btn-line" href={`${api.base}/api/submissions/${sub.id}/fixed.dxf`}>Download corrected DXF</a>
          </div>
        </div>
      </div>
    </section>
  );
}

/* ---------------------------------------------------------------- officer sign-off */
export function OfficerPanel({ sub, onDone }: { sub: Submission; onDone: (s: Submission) => void }) {
  const { name, setName } = useRole();
  const [designation, setDesignation] = useState("Building Inspector");
  const [remarks, setRemarks] = useState("");
  const [override, setOverride] = useState("");
  const [reviewed, setReviewed] = useState<string[]>([]);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState<"" | "approve" | "return">("");
  const flagged = (sub.data.findings ?? []).filter((f) => f.status === "UNSURE");
  const nonCompliant = sub.verdict === "NON_COMPLIANT";

  const decide = async (decision: "approve" | "return") => {
    setErr("");
    setBusy(decision);
    try {
      const s = await api.decide(sub.id, { officer: name, designation, decision, remarks, override_reason: override, reviewed_items: reviewed });
      onDone(s);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy("");
    }
  };

  return (
    <section className="border border-ink/30 bg-sheet p-4">
      <div className="flex items-center gap-2">
        <ShieldCheck size={18} className="text-ink" />
        <h3 className="text-sm font-semibold">Officer sign-off</h3>
        <span className="ml-auto text-[11px] text-ink-faint">Statutory decision · recorded in the audit trail</span>
      </div>
      {sub.data.queue && (
        <ul className="mt-3 space-y-1 text-xs text-ink-soft">
          {sub.data.queue.checklist.map((c) => <li key={c} className="flex gap-2"><span className="text-ink-faint">○</span>{c}</li>)}
        </ul>
      )}
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <div><label className="label" htmlFor="off-name">Officer name</label><input id="off-name" className="field" value={name} onChange={(e) => setName(e.target.value)} placeholder="Full name" /></div>
        <div><label className="label" htmlFor="off-des">Designation</label><input id="off-des" className="field" value={designation} onChange={(e) => setDesignation(e.target.value)} /></div>
      </div>
      {flagged.length > 0 && (
        <fieldset className="mt-3">
          <legend className="label">Record a check for each flagged item</legend>
          {flagged.map((f) => (
            <label key={f.rule_id} className="flex cursor-pointer items-start gap-2 py-1 text-xs">
              <input type="checkbox" className="mt-0.5 accent-[#A8681A]" checked={reviewed.includes(f.rule_id)} onChange={(e) => setReviewed((r) => (e.target.checked ? [...r, f.rule_id] : r.filter((x) => x !== f.rule_id)))} />
              <span>{f.title}: I have checked this on the drawing</span>
            </label>
          ))}
        </fieldset>
      )}
      <div className="mt-3"><label className="label" htmlFor="off-rem">Remarks</label><textarea id="off-rem" className="field min-h-[64px]" value={remarks} onChange={(e) => setRemarks(e.target.value)} placeholder={flagged.length ? "What you verified, e.g. height read from the elevation sheet" : "Optional for approval, required when returning"} /></div>
      {nonCompliant && (
        <div className="mt-3">
          <label className="label" htmlFor="off-ovr">Override reasons (only if approving despite objections)</label>
          <textarea id="off-ovr" className="field min-h-[52px]" value={override} onChange={(e) => setOverride(e.target.value)} placeholder="Leave empty to return the plan with the automated objections" />
        </div>
      )}
      {err && <p className="mt-3 border-l-2 border-red bg-red-soft/60 px-3 py-2 text-xs text-red">{err}</p>}
      <div className="mt-4 flex flex-wrap gap-2">
        <button className="btn-stamp" onClick={() => decide("approve")} disabled={!!busy || name.trim().length < 3}>{busy === "approve" ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />}Approve plan</button>
        <button className="btn-red" onClick={() => decide("return")} disabled={!!busy || name.trim().length < 3}>{busy === "return" ? <Loader2 size={15} className="animate-spin" /> : <X size={15} />}Return with objections</button>
      </div>
    </section>
  );
}

export function DecisionSummary({ sub }: { sub: Submission }) {
  const d = sub.data.decision;
  if (!d) return null;
  const ok = d.decision === "approve";
  return (
    <section className={`border p-4 ${ok ? "border-stamp/40 bg-stamp-soft/40" : "border-red/40 bg-red-soft/40"}`}>
      <h3 className={`text-sm font-semibold ${ok ? "text-stamp" : "text-red"}`}>{d.decision_label}</h3>
      <p className="mt-1 text-xs text-ink-soft">{d.officer}{d.designation ? `, ${d.designation}` : ""} · {new Date(d.at).toLocaleString()} · reference {d.reference}</p>
      {d.remarks && <p className="mt-2 text-sm">{d.remarks}</p>}
      {d.override && <p className="mt-2 border-l-2 border-ochre pl-2 text-xs"><span className="font-semibold">Override of automated objections: </span>{d.override_reason}</p>}
    </section>
  );
}

export const AskIcon = MessageSquareText;
export const LinkIcon = ExternalLink;


/* ---------------------------------------------------------------- officer brief */
export function BriefCard({ sub }: { sub: Submission }) {
  const b = sub.data.officer_brief;
  if (!b) return null;
  return (
    <section className="border border-cyan/30 bg-cyan-soft/30 p-4">
      <div className="flex items-center gap-2">
        <BrainCircuit size={16} className="text-cyan" />
        <h3 className="text-sm font-semibold">Brief for the officer</h3>
        <span className="ml-auto text-[11px] text-ink-faint">{b.engine === "template" ? "template" : b.engine}</span>
      </div>
      <p className="mt-2 text-sm leading-relaxed">{b.text}</p>
    </section>
  );
}

/* ---------------------------------------------------------------- objection letter */
export function LetterCard({ sub }: { sub: Submission }) {
  const l = sub.data.objection_letter;
  const [lang, setLang] = useState<"en" | "ur">("en");
  const [copied, setCopied] = useState(false);
  if (!l) return null;
  const text = l[lang];
  const copy = async () => { try { await navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 1800); } catch { /* clipboard blocked */ } };
  const download = () => {
    const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${sub.id}-objection-letter-${lang}.txt`;
    a.click();
    URL.revokeObjectURL(a.href);
  };
  return (
    <section className="mt-6 border-t border-rule pt-4">
      <div className="flex flex-wrap items-center gap-2">
        <FileText size={15} className="text-red" />
        <h3 className="text-sm font-semibold">Draft objection letter</h3>
        <div className="ml-auto flex items-center gap-1">
          <button onClick={() => setLang("en")} className={`rounded-[2px] px-2 py-1 text-xs font-semibold ${lang === "en" ? "bg-kashi text-film" : "text-ink-soft hover:bg-raised"}`}>English</button>
          <button onClick={() => setLang("ur")} className={`rounded-[2px] px-2 py-1 text-xs font-semibold ${lang === "ur" ? "bg-kashi text-film" : "text-ink-soft hover:bg-raised"}`}>اردو</button>
        </div>
      </div>
      <p className="mt-1 text-[11px] text-ink-faint">Drafted by {l.engine === "template" ? "offline templates" : l.engine}. The officer reviews it before it is sent.</p>
      <pre className={`mt-3 max-h-80 overflow-auto whitespace-pre-wrap border border-rule bg-film p-3 text-xs leading-relaxed ${lang === "ur" ? "urdu text-[14px]" : "font-sans"}`}>{text}</pre>
      <div className="mt-2 flex gap-2">
        <button className="btn-line px-2.5 py-1 text-xs" onClick={copy}><ClipboardCopy size={13} />{copied ? "Copied" : "Copy"}</button>
        <button className="btn-line px-2.5 py-1 text-xs" onClick={download}><Download size={13} />Download .txt</button>
      </div>
    </section>
  );
}

/* ---------------------------------------------------------------- AI design fixes */
export function DesignFixes({ sub }: { sub: Submission }) {
  const nav = useNavigate();
  const [busy, setBusy] = useState<number | null>(null);
  const opts = sub.data.design_fixes ?? [];
  if (!opts.length) return null;
  const apply = async (i: number) => {
    setBusy(i);
    try { const r = await api.applyFix(sub.id, `design-${i}`); nav(`/submissions/${r.id}`, { state: { fresh: true } }); } finally { setBusy(null); }
  };
  return (
    <section className="border border-cyan/40 bg-sheet p-4">
      <div className="flex items-start gap-3">
        <LayoutGrid size={18} className="mt-0.5 shrink-0 text-cyan" />
        <div className="flex-1">
          <h3 className="text-sm font-semibold">Design changes proposed by the Design-Fix Agent</h3>
          <p className="mt-1 text-xs text-ink-soft">The AI suggests room changes; the Compliance Engine re-checks each one. Only options that fix problems without breaking any other rule can be applied.</p>
          <ul className="mt-3 space-y-3">
            {opts.map((o, i) => (
              <li key={i} className={`border p-3 ${o.valid ? "border-kashi/50 bg-kashi-soft/30" : "border-rule opacity-80"}`}>
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className="text-sm font-semibold">{o.title}</span>
                  <span className={`text-xs font-semibold ${o.valid ? "text-kashi" : "text-red"}`}>{o.valid ? `Passes the engine · fixes ${o.fixed?.length ?? 0}` : "Rejected by the engine"}</span>
                </div>
                {o.rationale && <p className="mt-1 text-xs text-ink-soft">{o.rationale}</p>}
                {!o.valid && (
                  <p className="mt-1 text-xs text-red">
                    {o.errors.length ? o.errors.slice(0, 3).join("; ") : o.new_failures?.length ? `Would break: ${o.new_failures.join(", ")}` : "Did not fix any failing rule."}
                  </p>
                )}
                {o.valid && (
                  <div className="mt-2 flex flex-wrap items-center gap-3">
                    <button className="btn-ink px-3 py-1.5 text-xs" disabled={busy !== null} onClick={() => apply(i)}>
                      {busy === i ? <Loader2 size={13} className="animate-spin" /> : <Wand2 size={13} />}Apply and re-check
                    </button>
                    <span className="text-[11px] text-ink-faint">Result after change: {o.verdict_after ? VERDICT[o.verdict_after].label : "—"}{o.still_failing?.length ? ` · ${o.still_failing.length} still failing` : ""}</span>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
}
