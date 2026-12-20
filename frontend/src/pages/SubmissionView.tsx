import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { ArrowLeft, FileDown, FileText, GitBranch, Loader2, TriangleAlert } from "lucide-react";
import { api, type Submission } from "../lib/api";
import PlanSheet from "../components/PlanSheet";
import { AgentTimeline, AskPanel, BriefCard, DecisionSummary, DesignFixes, ExplainPanel, FindingsList, FixCard, LetterCard, OfficerPanel, SupervisorMode } from "../components/Panels";
import { STATUS_LABEL, VERDICT, VerdictBadge, useRole, when } from "../lib/ui";

type Tab = "findings" | "agents" | "explain" | "ask" | "audit";

export default function SubmissionView() {
  const { id } = useParams();
  const loc = useLocation() as { state?: { fresh?: boolean } };
  const fresh = !!loc.state?.fresh;
  const { role, name } = useRole();
  const [sub, setSub] = useState<Submission | null>(null);
  const [err, setErr] = useState("");
  const [tab, setTab] = useState<Tab>(fresh ? "agents" : "findings");
  const [selected, setSelected] = useState<string | null>(null);
  const [audit, setAudit] = useState<any[]>([]);

  useEffect(() => {
    let stop = false;
    setSub(null);
    setTab(fresh ? "agents" : "findings");
    const load = async () => {
      try {
        const s = await api.submission(id!);
        if (stop) return;
        setSub(s);
        if (s.status === "processing") setTimeout(load, 600);
      } catch (e) {
        setErr((e as Error).message);
      }
    };
    load();
    return () => { stop = true; };
  }, [id, fresh]);

  useEffect(() => {
    if (tab === "audit" && id) api.audit(id).then(setAudit).catch(() => setAudit([]));
  }, [tab, id, sub?.status]);

  const findings = sub?.data.findings ?? [];
  const numbers = useMemo(() => {
    const map: Record<string, number> = {};
    findings.filter((f) => f.status !== "PASS").forEach((f, i) => (map[f.rule_id] = i + 1));
    return map;
  }, [findings]);

  if (err) return <div className="p-10 text-sm text-red">Could not load {id}: {err}</div>;
  if (!sub) return <div className="flex items-center gap-2 p-10 text-sm text-ink-soft"><Loader2 size={16} className="animate-spin" />Loading application</div>;

  const d = sub.data;
  const vd = d.verdict_detail;
  const processing = sub.status === "processing";
  const canDecide = role === "officer" && sub.status === "awaiting_officer";
  const headline = sub.verdict
    ? sub.verdict === "NON_COMPLIANT"
      ? `${vd?.fail_count} mandatory rule${vd?.fail_count === 1 ? "" : "s"} fail${vd?.fail_count === 1 ? "s" : ""}`
      : sub.verdict === "NEEDS_OFFICER_REVIEW"
        ? `${vd?.review_count} item${vd?.review_count === 1 ? " needs" : "s need"} an officer's judgement`
        : `All ${vd?.total} checks pass`
    : "Checking the plan";

  const TABS: [Tab, string, number | null][] = [
    ["findings", "Findings", findings.filter((f) => f.status !== "PASS").length],
    ["agents", "Agents", d.events.length],
    ["explain", "Explanation", null],
    ["ask", "Ask the rules", null],
    ["audit", "Audit", null],
  ];

  return (
    <div>
      <div className="border-b border-rule px-6 pb-5 pt-5 lg:px-10">
        <Link to="/" className="inline-flex items-center gap-1.5 text-xs text-ink-soft hover:text-ink"><ArrowLeft size={14} />Applications</Link>
        <div className="mt-3 flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-3">
              <h1 className="text-[26px] font-bold leading-tight">{sub.id}</h1>
              <VerdictBadge v={sub.verdict} size="lg" />
            </div>
            <p className="mt-1 text-sm text-ink-soft">
              {sub.applicant} · {sub.authority} · {[sub.scheme, sub.plot_no && `plot ${sub.plot_no}`].filter(Boolean).join(", ") || "no scheme given"} · {sub.declared_marla ?? "—"} marla declared · {STATUS_LABEL[sub.status]}
            </p>
            {sub.parent_id && (
              <p className="mt-1 flex items-center gap-1.5 text-xs text-ink-faint"><GitBranch size={13} />Revision {sub.revision}, corrected from <Link className="text-cyan hover:underline" to={`/submissions/${sub.parent_id}`}>{sub.parent_id}</Link></p>
            )}
          </div>
          {!processing && sub.status !== "error" && (
            <div className="flex flex-wrap gap-2">
              <a className="btn-line" href={`${api.base}/api/submissions/${sub.id}/report.pdf`} target="_blank" rel="noreferrer"><FileText size={15} />Pre-scrutiny report</a>
              <a className="btn-line" href={`${api.base}/api/submissions/${sub.id}/original`}><FileDown size={15} />Original file</a>
            </div>
          )}
        </div>
      </div>

      {sub.status === "error" && (
        <div className="mx-6 mt-6 max-w-3xl border-l-2 border-red bg-red-soft/50 p-4 text-sm lg:mx-10">
          <p className="font-semibold text-red">The drawing could not be read</p>
          <p className="mt-1">{d.error}</p>
          <p className="mt-2 text-xs text-ink-soft">Check that the DXF uses the standard layers (PLOT, FLOOR_0, ROOM_0, WINDOW, META), then <Link to="/new" className="text-cyan underline">submit it again</Link>.</p>
        </div>
      )}

      <div className="grid gap-6 px-6 py-6 xl:grid-cols-[minmax(0,1fr)_420px] lg:px-10">
        <div className="min-w-0 space-y-6">
          {d.plan ? (
            <PlanSheet
              plan={d.plan}
              findings={findings}
              numbers={numbers}
              selected={selected}
              onSelect={(x) => { setSelected(x); if (x) setTab("findings"); }}
              fixedPlan={d.fixed_plan}
              measurements={d.measurements}
              decision={d.decision}
              site={d.site ?? null}
              siteCheck={d.site_check}
              authority={sub.authority}
              onSaveSite={async (st) => { const r = await api.setSite(sub.id, { ...st, actor: role === "officer" ? name || "Officer" : "Applicant" }); setSub(r); }}
              titleBlock={{
                id: sub.id,
                applicant: sub.applicant,
                plot: d.measurements ? `${d.measurements.plot_area_sqft.toLocaleString()} sq ft · ${d.measurements.plot_marla} marla · ${d.band?.label ?? ""}` : "—",
                pack: `${sub.authority} pack v${d.pack_version ?? "—"}`,
                revision: sub.revision,
                date: when(sub.created_at),
              }}
            />
          ) : (
            <div className="panel sheet-grid flex h-[420px] flex-col items-center justify-center gap-3 text-sm text-ink-soft">
              {processing ? (<><Loader2 className="animate-spin text-cyan" />The Drawing Reader Agent is reading the plan</>) : sub.source_type === "raster" ? (
                <>
                  {/\.(png|jpe?g|webp)$/i.test(sub.file_name) ? <img src={`${api.base}/api/submissions/${sub.id}/original`} alt="Uploaded plan" className="max-h-[360px] border border-rule" /> : <FileText size={28} />}
                  <span>Scanned or PDF drawing, attached for manual scrutiny</span>
                </>
              ) : "No drawing"}
            </div>
          )}

          {(vd?.unverified_rules_used?.length ?? 0) > 0 && (
            <p className="flex gap-2 border-l-2 border-ochre bg-ochre-soft/40 px-3 py-2 text-xs text-ink">
              <TriangleAlert size={14} className="mt-0.5 shrink-0 text-ochre" />
              <span>This hackathon rule pack uses demo limits for {vd!.unverified_rules_used.length} rules. They must be replaced with figures from the gazetted LDA regulations before real use; the Rule packs page shows which ones.</span>
            </p>
          )}

          {!processing && <FixCard sub={sub} />}
          {!processing && <DesignFixes sub={sub} />}
          {!processing && <BriefCard sub={sub} />}
          {d.decision ? <DecisionSummary sub={sub} /> : canDecide ? <OfficerPanel sub={sub} onDone={setSub} /> : sub.status === "awaiting_officer" && (
            <p className="border border-dashed border-ink/30 px-4 py-3 text-xs text-ink-soft">Waiting for the authority officer. Switch “Viewing as” to Authority officer in the sidebar to sign off this application.</p>
          )}
        </div>

        <aside className="min-w-0">
          <div className="panel">
            <div className="border-b border-rule p-4">
              <p className={`text-lg font-bold leading-snug ${sub.verdict ? VERDICT[sub.verdict].text : "text-ink"}`}>{headline}</p>
              <p className="mt-1 text-xs text-ink-soft">
                {processing ? "Agents are reading, measuring and checking the plan." : `Decided by the deterministic engine v${d.engine_version ?? "—"} against ${d.pack_id ?? "—"} v${d.pack_version ?? "—"}. ${sub.status === "awaiting_officer" ? `Routed to the ${d.queue?.lane} lane, SLA ${d.queue?.sla_days} working days.` : ""}`}
              </p>
            </div>
            <div className="flex overflow-x-auto border-b border-rule px-2" role="tablist">
              {TABS.map(([k, label, n]) => (
                <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
                  className={`relative shrink-0 px-3 py-2.5 text-xs font-semibold ${tab === k ? "text-ink" : "text-ink-faint hover:text-ink-soft"}`}>
                  {label}{n ? <span className="ml-1 text-ink-faint">{n}</span> : null}
                  {tab === k && <span className="absolute inset-x-2 bottom-0 h-[2px] bg-ink" />}
                </button>
              ))}
            </div>
            <div className="max-h-[calc(100vh-260px)] overflow-y-auto p-4">
              {tab === "findings" && (processing ? <p className="text-sm text-ink-faint">Findings appear when the Compliance Engine finishes.</p> : <FindingsList findings={findings} fixes={d.fixes} numbers={numbers} selected={selected} onSelect={setSelected} />)}
              {tab === "agents" && <><SupervisorMode sub={sub} /><AgentTimeline events={d.events} live={processing} reveal={fresh} /></>}
              {tab === "explain" && <><ExplainPanel sub={sub} /><LetterCard sub={sub} /></>}
              {tab === "ask" && <AskPanel sub={sub} />}
              {tab === "audit" && (
                <ol className="space-y-2 text-xs">
                  {audit.map((a) => (
                    <li key={a.seq} className="border-b border-rule pb-2">
                      <div className="flex justify-between gap-2"><span className="font-semibold">{a.action.replaceAll("_", " ").toLowerCase()}</span><span className="text-ink-faint">{when(a.ts)}</span></div>
                      <div className="text-ink-soft">{a.actor} · {a.actor_type}</div>
                      <div className="truncate text-[11px] text-ink-faint" title={a.hash}>hash {a.hash.slice(0, 20)}…</div>
                    </li>
                  ))}
                  <li><Link to="/audit" className="text-cyan hover:underline">Open the full audit trail</Link></li>
                </ol>
              )}
            </div>
          </div>
        </aside>
      </div>
    </div>
  );
}
