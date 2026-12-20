import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import type { Status, Submission, Verdict } from "./api";

export const VERDICT: Record<Verdict, { label: string; short: string; tone: string; dot: string; text: string }> = {
  COMPLIANT: { label: "Compliant", short: "Compliant", tone: "bg-stamp-soft text-stamp border-stamp/30", dot: "bg-stamp", text: "text-stamp" },
  NON_COMPLIANT: { label: "Non-compliant", short: "Non-compliant", tone: "bg-red-soft text-red border-red/30", dot: "bg-red", text: "text-red" },
  NEEDS_OFFICER_REVIEW: { label: "Needs officer review", short: "Officer review", tone: "bg-ochre-soft text-ochre border-ochre/30", dot: "bg-ochre", text: "text-ochre" },
};

export const STATUS_LABEL: Record<Submission["status"], string> = {
  processing: "Agents working",
  awaiting_officer: "Awaiting officer",
  approved: "Approved by officer",
  returned: "Returned with objections",
  error: "Could not read drawing",
};

export const FINDING: Record<Status, { label: string; cls: string; mark: string }> = {
  PASS: { label: "Pass", cls: "text-stamp", mark: "bg-stamp" },
  FAIL: { label: "Fail", cls: "text-red", mark: "bg-red" },
  UNSURE: { label: "Review", cls: "text-ochre", mark: "bg-ochre" },
};

export function VerdictBadge({ v, size = "sm" }: { v: Verdict | null | undefined; size?: "sm" | "lg" }) {
  if (!v) return <span className="inline-flex items-center gap-1.5 text-xs text-ink-faint"><span className="h-1.5 w-1.5 rounded-full bg-ink-faint pulse-dot" />Checking</span>;
  const m = VERDICT[v];
  return (
    <span className={`inline-flex items-center gap-2 border font-semibold ${m.tone} ${size === "lg" ? "rounded-[3px] px-3 py-1.5 text-sm" : "rounded-[2px] px-2 py-0.5 text-xs"}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${m.dot}`} />
      {size === "lg" ? m.label : m.short}
    </span>
  );
}

export function when(iso: string) {
  const d = new Date(iso);
  return d.toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function ft(v: number | null | undefined) {
  if (v == null) return "—";
  let f = Math.floor(v);
  let i = Math.round((v - f) * 12);
  if (i === 12) { f += 1; i = 0; }
  return `${f}′ ${i}″`;
}

export type Role = "applicant" | "officer" | "planner";
type RoleCtx = { role: Role; setRole: (r: Role) => void; name: string; setName: (n: string) => void };
const Ctx = createContext<RoleCtx>(null as unknown as RoleCtx);

export function RoleProvider({ children }: { children: ReactNode }) {
  const [role, setRole] = useState<Role>(() => (localStorage.getItem("nc-role") as Role) || "applicant");
  const [name, setName] = useState<string>(() => localStorage.getItem("nc-name") || "");
  useEffect(() => { try { localStorage.setItem("nc-role", role); localStorage.setItem("nc-name", name); } catch { /* storage may be blocked */ } }, [role, name]);
  return <Ctx.Provider value={{ role, setRole, name, setName }}>{children}</Ctx.Provider>;
}
export const useRole = () => useContext(Ctx);
