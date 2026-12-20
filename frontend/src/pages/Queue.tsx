import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type Submission } from "../lib/api";
import { VerdictBadge, when } from "../lib/ui";
import { PageHeader } from "./Desk";

const LANES = [
  { verdict: "NEEDS_OFFICER_REVIEW", title: "Officer review", note: "The engine could not decide. Check each flagged item. SLA 5 days, high priority." },
  { verdict: "NON_COMPLIANT", title: "Objections", note: "Return with the automated objection letter, or override with written reasons. SLA 7 days." },
  { verdict: "COMPLIANT", title: "Fast lane", note: "Every rule passes. Confirm documents and sign off. SLA 3 days." },
] as const;

export default function Queue() {
  const [subs, setSubs] = useState<Submission[]>([]);
  useEffect(() => { api.submissions().then(setSubs).catch(() => setSubs([])); }, []);
  const waiting = subs.filter((s) => s.status === "awaiting_officer");
  const done = subs.filter((s) => s.status === "approved" || s.status === "returned").slice(0, 8);
  return (
    <div>
      <PageHeader title="Officer queue" lead="Applications routed by the Routing Agent after pre-scrutiny. Only an officer can approve or return a plan." />
      <div className="grid gap-5 px-6 py-6 lg:grid-cols-3 lg:px-10">
        {LANES.map((lane) => {
          const items = waiting.filter((s) => s.verdict === lane.verdict);
          return (
            <section key={lane.verdict} className="panel flex flex-col">
              <div className="border-b border-rule p-4">
                <div className="flex items-center justify-between"><h2 className="font-bold">{lane.title}</h2><span className="text-2xl font-bold">{items.length}</span></div>
                <p className="mt-1 text-xs text-ink-soft">{lane.note}</p>
              </div>
              <ul className="flex-1 divide-y divide-rule">
                {items.length === 0 && <li className="p-4 text-xs text-ink-faint">Nothing waiting here.</li>}
                {items.map((s) => (
                  <li key={s.id}>
                    <Link to={`/submissions/${s.id}`} className="block p-4 hover:bg-raised/60">
                      <div className="flex items-center justify-between"><span className="text-sm font-semibold">{s.id}</span><VerdictBadge v={s.verdict} /></div>
                      <p className="mt-1 text-xs text-ink-soft">{s.applicant} · {s.declared_marla ?? "—"} marla · {s.scheme || "—"}</p>
                      <p className="mt-0.5 text-[11px] text-ink-faint">Received {when(s.created_at)}</p>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          );
        })}
      </div>
      {done.length > 0 && (
        <div className="px-6 pb-10 lg:px-10">
          <h2 className="text-base font-bold">Recently decided</h2>
          <ul className="mt-3 divide-y divide-rule border-y border-rule text-sm">
            {done.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                <Link to={`/submissions/${s.id}`} className="font-semibold hover:text-cyan">{s.id}</Link>
                <span className={s.status === "approved" ? "text-stamp" : "text-red"}>{s.status === "approved" ? "Approved" : "Returned with objections"}</span>
                <span className="text-xs text-ink-faint">{when(s.updated_at)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
