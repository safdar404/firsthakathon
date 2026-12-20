export type Verdict = "COMPLIANT" | "NON_COMPLIANT" | "NEEDS_OFFICER_REVIEW";
export type Status = "PASS" | "FAIL" | "UNSURE";
export type Pt = [number, number];

export interface Finding {
  rule_id: string;
  base_rule?: string;
  title: string;
  clause: string;
  status: Status;
  severity: string;
  measured?: number | null;
  measured_display: string;
  allowed?: number;
  allowed_display: string;
  confidence: number;
  highlight: Pt[][];
  verified: boolean;
  source_url?: string | null;
  rationale?: string;
  note?: string | null;
  room_id?: string;
  level?: number;
}

export interface Plan {
  plot: Pt[];
  road?: Pt[] | null;
  floors: { level: number; polygon: Pt[] }[];
  rooms: { id: string; name: string; type: string; level: number; polygon: Pt[]; windows: number }[];
  windows: Pt[][];
  doors: Pt[][];
  meta: Record<string, string>;
  warnings: string[];
  extraction_confidence: number;
}

export interface AgentEvent {
  agent: string;
  kind: string;
  title: string;
  status: "running" | "done" | "error" | "skipped";
  detail: string;
  started_at: string;
  ms?: number;
  called_by?: string;
}

export interface DesignOption {
  title: string;
  rationale: string;
  valid: boolean;
  errors: string[];
  fixed?: string[];
  still_failing?: string[];
  new_failures?: string[];
  verdict_after?: Verdict;
}

export interface Decision {
  decision: "approve" | "return";
  decision_label: string;
  officer: string;
  designation: string;
  remarks: string;
  override: boolean;
  override_reason: string;
  reviewed_items: string[];
  at: string;
  reference: string;
  pre_scrutiny_verdict: Verdict;
}

export interface Submission {
  id: string;
  created_at: string;
  updated_at: string;
  parent_id: string | null;
  revision: number;
  applicant: string;
  authority: string;
  scheme: string;
  plot_no: string;
  declared_marla: number | null;
  file_name: string;
  file_sha256: string;
  source_type: string;
  status: "processing" | "awaiting_officer" | "approved" | "returned" | "error";
  verdict: Verdict | null;
  data: {
    events: AgentEvent[];
    plan?: Plan;
    measurements?: any;
    findings?: Finding[];
    verdict_detail?: { verdict: Verdict; fail_count: number; review_count: number; pass_count: number; total: number; unverified_rules_used: string[] };
    fixes?: Record<string, { type: "geometric" | "design" | "review"; text: string }>;
    changes?: { rule: string; edge: string; from_ft: number; to_ft: number }[];
    fixed_plan?: Plan | null;
    fix_validation?: { verdict_after: Verdict; new_failures: string[]; measurements_after: any } | null;
    explanation?: { en: { summary: string; points: string[] }; ur: { summary: string; points: string[] }; engine: string };
    band?: { id: string; label: string } | null;
    queue?: { lane: string; priority: string; sla_days: number; checklist: string[] };
    decision?: Decision;
    site?: { lat: number; lng: number; rotation: number } | null;
    officer_brief?: { text: string; engine: string };
    objection_letter?: { en: string; ur: string; engine: string };
    design_fixes?: DesignOption[];
    supervisor?: { mode: "agentic" | "fixed"; model: string | null; safety_net: string[]; turns?: number; fallback_reason?: string };
    site_check?: { status: string; detail: string };
    demo?: boolean;
    pack_id?: string;
    pack_version?: string;
    engine_version?: string;
    error?: string;
  };
}

export interface Sample {
  id: string;
  title: string;
  description: string;
  authority: string;
  declared_marla: number;
  expected: Verdict;
  format?: string;
}

export const PREFIX: string = (window as any).__ARCHILENS_PREFIX__ ?? "";
const BASE = (import.meta as any).env?.VITE_API_URL ?? PREFIX;

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${BASE}${path}`, init);
  if (!r.ok) {
    let msg = `${r.status}`;
    try {
      const j = await r.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {
      /* ignore */
    }
    throw new Error(msg);
  }
  return r.json();
}

const json = (body: unknown): RequestInit => ({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const api = {
  base: BASE,
  health: () => req<{ ok: boolean; llm_provider: string; llm_model: string; engine_version: string; supervisor_mode: string }>("/api/health"),
  stats: () => req<any>("/api/stats"),
  samples: () => req<Sample[]>("/api/samples"),
  submissions: () => req<Submission[]>("/api/submissions"),
  submission: (id: string) => req<Submission>(`/api/submissions/${id}`),
  create: (form: FormData) => req<{ id: string }>("/api/submissions", { method: "POST", body: form }),
  applyFix: (id: string, option = "geometric") => req<{ id: string }>(`/api/submissions/${id}/apply-fix?option=${option}`, { method: "POST" }),
  decide: (id: string, body: unknown) => req<Submission>(`/api/submissions/${id}/decision`, json(body)),
  chat: (id: string, question: string, lang: string) =>
    req<{ answer: string; citations: { rule_id: string; clause: string; title: string }[]; engine: string }>(`/api/submissions/${id}/chat`, json({ question, lang })),
  activity: () => req<{ points: { id: string; lat: number; lng: number; verdict: Verdict | null; status: string; authority: string; scheme: string; created_at: string }[]; events: any[]; avg_ms: number | null }>("/api/activity"),
  seed: () => req<{ created: string[] }>("/api/demo/seed", { method: "POST" }),
  setSite: (id: string, body: { lat: number; lng: number; rotation: number; actor: string }) => req<Submission>(`/api/submissions/${id}/site`, json(body)),
  helpChat: (messages: { role: string; content: string }[], lang: string) =>
    req<{ reply: string; actions: any[]; citations: { rule: string; clause: string }[]; engine: string }>("/api/help/chat", json({ messages, lang })),
  createTicket: (body: unknown) => req<any>("/api/help/tickets", json(body)),
  tickets: () => req<any[]>("/api/help/tickets"),
  ticket: (id: string) => req<any>(`/api/help/tickets/${encodeURIComponent(id.toUpperCase())}`),
  updateTicket: (id: string, body: unknown) => req<any>(`/api/help/tickets/${id}/status`, json(body)),
  audit: (sid?: string) => req<any[]>(`/api/audit${sid ? `?submission_id=${sid}` : ""}`),
  verify: () => req<{ valid: boolean; checked: number; head?: string; broken_at_seq?: number }>("/api/audit/verify"),
  rulepacks: () => req<any[]>("/api/rulepacks"),
  extract: (text: string) => req<{ drafts: any[]; engine: string }>("/api/rules/extract", json({ text })),
  drafts: () => req<any[]>("/api/rules/drafts"),
  approveDraft: (id: string, body: unknown) => req<any>(`/api/rules/drafts/${id}/approve`, json(body)),
  rejectDraft: (id: string, body: unknown) => req<any>(`/api/rules/drafts/${id}/reject`, json(body)),
};
